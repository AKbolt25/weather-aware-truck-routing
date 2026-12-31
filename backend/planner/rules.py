"""The brief's risk table, load rules and route ranking. All decisions live here."""

LEVELS = ["Low", "Moderate", "High", "Severe", "No travel"]

# Lower edge of Moderate, High, Severe and No travel.
THRESHOLDS = {
    "wind": [25, 35, 45, 55],  # mph
    "rain": [0.10, 0.25, 0.50, 1.00],  # in/hr
    "snow": [0.5, 1.0, 2.0, 3.0],  # in/hr
}
# The table says wind stops travel at ">=55" but rain and snow only above (">")
# their limit. Every other shared edge (such as 0.25) takes the higher level.
NO_TRAVEL_INCLUSIVE = {"wind": True, "rain": False, "snow": False}

# (wind from, load over, level it becomes). 55 mph and up is No travel for any load.
LOAD_RULES = [
    (45, 30_000, 4),
    (35, 40_000, 3),
]


def severity(metric, value, load_lb=0):
    """Weather value -> 0.0-4.0. The whole part is the level; the rest is how far
    it is towards the next one, which shades the heatmap."""
    if value is None:
        return None
    edges = [0, *THRESHOLDS[metric]]
    top = edges[-1]
    if value > top or (value == top and NO_TRAVEL_INCLUSIVE[metric]):
        return 4.0
    level = max(i for i in range(4) if value >= edges[i])
    part = min(0.99, (value - edges[level]) / (edges[level + 1] - edges[level]))
    if metric == "wind":
        for wind_from, load_over, becomes in LOAD_RULES:
            if value >= wind_from and load_lb > load_over and becomes > level:
                return 4.0 if becomes == 4 else becomes + part
    return level + part


def load_notes(load_lb):
    """The load rules that apply to this truck, in words."""
    notes = []
    if load_lb > 30_000:
        notes.append("This load is over 30,000 lb, so wind of 45 mph or more means no travel.")
    if load_lb > 40_000:
        notes.append("It is also over 40,000 lb, so wind of 35 to 44 mph counts as severe.")
    return notes


def assess(weather, load_lb):
    """Risk of one checkpoint: the worst of wind (after load rules), rain and snow."""
    if weather is None:
        return {"level": None, "cause": None, "load_raised": False}
    sevs = {m: severity(m, weather[m], load_lb) for m in THRESHOLDS}
    cause = max(sevs, key=sevs.get)
    level = int(sevs[cause])
    return {
        "level": level,
        "cause": cause if level else None,
        "load_raised": cause == "wind" and level > int(severity("wind", weather["wind"])),
    }


def measure(route):
    """Adds how many miles of the route fall under each risk level.

    A checkpoint stands for the road from halfway to the previous checkpoint to
    halfway to the next one, so every mile is counted exactly once.
    """
    cps = route["checkpoints"]
    marks = [c["mile"] for c in cps]
    edges = [0, *((a + b) / 2 for a, b in zip(marks, marks[1:])), marks[-1]]
    level_miles, unknown = [0.0] * len(LEVELS), 0.0
    for c, start, end in zip(cps, edges, edges[1:]):
        if c["level"] is None:
            unknown += end - start
        else:
            level_miles[c["level"]] += end - start
    known = sum(level_miles)
    levels = [c["level"] for c in cps if c["level"] is not None]
    route["level_miles"] = [round(m, 1) for m in level_miles]
    route["unknown_miles"] = round(unknown, 1)
    route["average"] = (
        round(sum(i * m for i, m in enumerate(level_miles)) / known, 2) if known else None
    )
    route["worst"] = max(levels, default=None)


def rank_key(route):
    """Order of the brief: avoid No travel, then fewest Severe miles, fewest High
    miles, lowest average risk, shortest time. Lowest key wins.

    Miles are compared whole, so a rounding difference can't decide a route.
    Stretches with no forecast count against a route before anything but No travel,
    because missing data is not good news.
    """
    m = route["level_miles"]
    average = 9 if route["average"] is None else round(route["average"], 1)
    return (m[4], round(route["unknown_miles"]), round(m[3]), round(m[2]), average, route["seconds"])


def rank(routes):
    """Measures every route and returns their indexes, best first."""
    for r in routes:
        measure(r)
    return sorted(range(len(routes)), key=lambda i: rank_key(routes[i]))
