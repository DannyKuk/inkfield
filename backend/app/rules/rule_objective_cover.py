"""Rule 4: X has cover within a short walk that both spawns can reach."""

import numpy as np

from app.layout import Cover
from app.rules.base import RuleContext, RuleResult, rule
from app.rules.grid import point_in_polygon
from app.rules.paths import distance_field
from app.rules.route_guard import route_problem

NAME = "X has cover"
UNIT = "covers near X"


def distance_to_cover(cover: Cover, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Distance in metres from each point to the cover's shape (0 inside it)."""
    pts = cover.points
    best = np.full(np.shape(xs), np.inf)
    for i, (ax, ay) in enumerate(pts):
        bx, by = pts[i - 1]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else np.clip(((xs - ax) * dx + (ys - ay) * dy) / length2, 0, 1)
        best = np.minimum(best, np.hypot(xs - (ax + t * dx), ys - (ay + t * dy)))
    return np.where(point_in_polygon(xs, ys, pts), 0.0, best)


def _centre(cover: Cover) -> tuple[float, float]:
    xs, ys = zip(*cover.points, strict=True)
    return sum(xs) / len(xs), sum(ys) / len(ys)


@rule(4)
def objective_cover(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("objective_cover")
    near, reach, wanted = cfg["max_distance_m"], cfg["reach_m"], cfg["min_count"]
    m = ctx.layout.markers
    problem = route_problem(ctx)
    if problem:
        return RuleResult(
            4, NAME, cfg["type"], False, None, float(wanted), UNIT, problem, [m.objective]
        )
    grid = ctx.map_grid
    from_x = distance_field(grid, m.objective)  # walking distance, so walls count
    both = np.isfinite(distance_field(grid, m.spawn_a)) & np.isfinite(
        distance_field(grid, m.spawn_b)
    )
    reachable_close = grid.walkable & both & (from_x <= near)
    centres = grid.centres
    usable = [
        cover
        for cover in ctx.layout.covers
        if (
            reachable_close & (distance_to_cover(cover, centres[..., 0], centres[..., 1]) <= reach)
        ).any()
    ]
    count = len(usable)
    passed = count >= wanted
    if passed:
        text = f"X has cover within {near:g} m on foot that both spawns can reach ({count})."
    else:
        text = f"No cover is within {near:g} m of X on foot that both spawns can reach."
    where = [m.objective] + [_centre(c) for c in usable]
    return RuleResult(4, NAME, cfg["type"], passed, float(count), float(wanted), UNIT, text, where)
