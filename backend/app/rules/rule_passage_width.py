"""Rule 9: passages wide enough (a way you must pass through is wide enough or closed)."""

from math import ceil, floor, hypot

import numpy as np

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.gaps import (
    Gap,
    Index,
    Point,
    build_index,
    crossing,
    find_gaps,
    free_run,
    obstacles,
)
from app.rules.grid import Grid, _mark_capsule
from app.rules.passages import one_per_passage
from app.rules.paths import distance_field

NAME = "Passages wide enough"
UNIT = "narrow gaps"


@rule(9)
def passage_width(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    # Widths are rounded to 0.1 m first so the shown numbers always match the verdict.
    index = build_index(obstacles(ctx))
    narrow = [g for g in find_gaps(ctx, min_m, index) if shut_m <= round(g.width, 1) < min_m]
    narrow = sorted(
        (g for g in narrow if is_way_through(ctx, g, narrow, cfg, index)),
        key=lambda g: g.width,
    )
    passages = one_per_passage(narrow, index, min_m, shut_m)
    where = [(round(g.where[0], 1), round(g.where[1], 1)) for g in passages]
    if not passages:
        text = f"Every passage is at least {min_m:.1f} m wide, or closed."
        return RuleResult(9, NAME, cfg["type"], True, 0.0, 0.0, UNIT, text, where)
    first = passages[0]
    if len(passages) == 1:
        text = f"A passage near ({where[0][0]}, {where[0][1]}) is only {first.width:.1f} m wide; "
    else:
        text = (
            f"{len(passages)} passages are narrower than {min_m:.1f} m; the narrowest, "
            f"near ({where[0][0]}, {where[0][1]}), is only {first.width:.1f} m wide; "
        )
    text += f"widen it to at least {min_m:.1f} m or close it with a wall."
    return RuleResult(9, NAME, cfg["type"], False, float(len(passages)), 0.0, UNIT, text, where)


# --- is it a way you must go through ---------------------------------------------------------


def is_way_through(
    ctx: RuleContext, gap: Gap, narrow: list[Gap], cfg: dict, index: Index | None = None
) -> bool:
    """Would shutting every narrow gap cut ground off, or force a walk of more than `detour_m`
    extra around the gap? All are shut together so two narrow doors don't vouch for each other."""
    detour_m, probe_m = cfg["detour_m"], cfg["probe_m"]
    grid = ctx.map_grid
    cell = grid.cell_m
    (ax, ay), (bx, by) = gap.a, gap.b
    length = hypot(bx - ax, by - ay)
    mx, my = gap.middle
    nx, ny = -(by - ay) / length, (bx - ax) / length  # the way people walk through the gap
    reach = (2 * probe_m + detour_m) / 2 + 2.5
    rows, cols = grid.shape
    r0, r1 = max(floor((my - reach) / cell), 0), min(floor((my + reach) / cell) + 1, rows)
    c0, c1 = max(floor((mx - reach) / cell), 0), min(floor((mx + reach) / cell) + 1, cols)
    if r0 >= r1 or c0 >= c1:
        return False
    blocked = grid.blocked[r0:r1, c0:c1].copy()
    ox, oy = c0 * cell, r0 * cell  # local coordinates start at the window's corner
    local = Grid((blocked.shape[1] * cell, blocked.shape[0] * cell), cell, blocked)
    shut = blocked.copy()
    for other in narrow:
        (x0, y0), (x1, y1) = other.a, other.b
        _mark_capsule(shut, cell, (x0 - ox, y0 - oy), (x1 - ox, y1 - oy), 0.05)
    sealed = Grid(local.size_m, cell, shut)
    index = index or build_index(obstacles(ctx))
    middle = (mx - ox, my - oy)
    stands = []
    for side in (1, -1):
        way = (side * nx, side * ny)
        free = free_run(index, (mx, my), way, probe_m + 0.5)
        step = probe_m if free > probe_m else free / 2  # don't jump a narrow hall's far wall
        probe = (middle[0] + step * way[0], middle[1] + step * way[1])
        seen = _sight(index, narrow, (ox, oy))
        stand = _stand(sealed, probe, middle, way, seen)
        if stand is None:  # floor there only before the narrow gaps were shut: it is cut off
            return _stand(local, probe, middle, way, _sight(index, [], (ox, oy))) is not None
        stands.append(stand)
    probes = [sealed.centre_of(c) for c in stands]
    straight = hypot(probes[0][0] - probes[1][0], probes[0][1] - probes[1][1])
    field = distance_field(sealed, probes[0], limit_m=straight + detour_m + 1.0)
    walk = float(field[stands[1]])
    return not np.isfinite(walk) or walk - straight > detour_m


def _stand(grid: Grid, p: Point, middle: Point, way: Point, seen) -> tuple[int, int] | None:
    """The free cell nearest the probe (within 1.5 m) that it can see on its own side of the gap:
    a probe on a blocked cell moves to floor, but never across the gap, a wall or a shut gap."""
    reach = ceil(1.5 / grid.cell_m)
    row, col = grid.cell_of(p)
    r0, c0 = max(row - reach, 0), max(col - reach, 0)
    rr, cc = np.nonzero(~grid.blocked[r0 : row + reach + 1, c0 : col + reach + 1])
    centres = grid.centres[r0 + rr, c0 + cc]
    ahead = (centres[:, 0] - middle[0]) * way[0] + (centres[:, 1] - middle[1]) * way[1] > 0
    dist = np.where(ahead, np.hypot(centres[:, 0] - p[0], centres[:, 1] - p[1]), np.inf)
    for k in np.argsort(dist, kind="stable"):
        if dist[k] > 1.5:
            break
        if seen(p, (float(centres[k, 0]), float(centres[k, 1]))):
            return r0 + int(rr[k]), c0 + int(cc[k])
    return None


def _sight(index: Index, shut: list[Gap], offset: Point):
    """Can a probe at p (window coordinates) see q: no wall, cover or shut gap between?"""
    ox, oy = offset

    def seen(p: Point, q: Point) -> bool:
        a, b = (p[0] + ox, p[1] + oy), (q[0] + ox, q[1] + oy)
        if index.crosses(a, b):
            return False
        return not any(crossing((*a, *b), (*g.a, *g.b)) for g in shut if _near(g, a, b))

    return seen


def _near(gap: Gap, a: Point, b: Point) -> bool:
    lo = (min(a[0], b[0]), min(a[1], b[1]))
    hi = (max(a[0], b[0]), max(a[1], b[1]))
    return not (
        max(gap.a[0], gap.b[0]) < lo[0]
        or min(gap.a[0], gap.b[0]) > hi[0]
        or max(gap.a[1], gap.b[1]) < lo[1]
        or min(gap.a[1], gap.b[1]) > hi[1]
    )
