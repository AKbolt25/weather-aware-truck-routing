"""Everything that talks to an outside API."""

import json
import math
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor

import requests
from django.conf import settings
from django.core.cache import cache

from . import demo
from .geo import Route, decode_polyline6, has_spur, join, miles, offset_point, share_apart

TRACTOR_TRAILER_LB = 35_000  # typical empty weight, added to the load for routing
MILE_M = 1609.344
CAR_TO_TRUCK_TIME = 1.15  # OSRM's public server only knows cars
# Valhalla's public server refuses truck trips over 1,500 km (932 mi) between
# stops. Trips above LONG_TRIP_MI are routed in legs of at most LEG_MI.
LONG_TRIP_MI = 750
LEG_MI = 700
# Where to look for more routes: how far along the direct one, and how far to its
# side as a share of the trip's straight distance.
DETOURS = (
    (0.5, 0.12), (0.5, -0.12), (0.35, 0.1), (0.35, -0.1), (0.65, 0.1), (0.65, -0.1),
    (0.5, 0.22), (0.5, -0.22), (0.5, 0.05), (0.5, -0.05),
)
# A route counts as different when this share of it uses other roads. If that
# leaves fewer than 3, the next best ones down to MIN_APART are used.
CLEARLY_APART, MIN_APART = 0.08, 0.03


class ProviderError(Exception):
    """An outside service failed. The message is shown to the user."""


class TripNotRoutable(ProviderError):
    """The request itself has no answer (no such place, no road)."""


def _get(url, params=None, timeout=30):
    """-> (status, JSON). Tries again once, since free services drop requests."""
    status, data = 0, {}
    for attempt in range(2):
        if attempt:
            time.sleep(1.5)
        try:
            res = requests.get(
                url,
                params=params,
                timeout=timeout,
                headers={"User-Agent": settings.HTTP_USER_AGENT},
            )
            status, data = res.status_code, res.json()
        except (requests.RequestException, ValueError):
            status, data = 0, {}
        if status not in (0, 429) and status < 500:
            break
    return status, data


# --- Places -----------------------------------------------------------------


def suggest_places(query):
    """Type-ahead for towns and cities."""
    if settings.DEMO_DATA:
        return demo.places(query)
    status, data = _get(
        "https://geocoding-api.open-meteo.com/v1/search",
        {"name": query, "count": 6, "language": "en"},
        timeout=8,
    )
    if status != 200:
        raise ProviderError("Place search isn't responding. Type the full place name instead.")
    return [
        {
            "label": ", ".join(
                dict.fromkeys(p[k] for k in ("name", "admin1", "country") if p.get(k))
            ),
            "lat": p["latitude"],
            "lon": p["longitude"],
        }
        for p in data.get("results", [])
    ]


def find_place(query):
    """One best match for a full address. (Nominatim forbids type-ahead use.)"""
    if settings.DEMO_DATA:
        found = demo.places(query)
        if not found:
            raise TripNotRoutable(f"Demo mode doesn't know “{query}”. Pick a suggested city.")
        return found[0]
    key = f"place:{hash(query.lower())}"
    if hit := cache.get(key):
        return hit
    status, data = _get(
        "https://nominatim.openstreetmap.org/search",
        {"q": query, "format": "jsonv2", "limit": 1, "accept-language": "en"},
    )
    if status != 200:
        raise ProviderError("Address search isn't responding. Pick a city from the list instead.")
    if not data:
        raise TripNotRoutable(f"Couldn't find “{query}”. Check the spelling or add a state.")
    place = {
        "label": data[0]["display_name"],
        "lat": float(data[0]["lat"]),
        "lon": float(data[0]["lon"]),
    }
    cache.set(key, place, 86400)
    return place


# --- Routes -----------------------------------------------------------------


def _valhalla(points, load_lb, alternates):
    stops = [{"lat": p[0], "lon": p[1]} for p in points]
    for via in stops[1:-1]:
        # Snap detours to a main road somewhere near the point.
        via.update(type="via", radius=8000, search_filter={"min_road_class": "primary"})
    body = {
        "locations": stops,
        "costing": "truck",
        "costing_options": {"truck": {"weight": round((load_lb + TRACTOR_TRAILER_LB) / 2204.62, 1)}},
        "alternates": alternates,
        "units": "miles",
    }
    # No spaces: they would be sent as "+", which Valhalla can't read.
    text = json.dumps(body, separators=(",", ":"))
    status, data = _get(f"{settings.VALHALLA_URL}/route", {"json": text})
    if status != 200:
        return []
    trips = [data["trip"], *(a["trip"] for a in data.get("alternates", []))]
    return [_from_valhalla(t) for t in trips]


def _from_valhalla(trip):
    coords, mile_at, sec_at, roads = [], [0.0], [0.0], {}
    for leg in trip["legs"]:
        shape = decode_polyline6(leg["shape"])
        base = max(len(coords) - 1, 0)
        coords += shape if not coords else shape[1:]
        for m in leg["maneuvers"]:
            i, j = base + m["begin_shape_index"], base + m["end_shape_index"]
            if j == i:
                continue
            # Times come per manoeuvre; spread each over its points by distance.
            gaps = [miles(coords[k], coords[k + 1]) for k in range(i, j)]
            total = sum(gaps) or 1
            for g in gaps:
                mile_at.append(mile_at[-1] + m["length"] * g / total)
                sec_at.append(sec_at[-1] + m["time"] * g / total)
            if m.get("street_names"):
                road = m["street_names"][0]
                for heading in (" North", " South", " East", " West"):
                    road = road.removesuffix(heading)
                roads[road] = roads.get(road, 0) + m["length"]
    top = sorted(roads, key=roads.get, reverse=True)[:2]
    return Route(", ".join(top), coords, mile_at, sec_at)


def _valhalla_long(points, load_lb, alternates):
    """Truck routing for long trips: OSRM finds the overall path, then Valhalla
    routes the truck along it leg by leg."""
    routes = []
    for path in _osrm(points, load_lb, alternates):
        n = max(1, math.ceil(path.length / LEG_MI))
        stops = [list(path.at_mile(path.length * i / n)[:2]) for i in range(n + 1)]
        stops[0], stops[-1] = points[0], points[-1]
        legs = [_valhalla([a, b], load_lb, 0) for a, b in zip(stops, stops[1:])]
        if all(legs):
            routes.append(join([leg[0] for leg in legs]))
    return routes


def _osrm(points, load_lb, alternates):
    path = ";".join(f"{p[1]:.5f},{p[0]:.5f}" for p in points)
    params = {
        "overview": "full",
        "geometries": "polyline6",
        "annotations": "duration,distance",
        "steps": "true",
    }
    if alternates:
        params["alternatives"] = alternates + 1
    status, data = _get(f"{settings.OSRM_URL}/route/v1/driving/{path}", params)
    if status != 200 or data.get("code") != "Ok":
        return []
    routes = []
    for r in data["routes"]:
        coords = decode_polyline6(r["geometry"])
        mile_at, sec_at = [0.0], [0.0]
        for leg in r["legs"]:
            for d, s in zip(leg["annotation"]["distance"], leg["annotation"]["duration"]):
                mile_at.append(mile_at[-1] + d / MILE_M)
                sec_at.append(sec_at[-1] + s * CAR_TO_TRUCK_TIME)
        if len(mile_at) != len(coords):
            continue
        name = ", ".join(dict.fromkeys(leg["summary"] for leg in r["legs"] if leg["summary"]))
        routes.append(Route(name, coords, mile_at, sec_at))
    return routes


def find_routes(origin, dest, load_lb):
    """-> (up to 3 different routes, note or None)."""
    if settings.DEMO_DATA:
        return demo.routes(origin, dest), None
    note = None
    engine = _valhalla_long if miles(origin, dest) > LONG_TRIP_MI else _valhalla
    found = engine([origin, dest], load_lb, 2)
    if not found:
        engine = _osrm
        found = engine([origin, dest], load_lb, 2)
        note = (
            "The truck router isn't responding, so these routes come from a car router "
            "with times raised 15%. Check bridge and weight limits before driving."
        )
    if not found:
        raise TripNotRoutable("No drivable route between these places was found.")
    found.sort(key=lambda r: r.seconds)
    routes, spare = found[:1], []

    def keep(r):
        (routes if share_apart(r, routes) >= CLEARLY_APART else spare).append(r)

    for r in found[1:]:
        keep(r)
    # Routers often return fewer than 3, so ask for detours to either side.
    for along, side in DETOURS:
        if len(routes) >= 3:
            break
        via = offset_point(found[0], along, side)
        for r in engine([origin, via, dest], load_lb, 0):
            if r.seconds <= found[0].seconds * 1.8 and not has_spur(r, via):
                keep(r)
    while len(routes) < 3 and spare:
        apart, best = max(((share_apart(r, routes), r) for r in spare), key=lambda x: x[0])
        if apart < MIN_APART:
            break
        routes.append(best)
        spare.remove(best)
    return sorted(routes[:3], key=lambda r: r.seconds), note


# --- Weather ----------------------------------------------------------------

_HOURLY = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m"
_CHUNK = 50
MAX_PLACES = 420


def fetch_weather(points, days):
    """Hourly forecasts, in the order of `points`.

    Points are snapped to 0.1 degree (about 7 mi, near the forecast's own grid) so
    that nearby checkpoints and routes share calls. The snap widens only if a trip
    would pass MAX_PLACES, since the free service allows 600 places a minute.
    Results are cached for 30 minutes.
    """
    if settings.DEMO_DATA:
        return [demo.Forecast(lat, lon) for lat, lon in points]
    for step in (0.1, 0.2, 0.4, 0.8):
        snapped = [
            (round(round(lat / step) * step, 1), round(round(lon / step) * step, 1))
            for lat, lon in points
        ]
        if len(set(snapped)) <= MAX_PLACES:
            break
    keys = {p: f"wx:{p[0]}:{p[1]}:{days}" for p in snapped}
    cached = cache.get_many(keys.values())
    missing = [p for p, k in keys.items() if k not in cached]
    chunks = [missing[i : i + _CHUNK] for i in range(0, len(missing), _CHUNK)]
    if chunks:
        with ThreadPoolExecutor(4) as pool:
            for chunk, data in zip(chunks, pool.map(lambda c: _open_meteo(c, days), chunks)):
                fresh = {keys[p]: d for p, d in zip(chunk, data)}
                cache.set_many(fresh, 1800)
                cached |= fresh
    return [Forecast(cached[keys[p]]) for p in snapped]


def _open_meteo(points, days):
    host, params = "api.open-meteo.com", {}
    if settings.OPEN_METEO_API_KEY:
        host, params = "customer-api.open-meteo.com", {"apikey": settings.OPEN_METEO_API_KEY}
    status, data = _get(
        f"https://{host}/v1/forecast",
        params
        | {
            "latitude": ",".join(str(p[0]) for p in points),
            "longitude": ",".join(str(p[1]) for p in points),
            "hourly": _HOURLY,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
            "timeformat": "unixtime",
            "timezone": "auto",
            "forecast_days": days,
        },
    )
    reason = "" if isinstance(data, list) else str(data.get("reason", ""))
    if status == 429 or (status != 200 and "limit" in reason):
        wait = "tomorrow" if "Daily" in reason else "in a minute"
        raise ProviderError(
            f"The free weather service has reached its request limit. Try again {wait}, "
            "or check the weather every 50 miles to use fewer requests."
        )
    if status != 200:
        raise ProviderError("The weather service isn't responding. Try again in a minute.")
    return data if isinstance(data, list) else [data]


class Forecast:
    def __init__(self, raw):
        self.tz = raw["timezone"]
        self._hours = raw["hourly"]

    def at(self, t):
        """Weather during the hour that contains unix time `t`, or None."""
        h = self._hours
        # Hours start on the local clock, which is at :30 or :45 past in some
        # places (all of India, for one), so look the hour up instead of rounding.
        i = bisect_right(h["time"], t) - 1
        j = i + 1
        if i < 0 or j >= len(h["time"]):
            return None

        # Rain and snow are totals of the *preceding* hour, so this hour's amount
        # is stamped at its end. Wind is a snapshot, so take the stronger edge.
        def peak(name):
            values = [v for v in (h[name][i], h[name][j]) if v is not None]
            return max(values) if values else None

        rain, showers, snow = h["rain"][j], h["showers"][j], h["snowfall"][j]
        wind = peak("wind_speed_10m")
        if wind is None or rain is None or snow is None:
            return None
        return {
            "wind": round(wind, 1),
            "gust": peak("wind_gusts_10m"),
            "rain": round(rain + (showers or 0), 3),
            "snow": round(snow, 2),
            "temp": h["temperature_2m"][i],
        }
