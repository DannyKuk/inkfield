"""Rule 4: X has cover that both spawns can walk to."""

import numpy as np

from app.layout import Cover
from app.rules.base import RuleContext, RuleResult, buried_text, rule
from app.rules.grid import point_in_polygon
from app.rules.paths import distance_field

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


@rule(4)
def objective_cover(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("objective_cover")
    near, reach, wanted = cfg["max_distance_m"], cfg["reach_m"], cfg["min_count"]
    m = ctx.layout.markers
    buried = ctx.unplaced(**{"spawn A": m.spawn_a, "spawn B": m.spawn_b, "X": m.objective})
    if buried:
        text = buried_text(buried, "cover can't be checked")
        return RuleResult(
            4, NAME, cfg["type"], False, None, float(wanted), UNIT, text, [m.objective]
        )
    grid = ctx.map_grid
    from_a, from_b = distance_field(grid, m.spawn_a), distance_field(grid, m.spawn_b)
    both = np.isfinite(from_a) & np.isfinite(from_b)  # cells both teams can walk to
    centres = grid.centres
    close, usable = [], []
    for cover in ctx.layout.covers:
        if distance_to_cover(cover, *map(np.array, m.objective)) > near:
            continue
        close.append(cover)
        # a free cell beside the cover, within reach_m of its edge, that both teams can walk to
        beside = (
            grid.walkable
            & both
            & (distance_to_cover(cover, centres[..., 0], centres[..., 1]) <= reach)
        )
        if beside.any():
            usable.append(cover)
    count = len(usable)
    passed = count >= wanted
    if passed:
        text = f"X has cover within {near:g} m that both spawns can walk to ({count})."
    elif close:
        text = f"Cover within {near:g} m of X can't be walked to from both spawns."
    else:
        text = f"There is no cover within {near:g} m of X."
    where = [m.objective] + [_centre(c) for c in usable]
    return RuleResult(4, NAME, cfg["type"], passed, float(count), float(wanted), UNIT, text, where)


def _centre(cover: Cover) -> tuple[float, float]:
    xs, ys = zip(*cover.points, strict=True)
    return sum(xs) / len(xs), sum(ys) / len(ys)
