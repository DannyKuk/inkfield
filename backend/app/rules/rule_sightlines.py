"""Rule 8: no extreme sightlines along the main routes."""

import math

import numpy as np

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.rays import Bounds, Scene, longest_line
from app.rules.route_guard import route_problem
from app.rules.routes import Route

NAME = "No extreme sightlines"


def map_bounds(ctx: RuleContext) -> Bounds:
    """The rectangle lines end at: the map's drawn extent (the whole size without walls)."""
    grid = ctx.map_grid
    inside = ~(grid.blocked & ~ctx.grid.blocked)  # cells not cut off as outside the map
    rows, cols = np.nonzero(inside)
    w, d = grid.size_m
    return (
        float(cols.min() * grid.cell_m),
        float(rows.min() * grid.cell_m),
        float(min((cols.max() + 1) * grid.cell_m, w)),
        float(min((rows.max() + 1) * grid.cell_m, d)),
    )


def sample_points(route: Route, every_m: float) -> np.ndarray:
    """Route points about every `every_m` along it, the start and X included."""
    cum = route.cumulative
    keep = np.searchsorted(cum, np.arange(0.0, cum[-1], every_m))
    return route.points[np.union1d(keep, [len(cum) - 1])]


@rule(8)
def sightlines(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("sightlines")
    limit = cfg["max_line_m"]
    m = ctx.layout.markers
    where = [m.spawn_a, m.spawn_b, m.objective]
    problem = route_problem(ctx)
    if problem:
        return RuleResult(8, NAME, cfg["type"], False, None, float(limit), "m", problem, where)
    scene = Scene(ctx.layout, map_bounds(ctx))
    worst, seen = None, set()
    for name, route in ctx.main_routes.items():
        spots = sample_points(route, cfg["sample_every_m"])
        fresh = [tuple(p) for p in spots.tolist() if tuple(p) not in seen]  # the walks share a tail
        seen.update(fresh)
        found = longest_line(
            scene, np.array(fresh).reshape(-1, 2), worst[0][0] if worst else -math.inf
        )
        if found is not None:
            worst = (found, name)
    (length, start, end), name = worst
    length = round(length, 1)
    passed = length <= limit
    if passed:
        text = (
            f"No open line along the routes to X is longer than {limit:g} m "
            f"(longest: {length:.1f} m)."
        )
    else:
        text = (
            f"The walk from spawn {name} to X has a clear line of sight {length:.1f} m long; "
            f"keep it under {limit:g} m."
        )
    return RuleResult(8, NAME, cfg["type"], passed, length, float(limit), "m", text, [start, end])
