"""Saved routes and made-up storms for DEMO_DATA=1: works offline and shows every
risk level even on a calm day. Never used unless that setting is on."""

import math
import time

from .geo import Route, miles

CITIES = {
    "Denver, Colorado, United States": (39.739, -104.985),
    "Chicago, Illinois, United States": (41.878, -87.630),
    "Kansas City, Missouri, United States": (39.100, -94.579),
    "Dallas, Texas, United States": (32.777, -96.797),
    "Omaha, Nebraska, United States": (41.257, -95.935),
    "St. Louis, Missouri, United States": (38.627, -90.199),
    "Minneapolis, Minnesota, United States": (44.978, -93.265),
    "Memphis, Tennessee, United States": (35.150, -90.049),
    "Oklahoma City, Oklahoma, United States": (35.468, -97.516),
    "Salt Lake City, Utah, United States": (40.761, -111.891),
}


def places(query):
    q = query.strip().lower()
    return [
        {"label": name, "lat": lat, "lon": lon}
        for name, (lat, lon) in CITIES.items()
        if q in name.lower()
    ]


# Real truck routes from Denver to Chicago, saved from Valhalla on 31 Dec 2026
# (map data (c) OpenStreetMap contributors). Points are rounded to 0.01 degree.
_DENVER_CHICAGO = [
    ("I 80, I 76, I 88", 1010.9, 56827,
     r"\h7U`D134146:2DR1T1Z14B8>2D<R18h3L\1`1Z1FR1<LD\24NDP1>b21d18^25T2Gf2g1R47n3<X2Bf10X:@B2T1DT1>"
     r"6<F:>622d1Z1\1<61`8660H>j1<20V1:Z23f14B1j7;d30T15H1T25850062::<62>>8Z18>3V1>X10N@^10d2Ed14V2<"
     r"J2h1"),
    ("I 76, I 80, US 20", 1079.1, 61417,
     r"\h7U`D134146:2DR1T1Z14B8>2D<R12f1680h1L^1`1Z1FR1<LD\24NDP1>`21f18^29d2CV2_1Z3;\13\3<V2>R14P1>"
     r"008:2Z2j3D`10>60:AP21<8@2d21:R2:22l25:1^1860\31j33j10Z:5B2<680J1P64T55H0\1:80F5>1F760:523>9<0"
     r"<664<0h15<1P17<0R2;B0H663T1On21j1?P10@CN"),
    ("I 70, I 25, US 36", 1117.7, 62124,
     r"\h7U`D1341660B1D5>1j27P1;>e1R19<9P16X33L4H0j38Z10T48B1f19>W1R11n2?P10`1C^37F3V11\56Z10`2:\12`"
     r"1:H2T1<F2D3T54F7<5\11^1@R16T11\1420:<28@><`1L^1<3X12^26:2n23D1f4?R21R10@680P1<T15@4B567h14X11"
     r"V22>::2Z3<6D0V1R1@22DZ1b188D00@@HD@60D><08D>8:>822<:<LLX11J8Hb10<86:T14022"),
]


def _unpack(text):
    """Google's polyline format at 0.01 degree, shifted to start at "0"."""
    coords, pair, last, value, shift = [], [], [0, 0], 0, 0
    for ch in text:
        b = ord(ch) - 48
        value |= (b & 31) << shift
        shift += 5
        if b < 32:
            pair.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
            if len(pair) == 2:
                last = [last[0] + pair[0], last[1] + pair[1]]
                coords.append([last[0] / 100, last[1] / 100])
                pair = []
    return coords


def _route(name, coords, length, seconds):
    mile_at = [0.0]
    for a, b in zip(coords, coords[1:]):
        mile_at.append(mile_at[-1] + miles(a, b))
    scale = length / mile_at[-1]
    mile_at = [m * scale for m in mile_at]
    return Route(name, coords, mile_at, [m / length * seconds for m in mile_at])


def routes(origin, dest):
    denver = CITIES["Denver, Colorado, United States"]
    chicago = CITIES["Chicago, Illinois, United States"]
    if miles(origin, denver) < 5 and miles(dest, chicago) < 5:
        return [_route(name, _unpack(s), mi, sec) for name, mi, sec, s in _DENVER_CHICAGO]
    # Any other pair gets three plain arcs.
    made = []
    for name, bow, mph in (("Demo route 1", 0.02, 60), ("Demo route 2", 0.16, 60), ("Demo route 3", -0.17, 61)):
        coords = []
        for i in range(401):
            f = i / 400
            side = bow * math.sin(math.pi * f)
            dy, dx = dest[0] - origin[0], dest[1] - origin[1]
            coords.append([origin[0] + f * dy + side * dx * 0.78, origin[1] + f * dx - side * dy])
        length = 1.12 * sum(miles(a, b) for a, b in zip(coords, coords[1:]))
        made.append(_route(name, coords, length, length / mph * 3600))
    return sorted(made, key=lambda r: r.seconds)


# (kind, lat, lon at local midnight today, drift per hour, radius in miles, peak)
_STORMS = [
    ("snow", 41.8, -101.5, 0.02, 0.16, 90, 3.6),
    ("wind", 41.2, -99.5, 0.01, 0.13, 150, 47),
    ("rain", 38.0, -97.5, 0.01, 0.10, 90, 0.2),
    ("rain", 43.4, -92.0, 0.01, 0.08, 90, 1.3),
]


class Forecast:
    def __init__(self, lat, lon):
        self.lat, self.lon = lat, lon
        self.tz = "America/Denver" if lon < -101.5 else "America/Chicago"

    def at(self, t):
        now = time.time()
        if not now - 86400 <= t <= now + 15 * 86400:
            return None
        h = ((t - now // 86400 * 86400) / 3600) % 96
        out = {"wind": 9 + 5 * math.sin(self.lon + h / 6), "rain": 0.0, "snow": 0.0}
        for kind, lat, lon, dlat, dlon, radius, peak in _STORMS:
            d = miles((self.lat, self.lon), (lat + dlat * h, lon + dlon * h))
            out[kind] = max(out[kind], peak * math.exp(-((d / radius) ** 2)))
        return {
            "wind": round(out["wind"], 1),
            "gust": round(out["wind"] * 1.4, 1),
            "rain": round(out["rain"], 3) if out["rain"] > 0.005 else 0.0,
            "snow": round(out["snow"], 2) if out["snow"] > 0.02 else 0.0,
            "temp": round(30 + (41 - self.lat) * 4),
        }
