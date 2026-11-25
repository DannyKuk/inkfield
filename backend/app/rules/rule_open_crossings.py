"""Rule 7: no long open crossings on the main routes."""

import numpy as np
from scipy.ndimage import distance_transform_edt

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.grid import Grid
from app.rules.route_guard import route_problem
from app.rules.routes import Route

NAME = "No long open crossings"


def longest_open_stretch(
    route: Route, near_cover: np.ndarray, grid: Grid
) -> tuple[float, int, int]:
    """(length, first, last point index) of the longest walk out of cover: from the last point near
    cover to the next one (or to the route's end)."""
    covered = np.array([near_cover[grid.cell_of((p[0], p[1]))] for p in route.points])
    cum, last_index = route.cumulative, len(covered) - 1
    best = (0.0, 0, 0)
    i = 0
    while i <= last_index:
        if covered[i]:
            i += 1
            continue
        j = i
        while j < last_index and not covered[j + 1]:
            j += 1
        first, last = max(i - 1, 0), min(j + 1, last_index)
        if cum[last] - cum[first] > best[0]:
            best = (float(cum[last] - cum[first]), first, last)
        i = j + 1
    return best


@rule(7)
def open_crossings(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("open_crossings")
    limit, radius = cfg["max_open_m"], cfg["cover_radius_m"]
    m = ctx.layout.markers
    where = [m.spawn_a, m.spawn_b, m.objective]
    problem = route_problem(ctx)
    if problem:
        return RuleResult(7, NAME, cfg["type"], False, None, float(limit), "m", problem, where)
    grid = ctx.grid  # walls and covers only: the map's edge is not cover
    near_cover = np.zeros(grid.shape, bool)
    if grid.blocked.any():  # the distance transform needs something to measure from
        near_cover = distance_transform_edt(grid.walkable, sampling=grid.cell_m) <= radius
    worst: tuple[float, str, Route, int, int] | None = None
    for name, route in ctx.main_routes.items():
        found = longest_open_stretch(route, near_cover, grid)
        if worst is None or found[0] > worst[0]:
            worst = (found[0], name, route, found[1], found[2])
    length, name, route, first, last = worst
    length = round(length, 1)
    passed = length <= limit
    if passed:
        text = (
            f"No stretch of the routes to X is open for more than {limit:g} m "
            f"(longest: {length:.1f} m without cover within {radius:g} m)."
        )
    else:
        text = (
            f"The walk from spawn {name} to X is open for {length:.1f} m "
            f"(no cover within {radius:g} m); keep it under {limit:g} m."
        )
    if length > 0:
        where = [tuple(map(float, route.points[first])), tuple(map(float, route.points[last]))]
    return RuleResult(7, NAME, cfg["type"], passed, length, float(limit), "m", text, where)
