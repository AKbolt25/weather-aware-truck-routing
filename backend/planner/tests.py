import json
import time
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from . import providers, rules
from .geo import Route, corridor_grid, decode_polyline6, has_spur, join, miles

DENVER = {"label": "Denver", "lat": 39.739, "lon": -104.985}
OMAHA = {"label": "Omaha", "lat": 41.257, "lon": -95.935}
CHICAGO = {"label": "Chicago", "lat": 41.878, "lon": -87.63}


def encode(coords):
    out, prev = "", (0, 0)
    for p in coords:
        cur = [round(x * 1e6) for x in p]
        for d in (cur[0] - prev[0], cur[1] - prev[1]):
            v = ~(d << 1) if d < 0 else d << 1
            while v >= 0x20:
                out += chr((0x20 | (v & 0x1F)) + 63)
                v >>= 5
            out += chr(v + 63)
        prev = cur
    return out


def level(metric, value, load=20_000):
    return int(rules.severity(metric, value, load))


def scored(*levels, hours=10, spacing=100):
    """A route with one checkpoint per level, `spacing` miles apart."""
    route = {
        "id": "?",
        "seconds": hours * 3600,
        "checkpoints": [{"mile": i * spacing, "level": x} for i, x in enumerate(levels)],
    }
    return route


class RuleTests(TestCase):
    def test_every_edge_in_the_table(self):
        cases = {
            "wind": [(24.9, 0), (25, 1), (34.9, 1), (35, 2), (44.9, 2), (45, 3), (54.9, 3), (55, 4)],
            "rain": [(0, 0), (0.09, 0), (0.10, 1), (0.25, 2), (0.50, 3), (1.00, 3), (1.01, 4)],
            "snow": [(0.4, 0), (0.5, 1), (1.0, 2), (2.0, 3), (3.0, 3), (3.1, 4)],
        }
        for metric, pairs in cases.items():
            for value, want in pairs:
                self.assertEqual(level(metric, value), want, (metric, value))

    def test_load_rules(self):
        for wind, load, want in [
            (55, 0, 4),  # any load
            (45, 30_000, 3), (45, 30_001, 4), (54.9, 30_001, 4),
            (35, 40_000, 2), (35, 40_001, 3), (44.9, 40_001, 3),
            (34.9, 80_000, 1), (44.9, 30_001, 2),
        ]:
            self.assertEqual(level("wind", wind, load), want, (wind, load))
        self.assertEqual(level("rain", 0.3, 80_000), 2)  # load only changes wind
        self.assertEqual(level("snow", 1.5, 80_000), 2)

    def test_checkpoint_takes_the_worst_weather(self):
        got = rules.assess({"wind": 46, "rain": 0.3, "snow": 0}, 35_000)
        self.assertEqual(got, {"level": 4, "cause": "wind", "load_raised": True})
        got = rules.assess({"wind": 36, "rain": 0.6, "snow": 0}, 20_000)
        self.assertEqual(got, {"level": 3, "cause": "rain", "load_raised": False})

    def test_every_mile_is_counted_once(self):
        r = scored(0, 1, 3, None)
        rules.measure(r)
        self.assertEqual(r["level_miles"], [50, 100, 0, 100, 0])
        self.assertEqual(r["unknown_miles"], 50)
        self.assertEqual(r["average"], 1.6)  # (100 x 1 + 100 x 3) / 250

    def test_ranking_order(self):
        best = lambda *routes: rules.rank(list(routes))[0]
        # 1. No travel loses even to a slow route that is severe all the way
        self.assertEqual(best(scored(0, 4, 0), scored(3, 3, 3, hours=20)), 1)
        # 2. fewest severe miles, before high miles
        self.assertEqual(best(scored(0, 3, 0), scored(2, 2, 2, hours=20)), 1)
        # 3. fewest high miles, before average risk
        self.assertEqual(best(scored(0, 0, 2, 0, 0), scored(1, 1, 1, 1, 1, hours=20)), 1)
        # 4. lowest average risk, before time
        self.assertEqual(best(scored(1, 1, 1), scored(0, 1, 0, hours=20)), 1)
        # 5. shortest time
        self.assertEqual(best(scored(0, 1, 0, hours=11), scored(0, 1, 0, hours=10)), 1)
        # Missing forecasts are not treated as good weather
        self.assertEqual(best(scored(0, None, 0), scored(3, 3, 3, hours=20)), 1)
        # When every route has no-travel weather, the least of it comes first
        self.assertEqual(best(scored(4, 4, 0), scored(4, 0, 0, hours=20)), 1)


class GeoTests(TestCase):
    def line(self):
        coords = [[40.0, -100 + i * 0.1] for i in range(21)]
        at = [0.0]
        for a, b in zip(coords, coords[1:]):
            at.append(at[-1] + miles(a, b))
        return Route("x", coords, at, [m * 60 for m in at])

    def test_checkpoints_and_eta(self):
        r = self.line()  # about 106 miles at 60 mph
        marks = r.checkpoint_miles(25)
        self.assertEqual(marks[:5], [0, 25, 50, 75, 100])
        self.assertAlmostEqual(marks[-1], r.length)
        self.assertAlmostEqual(r.at_mile(50)[2], 3000, delta=1)

    def test_polyline(self):
        coords = [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]]
        self.assertEqual(decode_polyline6(encode(coords)), coords)

    def test_spur(self):
        r = self.line()
        self.assertFalse(has_spur(r, r.coords[10]))
        there = r.coords[:11]
        coords = there + there[-2::-1]
        back = Route("x", coords, r.mile_at, r.sec_at)
        self.assertTrue(has_spur(back, r.coords[10]))

    def test_join(self):
        r = self.line()
        both = join([r, r])
        self.assertEqual(len(both.coords), len(both.mile_at))
        self.assertAlmostEqual(both.length, 2 * r.length)
        self.assertAlmostEqual(both.seconds, 2 * r.seconds)

    def test_grid_is_capped_and_covers_route(self):
        r = self.line()
        g = corridor_grid([r.coords], max_cells=60)
        self.assertLessEqual(len(g["cells"]), 60)
        (south, west), (north, east) = g["bounds"]
        self.assertTrue(all(south < p[0] < north and west < p[1] < east for p in r.coords))


def fake_get(calls):
    """Answers in the same shape as the real services."""

    def respond(url, params=None, timeout=30):
        calls.append(url)
        if "valhalla" in url:
            assert " " not in params["json"], "Valhalla can't read spaces"
            stops = json.loads(params["json"])["locations"]
            pts = [[s["lat"], s["lon"]] for s in stops]
            coords = []
            for a, b in zip(pts, pts[1:]):
                n = 100
                coords += [
                    [a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n]
                    for i in range(n)
                ]
            coords.append(pts[-1])
            dist = sum(miles(a, b) for a, b in zip(coords, coords[1:]))
            step = {
                "time": dist * 60, "length": dist, "street_names": ["I 80 East"],
                "begin_shape_index": 0, "end_shape_index": len(coords) - 1,
            }
            return 200, {"trip": {"legs": [{"shape": encode(coords), "maneuvers": [step]}]}}
        if "/v1/forecast" in url:
            t0 = int(time.time()) // 86400 * 86400
            hours = params["forecast_days"] * 24
            one = {
                "timezone": "America/Denver",
                "hourly": {
                    "time": [t0 + h * 3600 for h in range(hours)],
                    "wind_speed_10m": [30.0] * hours,
                    "wind_gusts_10m": [41.0] * hours,
                    "rain": [0.05] * hours,
                    "showers": [0.06] * hours,
                    "snowfall": [0.0] * hours,
                    "temperature_2m": [50.0] * hours,
                },
            }
            n = len(params["latitude"].split(","))
            return 200, one if n == 1 else [one] * n
        raise AssertionError(url)

    return respond


@override_settings(DEMO_DATA=False)
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def body(self, **changes):
        leave = datetime.now(timezone.utc) + timedelta(hours=12)
        return {
            "origin": DENVER, "destination": CHICAGO,
            "departure": leave.strftime("%Y-%m-%dT%H:%M"), "load_lb": 30000, "every": 50,
        } | changes

    def post(self, **changes):
        return self.client.post("/api/plan/", self.body(**changes), content_type="application/json")

    def test_plan_and_heatmap(self):
        calls = []
        with mock.patch.object(providers, "_get", fake_get(calls)):
            res = self.post(destination=OMAHA)
            self.assertEqual(res.status_code, 200, res.content)
            plan = res.json()
            heat = self.client.get(f"/api/plans/{plan['id']}/heatmap/").json()
        self.assertEqual([r["id"] for r in plan["routes"]], ["A", "B", "C"])
        self.assertEqual(plan["recommended"], "A")  # same weather, so the fastest wins
        for r in plan["routes"]:
            for c in r["checkpoints"]:
                self.assertEqual(c["weather"]["rain"], 0.11)  # rain + showers
                self.assertEqual(c["level"], 1)
            etas = [c["eta"] for c in r["checkpoints"]]
            self.assertEqual(etas, sorted(etas))
            self.assertEqual(etas[-1], r["arrival"])
        self.assertEqual(plan["routes"][0]["name"], "I 80")
        self.assertEqual(len(heat["cells"][0]["wind"]), 49)
        self.assertEqual(heat["cells"][0]["wind"][48], 1.5)
        self.assertEqual(plan["ranking"][0], "A")
        for r in plan["routes"]:
            self.assertAlmostEqual(sum(r["level_miles"]), r["miles"], delta=0.3)
        # Departure is read as local time at the origin, not UTC.
        sent = datetime.fromisoformat(self.body()["departure"]).replace(tzinfo=timezone.utc)
        self.assertIn(round((plan["departure"] - sent.timestamp()) / 3600), (6, 7))

    def test_osrm_takes_over_when_truck_router_is_down(self):
        def get(url, params=None, timeout=30):
            if "valhalla" in url:
                return 400, {"error_code": 154}
            if "osrm" in url:
                if ";" in url and url.count(";") > 1:
                    return 400, {}
                pts = [[39.739, -104.985], [40.8, -96.0], [41.878, -87.63]]
                legs = [{"summary": "I-80", "annotation": {
                    "distance": [800000, 700000], "duration": [30000, 26000]}}]
                return 200, {"code": "Ok", "routes": [{"geometry": encode(pts), "legs": legs}]}
            return fake_get([])(url, params)

        with mock.patch.object(providers, "_get", get):
            plan = self.post().json()
        self.assertEqual(plan["routes"][0]["seconds"], round(56000 * 1.15))
        self.assertIn("car router", plan["notes"][0])

    def test_long_trip_uses_truck_routing_in_legs(self):
        asked = []

        def get(url, params=None, timeout=30):
            if "osrm" in url:
                lonlat = [p.split(",") for p in url.rsplit("/", 1)[1].split(";")]
                pts = [[float(b), float(a)] for a, b in lonlat]
                gaps = [miles(a, b) * 1609.344 for a, b in zip(pts, pts[1:])]
                legs = [{"summary": "I 80", "annotation": {
                    "distance": [g], "duration": [g / 25]}} for g in gaps]
                return 200, {"code": "Ok", "routes": [{"geometry": encode(pts), "legs": legs}]}
            if "valhalla" in url:
                a, b = json.loads(params["json"])["locations"]
                asked.append(miles((a["lat"], a["lon"]), (b["lat"], b["lon"])))
            return fake_get([])(url, params)

        with mock.patch.object(providers, "_get", get):
            plan = self.post().json()
        self.assertEqual(len(plan["routes"]), 3)
        self.assertEqual(plan["notes"], [])  # no car-routing warning
        self.assertLess(max(asked), 932)
        self.assertGreater(plan["routes"][0]["miles"], max(asked))

    def test_very_long_trips_stay_under_the_weather_limit(self):
        points = [(30 + i % 3 * 5, -120 + i * 0.05) for i in range(1000)]
        asked = []

        def get(url, params=None, timeout=30):
            asked.extend(params["latitude"].split(","))
            return fake_get([])(url, params)

        with mock.patch.object(providers, "_get", get):
            self.assertEqual(len(providers.fetch_weather(points, 3)), 1000)
        self.assertLessEqual(len(asked), providers.MAX_PLACES)

    def test_wrong_input(self):
        with mock.patch.object(providers, "_get", fake_get([])):
            for change in (
                {"every": 30}, {"load_lb": -1}, {"load_lb": 90000}, {"departure": "soon"},
                {"departure": "2020-01-01T08:00"}, {"departure": "2099-01-01T08:00"},
                {"departure": "2026-13-45T08:00"}, {"destination": DENVER}, {"origin": {}},
            ):
                res = self.post(**change)
                self.assertEqual(res.status_code, 400, change)
                self.assertTrue(res.json()["error"])

    def test_weather_limit_is_reported(self):
        def get(url, params=None, timeout=30):
            return 429, {"error": True, "reason": "Daily API request limit exceeded."}

        with mock.patch.object(providers, "_get", get):
            res = self.post()
        self.assertEqual(res.status_code, 502)
        self.assertIn("request limit", res.json()["error"])

    def test_precipitation_uses_the_hour_being_driven(self):
        hourly = {
            "time": [0, 3600, 7200], "wind_speed_10m": [10, 40, 5], "wind_gusts_10m": [1, 2, 3],
            "rain": [9, 0.2, 0.7], "showers": [0, 0, 0], "snowfall": [0, 0, 0],
            "temperature_2m": [1, 2, 3],
        }
        f = providers.Forecast({"timezone": "UTC", "hourly": hourly})
        self.assertEqual(f.at(1800)["rain"], 0.2)  # stamped 01:00, covers 00:00-01:00
        self.assertEqual(f.at(1800)["wind"], 40)
        self.assertEqual(f.at(3600)["rain"], 0.7)
        self.assertIsNone(f.at(7200))
        self.assertIsNone(f.at(-1))

    def test_places_with_half_hour_time_zones(self):
        hourly = {
            "time": [1800, 5400, 9000], "wind_speed_10m": [10, 40, 5],
            "wind_gusts_10m": [1, 2, 3], "rain": [0, 0.2, 0.7], "showers": [0, 0, 0],
            "snowfall": [0, 0, 0], "temperature_2m": [1, 2, 3],
        }
        f = providers.Forecast({"timezone": "Asia/Kolkata", "hourly": hourly})
        self.assertEqual(f.at(3600)["rain"], 0.2)
        self.assertEqual(f.at(5400)["rain"], 0.7)
