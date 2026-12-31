"""Distances, route geometry and the heatmap grid. No Django, no network."""

import math
from bisect import bisect_right

EARTH_MI = 3958.8


def miles(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = (
        math.sin((la2 - la1) / 2) ** 2
        + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    )
    return 2 * EARTH_MI * math.asin(math.sqrt(h))


def decode_polyline6(text):
    coords, lat, lon, i = [], 0, 0, 0
    while i < len(text):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                b = ord(text[i]) - 63
                i += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        coords.append([lat / 1e6, lon / 1e6])
    return coords


class Route:
    """A path with miles and seconds from the start known at every point."""

    def __init__(self, name, coords, mile_at, sec_at):
        self.name, self.coords, self.mile_at, self.sec_at = name, coords, mile_at, sec_at

    @property
    def length(self):
        return self.mile_at[-1]

    @property
    def seconds(self):
        return self.sec_at[-1]

    def at_mile(self, mile):
        """-> (lat, lon, seconds) interpolated along the path."""
        i = min(max(bisect_right(self.mile_at, mile), 1), len(self.coords) - 1)
        m0, m1 = self.mile_at[i - 1], self.mile_at[i]
        f = min(1, max(0, (mile - m0) / (m1 - m0))) if m1 > m0 else 0
        a, b = self.coords[i - 1], self.coords[i]
        s0, s1 = self.sec_at[i - 1], self.sec_at[i]
        return a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), s0 + f * (s1 - s0)

    def checkpoint_miles(self, every):
        """Start, every N miles, and the end."""
        n = int(self.length // every)
        marks = [i * every for i in range(n + 1)]
        if len(marks) > 1 and self.length - marks[-1] < every * 0.1:
            marks.pop()  # avoid two checkpoints on top of each other at the end
        return [*marks, self.length]

    def samples(self, every):
        n = max(1, math.ceil(self.length / every))
        return [self.at_mile(self.length * i / n)[:2] for i in range(n + 1)]

    def thinned(self, max_points=3000):
        """Fewer points for the browser: -> (coords, seconds)."""
        gap, last, keep = self.length / max_points, -math.inf, []
        for i, m in enumerate(self.mile_at):
            if m - last >= gap or i == len(self.mile_at) - 1:
                keep.append(i)
                last = m
        return (
            [[round(x, 5) for x in self.coords[i]] for i in keep],
            [round(self.sec_at[i]) for i in keep],
        )


def join(legs):
    """One route from legs that follow each other."""
    first, *rest = legs
    coords, mile_at, sec_at = list(first.coords), list(first.mile_at), list(first.sec_at)
    for leg in rest:
        m, s = mile_at[-1], sec_at[-1]
        coords += leg.coords[1:]
        mile_at += [m + x for x in leg.mile_at[1:]]
        sec_at += [s + x for x in leg.sec_at[1:]]
    names = dict.fromkeys(n for leg in legs for n in leg.name.split(", ") if n)
    return Route(", ".join(list(names)[:3]), coords, mile_at, sec_at)


def share_apart(route, others):
    """Share of `route` (0-1) that runs away from every route in `others`."""
    step = max(0.5, route.length / 200)
    apart = min(1.0, max(0.3, route.length * 0.005))  # miles; less on short trips
    known = [p for o in others for p in o.samples(min(step, apart))]
    points = route.samples(step)
    return sum(all(miles(p, q) > apart for q in known) for p in points) / len(points)


def has_spur(route, via):
    """True if the route drives to `via` and straight back the same way."""
    i = min(range(len(route.coords)), key=lambda k: miles(route.coords[k], via))
    m, d = route.mile_at[i], min(5, route.length * 0.03)
    return miles(route.at_mile(m - d)[:2], route.at_mile(m + d)[:2]) < d * 0.4


def offset_point(route, along, share):
    """A point beside the route: `along` it (0-1), then to one side by `share` of
    the straight distance between its ends."""
    a, b = route.coords[0], route.coords[-1]
    mid = route.at_mile(route.length * along)
    k = math.cos(math.radians(mid[0]))
    dy, dx = b[0] - a[0], (b[1] - a[1]) * k
    return [mid[0] + dx * share, mid[1] - dy * share / k]


def _project(lat, lon):
    """Web-Mercator, so the grid lines up with the map image exactly."""
    return math.radians(lon), math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def _unproject(x, y):
    return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2), math.degrees(x)


def corridor_grid(geometries, max_cells=160):
    """Square cells covering a band around the routes.

    Cells grow until there are at most `max_cells`, which caps weather calls.
    -> {"cols", "rows", "bounds", "cells": [(col, row, lat, lon)]}, row 0 = north
    """
    paths = [[_project(*p) for p in g] for g in geometries]
    points = [p for path in paths for p in path]
    x0, y0 = min(p[0] for p in points), min(p[1] for p in points)
    mid_lat = _unproject(x0, (y0 + max(p[1] for p in points)) / 2)[0]
    mile = 1 / (EARTH_MI * math.cos(math.radians(mid_lat)))
    size = 6 * mile
    while True:
        band = max(15 * mile, 1.3 * size)
        reach = math.ceil(band / size)
        cells = set()
        for path in paths:
            last = None
            for x, y in path:
                if last and math.hypot(x - last[0], y - last[1]) < size / 3:
                    continue
                last = (x, y)
                c, r = int((x - x0) // size), int((y - y0) // size)
                for i in range(c - reach, c + reach + 1):
                    for j in range(r - reach, r + reach + 1):
                        cx, cy = x0 + (i + 0.5) * size, y0 + (j + 0.5) * size
                        if math.hypot(cx - x, cy - y) <= band:
                            cells.add((i, j))
        if len(cells) <= max_cells:
            break
        size *= 1.25
    c0, c1 = min(c for c, _ in cells), max(c for c, _ in cells)
    r0, r1 = min(r for _, r in cells), max(r for _, r in cells)
    south, west = _unproject(x0 + c0 * size, y0 + r0 * size)
    north, east = _unproject(x0 + (c1 + 1) * size, y0 + (r1 + 1) * size)
    return {
        "cols": c1 - c0 + 1,
        "rows": r1 - r0 + 1,
        "bounds": [[south, west], [north, east]],
        "cells": [
            (c - c0, r1 - r, *_unproject(x0 + (c + 0.5) * size, y0 + (r + 0.5) * size))
            for c, r in sorted(cells)
        ],
    }
