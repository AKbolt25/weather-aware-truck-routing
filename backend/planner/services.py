"""Puts routes, weather and rules together."""

import time
from datetime import timedelta
from zoneinfo import ZoneInfo

from . import providers, rules
from .geo import corridor_grid
from .models import TripPlan

MAX_DAYS_AHEAD = 14
HEATMAP_HOURS = 48


class InvalidDeparture(ValueError):
    pass


def _days_needed(until):
    """Forecast days to request so that `until` is covered (service max is 16)."""
    return min(16, max(2, int((until - time.time()) // 86400) + 3))


def plan_trip(origin, dest, departure_local, load_lb, every):
    a, b = (origin["lat"], origin["lon"]), (dest["lat"], dest["lon"])

    # The driver types a wall-clock time at the origin, so find its time zone.
    tz = providers.fetch_weather([a], 2)[0].tz
    departure = departure_local.replace(tzinfo=ZoneInfo(tz)).timestamp()
    if departure < time.time() - 3600:
        raise InvalidDeparture(f"That time has already passed at the origin ({tz}).")
    if departure > time.time() + timedelta(days=MAX_DAYS_AHEAD).total_seconds():
        raise InvalidDeparture(
            f"Forecasts only reach {MAX_DAYS_AHEAD} days ahead. Pick an earlier departure."
        )

    routes, note = providers.find_routes(a, b, load_lb)
    spots = [
        [(mile, *r.at_mile(mile)) for mile in r.checkpoint_miles(every)] for r in routes
    ]
    latest = departure + max(r.seconds for r in routes)
    days = _days_needed(max(latest, departure + HEATMAP_HOURS * 3600))
    forecasts = iter(
        providers.fetch_weather([(s[1], s[2]) for group in spots for s in group], days)
    )

    result = []
    for letter, r, group in zip("ABC", routes, spots):
        checkpoints = []
        for mile, lat, lon, seconds in group:
            forecast = next(forecasts)
            eta = departure + seconds
            weather = forecast.at(eta)
            checkpoints.append(
                {
                    "mile": round(mile, 1),
                    "lat": round(lat, 5),
                    "lon": round(lon, 5),
                    "eta": round(eta),
                    "tz": forecast.tz,
                    "weather": weather,
                    **rules.assess(weather, load_lb),
                }
            )
        geometry, geometry_seconds = r.thinned()
        result.append(
            {
                "id": letter,
                "name": r.name,
                "miles": round(r.length, 1),
                "seconds": round(r.seconds),
                "arrival": round(departure + r.seconds),
                "geometry": geometry,
                "geometry_seconds": geometry_seconds,
                "checkpoints": checkpoints,
            }
        )
    order = rules.rank(result)
    best = result[order[0]]
    safe = best["worst"] is not None and best["worst"] < 4

    plan = TripPlan.objects.create(
        departure=round(departure),
        load_lb=load_lb,
        horizon_days=days,
        geometries=[r["geometry"] for r in result],
    )
    notes = [note] if note else []
    if len(result) < 3:
        notes.append(f"Only {len(result)} distinct route(s) could be found for this trip.")
    return {
        "id": str(plan.id),
        "origin": origin,
        "destination": dest,
        "departure": round(departure),
        "load_lb": load_lb,
        "every": every,
        "routes": result,
        "recommended": best["id"] if safe else None,
        "ranking": [result[i]["id"] for i in order],
        "reason": explain(result, order, safe),
        "notes": notes,
        "load_notes": rules.load_notes(load_lb),
    }


def _duration(seconds):
    h, m = divmod(round(seconds / 60), 60)
    return f"{h} h {m} min" if h else f"{m} min"


def _miles(n):
    return "under 1 mile" if n < 1 else "1 mile" if round(n) == 1 else f"{round(n)} miles"


def explain(routes, order, safe):
    """Why the first route in `order` was picked, naming the rule that decided it."""
    best = routes[order[0]]
    if best["worst"] is None:
        return "There is no forecast for these arrival times, so no route can be recommended."
    if not safe:
        return (
            "Every route crosses no-travel weather at this departure time. "
            f"Route {best['id']} has the least of it ({_miles(best['level_miles'][4])}). "
            "Try a later departure."
        )
    if len(routes) == 1:
        return f"It is the only route found. Its worst risk is {rules.LEVELS[best['worst']].lower()}."

    # Answer "why not the fastest?" when the pick is slower, else compare the runner-up.
    fastest = min(routes, key=lambda r: r["seconds"])
    other = fastest if fastest is not best else routes[order[1]]
    name = f"route {other['id']}"
    mine, theirs = rules.rank_key(best), rules.rank_key(other)
    decided = next((i for i, (x, y) in enumerate(zip(mine, theirs)) if x != y), 5)
    text = [
        f"It avoids no-travel weather, which covers {_miles(other['level_miles'][4])} of {name}.",
        f"It has a forecast for more of the way than {name}.",
        f"It has fewer miles at severe risk than {name}: {mine[2]} against {theirs[2]}.",
        f"It has fewer miles at high risk than {name}: {mine[3]} against {theirs[3]}.",
        f"Its average risk is lower than on {name}: {mine[4]} against {theirs[4]}, "
        "on a scale from 0 (low) to 4 (no travel).",
        f"Its weather risk matches {name}, and it is faster.",
    ][decided]
    if best is fastest:
        if decided < 5:
            text += " It is also the fastest."
    else:
        text += f" It takes {_duration(best['seconds'] - fastest['seconds'])} longer."
    if best["worst"] == 3:
        text += " Part of it is still severe, so a later departure may be safer."
    if best["unknown_miles"]:
        text += f" {_miles(best['unknown_miles'])} of it has no forecast yet. Check again before leaving."
    return text


def build_heatmap(plan):
    grid = corridor_grid(plan.geometries)
    cells = grid.pop("cells")
    forecasts = providers.fetch_weather([c[2:] for c in cells], plan.horizon_days)
    out = []
    for (col, row, _, _), forecast in zip(cells, forecasts):
        hours = [forecast.at(plan.departure + h * 3600) for h in range(HEATMAP_HOURS + 1)]
        out.append(
            {
                "col": col,
                "row": row,
                **{
                    m: [
                        w and round(rules.severity(m, w[m], plan.load_lb), 2)
                        for w in hours
                    ]
                    for m in rules.THRESHOLDS
                },
            }
        )
    return {**grid, "start": plan.departure, "hours": HEATMAP_HOURS, "cells": out}
