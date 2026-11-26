"""Rule 9: passages wide enough (a way you must pass through is wide enough or closed)."""

from math import floor, hypot

import numpy as np

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.gaps import Gap, Index, Point, build_index, find_gaps, free_run, obstacles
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
    probes = []
    index = index or build_index(obstacles(ctx))
    for side in (1, -1):
        free = free_run(index, (mx, my), (side * nx, side * ny), probe_m + 0.5)
        p = _probe(local, (mx - ox, my - oy), (side * nx, side * ny), probe_m, free)
        stand = local.standing_point(p) if _inside(p, blocked.shape, cell) else None
        if stand is None:
            return False  # nowhere to stand on that side: nothing is passed through
        probes.append(stand)  # a probe inside a crate or wall moves to the nearest floor
    shut = blocked.copy()
    for other in narrow:
        (x0, y0), (x1, y1) = other.a, other.b
        _mark_capsule(shut, cell, (x0 - ox, y0 - oy), (x1 - ox, y1 - oy), 0.05)
    sealed = Grid(local.size_m, cell, shut)
    straight = hypot(probes[0][0] - probes[1][0], probes[0][1] - probes[1][1])
    field = distance_field(sealed, probes[0], limit_m=straight + detour_m + 1.0)
    end = sealed.nearest_walkable(probes[1])  # placed like the start, so the test is symmetric
    walk = np.inf if end is None else float(field[end])
    return not np.isfinite(walk) or walk - straight > detour_m


def _probe(local: Grid, middle: Point, way: Point, probe_m: float, free: float) -> Point:
    """Where to stand past the gap: `probe_m` along the way, or before a nearer wall or cover face
    (not past a narrow hall's far wall) if the grid has floor there, on the cell nearest halfway."""
    at = lambda t: (middle[0] + way[0] * t, middle[1] + way[1] * t)  # noqa: E731
    if free <= probe_m:
        tries = sorted(
            (k / 10 for k in range(1, round(free * 10))), key=lambda t: abs(t - free / 2)
        )
        for t in tries:
            p = at(t)
            if _inside(p, local.shape, local.cell_m) and not local.blocked[local.cell_of(p)]:
                return p
    return at(probe_m)


def _inside(p: Point, shape: tuple[int, int], cell: float) -> bool:
    return 0 <= p[0] < shape[1] * cell and 0 <= p[1] < shape[0] * cell
