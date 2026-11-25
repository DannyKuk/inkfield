"""Rule 9: passages wide enough (a way you must pass through is wide enough or closed)."""

from dataclasses import dataclass
from math import floor, hypot

import numpy as np

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule, point_in_polygon
from app.rules.paths import distance_field

NAME = "Passages wide enough"
UNIT = "narrow gaps"
Point = tuple[float, float]
Edge = tuple[float, float, float, float]

PROBE_M = 1.5  # how far from the gap the walk test starts on each side
BUCKET_M = 4.0  # size of the lookup squares
TOUCH_M = 0.05  # float slack when asking "is this point on that obstacle"
SAME_PASSAGE_M = 12.0  # gaps further apart than this are not one corridor


@dataclass(frozen=True)
class Obstacle:
    """Edges of a wall's centre line or of a cover's outline, thickened by `radius`."""

    edges: list[Edge]
    radius: float
    polygon: list[Point] | None
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 of the edges


@dataclass(frozen=True)
class Gap:
    width: float
    a: Point  # on one obstacle's face
    b: Point  # on the other's

    @property
    def middle(self) -> Point:
        return (self.a[0] + self.b[0]) / 2, (self.a[1] + self.b[1]) / 2


@rule(9)
def passage_width(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    # Widths are rounded to 0.1 m first so the shown numbers always match the verdict.
    narrow = [g for g in find_gaps(ctx, min_m) if shut_m <= round(g.width, 1) < min_m]
    narrow = sorted(
        (g for g in narrow if is_way_through(ctx, g, narrow, cfg["detour_m"])),
        key=lambda g: g.width,
    )
    passages = _one_per_passage(narrow, build_index(obstacles(ctx)))
    where = [(round(g.middle[0], 1), round(g.middle[1], 1)) for g in passages]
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


# --- finding narrow places -------------------------------------------------------------------


def find_gaps(ctx: RuleContext, within_m: float) -> list[Gap]:
    """The narrowest open gap under `within_m` for every pair of obstacles that are close."""
    items = obstacles(ctx)
    index = build_index(items)
    gaps = []
    for i, first in enumerate(items):
        pad = within_m + first.radius
        box = (first.box[0] - pad, first.box[1] - pad, first.box[2] + pad, first.box[3] + pad)
        for j in sorted(index.near_box(box)):
            if j <= i:
                continue
            second = items[j]
            if _box_gap(first.box, second.box) >= within_m + first.radius + second.radius:
                continue
            gap = _narrowest_open(first, second, within_m, index, (i, j))
            if gap is not None:
                gaps.append(gap)
    return gaps


def obstacles(ctx: RuleContext) -> list[Obstacle]:
    items = []
    for wall in ctx.layout.walls:
        edges = [(*wall.a, *wall.b)]
        items.append(_obstacle(edges, WALL_THICKNESS_M / 2, None))
    for cover in ctx.layout.covers:
        pts = list(cover.points)
        edges = [(*pts[k - 1], *p) for k, p in enumerate(pts)]
        items.append(_obstacle(edges, 0.0, pts))
    return items


def _obstacle(edges: list[Edge], radius: float, polygon: list[Point] | None) -> Obstacle:
    xs = [e[k] for e in edges for k in (0, 2)]
    ys = [e[k] for e in edges for k in (1, 3)]
    return Obstacle(edges, radius, polygon, (min(xs), min(ys), max(xs), max(ys)))


class Index:
    """Obstacles filed in 4 m squares, so a lookup only sees what is nearby."""

    def __init__(self, items: list[Obstacle]):
        self.items = items
        self.squares: dict[tuple[int, int], list[int]] = {}
        for n, item in enumerate(items):
            x0, y0, x1, y1 = item.box
            pad = item.radius
            for key in self._keys(x0 - pad, y0 - pad, x1 + pad, y1 + pad):
                self.squares.setdefault(key, []).append(n)

    @staticmethod
    def _keys(x0: float, y0: float, x1: float, y1: float):
        for ix in range(floor(x0 / BUCKET_M), floor(x1 / BUCKET_M) + 1):
            for iy in range(floor(y0 / BUCKET_M), floor(y1 / BUCKET_M) + 1):
                yield ix, iy

    def near_box(self, box: tuple[float, float, float, float]) -> set[int]:
        found: set[int] = set()
        for key in self._keys(*box):
            found.update(self.squares.get(key, ()))
        return found

    def covers_point(self, point: Point, skip: tuple[int, ...] = ()) -> bool:
        """Is the point on (or within float slack of) an obstacle?"""
        x, y = point
        for n in self.near_box((x - TOUCH_M, y - TOUCH_M, x + TOUCH_M, y + TOUCH_M)):
            if n not in skip and _on_obstacle(self.items[n], x, y):
                return True
        return False


def build_index(items: list[Obstacle]) -> Index:
    return Index(items)


def _on_obstacle(item: Obstacle, x: float, y: float) -> bool:
    if item.polygon is not None and bool(
        point_in_polygon(np.float64(x), np.float64(y), item.polygon)
    ):
        return True
    return any(_to_edge(x, y, e)[0] <= item.radius + TOUCH_M for e in item.edges)


def _box_gap(a: tuple, b: tuple) -> float:
    return hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _narrowest_open(
    first: Obstacle, second: Obstacle, within_m: float, index: Index, ids: tuple[int, int]
) -> Gap | None:
    """The narrowest gap between two obstacles that is not plugged; None if they touch."""
    if _overlap(first, second):
        return None
    options = _endpoint_distances(first, second)
    reach = first.radius + second.radius
    if options[0][0] - reach <= 0:
        return None  # they touch: closed
    for dist, p, q in options:
        width = dist - reach
        if width >= within_m:
            return None
        unit = ((q[0] - p[0]) / dist, (q[1] - p[1]) / dist)
        a = (p[0] + unit[0] * first.radius, p[1] + unit[1] * first.radius)
        b = (q[0] - unit[0] * second.radius, q[1] - unit[1] * second.radius)
        gap = Gap(width, a, b)
        if not index.covers_point(gap.middle, skip=ids):  # plugged by a third wall or cover
            return gap
    return None


def _endpoint_distances(first: Obstacle, second: Obstacle) -> list[tuple[float, Point, Point]]:
    """Every (distance, point on first, point on second) from an edge end to the other's edges,
    narrowest first. The narrowest place between two straight pieces is always at an end."""
    found = []
    for one, other, flip in ((first, second, False), (second, first, True)):
        for e in one.edges:
            for x, y in ((e[0], e[1]), (e[2], e[3])):
                for edge in other.edges:
                    d, fx, fy = _to_edge(x, y, edge)
                    found.append((d, (fx, fy), (x, y)) if flip else (d, (x, y), (fx, fy)))
    return sorted(found, key=lambda item: item[0])


def _to_edge(px: float, py: float, e: Edge) -> tuple[float, float, float]:
    """Distance from a point to an edge and the nearest point on it."""
    dx, dy = e[2] - e[0], e[3] - e[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else min(max(((px - e[0]) * dx + (py - e[1]) * dy) / length2, 0.0), 1.0)
    fx, fy = e[0] + t * dx, e[1] + t * dy
    return hypot(px - fx, py - fy), fx, fy


def _overlap(first: Obstacle, second: Obstacle) -> bool:
    if any(_crossing(a, b) for a in first.edges for b in second.edges):
        return True
    for one, other in ((first, second), (second, first)):
        if other.polygon is not None:
            x, y = one.edges[0][:2]
            if bool(point_in_polygon(np.float64(x), np.float64(y), other.polygon)):
                return True
    return False


def _crossing(a: Edge, b: Edge) -> bool:
    def side(e: Edge, x: float, y: float) -> float:
        return (e[2] - e[0]) * (y - e[1]) - (e[3] - e[1]) * (x - e[0])

    return (
        side(b, a[0], a[1]) * side(b, a[2], a[3]) < 0
        and side(a, b[0], b[1]) * side(a, b[2], b[3]) < 0
    )


# --- is it a way you must go through ---------------------------------------------------------


def is_way_through(ctx: RuleContext, gap: Gap, narrow: list[Gap], detour_m: float) -> bool:
    """Would shutting every narrow gap cut ground off, or force a walk of more than `detour_m`
    extra around the gap? All are shut together so two narrow doors don't vouch for each other."""
    grid = ctx.map_grid
    cell = grid.cell_m
    (ax, ay), (bx, by) = gap.a, gap.b
    length = hypot(bx - ax, by - ay)
    mx, my = gap.middle
    nx, ny = -(by - ay) / length, (bx - ax) / length  # the way people walk through the gap
    reach = (2 * PROBE_M + detour_m) / 2 + 1.0
    rows, cols = grid.shape
    r0, r1 = max(floor((my - reach) / cell), 0), min(floor((my + reach) / cell) + 1, rows)
    c0, c1 = max(floor((mx - reach) / cell), 0), min(floor((mx + reach) / cell) + 1, cols)
    if r0 >= r1 or c0 >= c1:
        return False
    blocked = grid.blocked[r0:r1, c0:c1].copy()
    ox, oy = c0 * cell, r0 * cell  # local coordinates start at the window's corner
    probes = [(mx + s * PROBE_M * nx - ox, my + s * PROBE_M * ny - oy) for s in (1, -1)]
    local = Grid((blocked.shape[1] * cell, blocked.shape[0] * cell), cell, blocked)
    if any(blocked[local.cell_of(p)] or not _inside(p, blocked.shape, cell) for p in probes):
        return False  # a nook or a thick cover: nothing is passed through
    shut = blocked.copy()
    for other in narrow:
        (x0, y0), (x1, y1) = other.a, other.b
        _mark_capsule(shut, cell, (x0 - ox, y0 - oy), (x1 - ox, y1 - oy), 0.05)
    sealed = Grid(local.size_m, cell, shut)
    straight = 2 * PROBE_M
    field = distance_field(sealed, probes[0], limit_m=straight + detour_m + 1.0)
    walk = float(field[sealed.cell_of(probes[1])])
    return not np.isfinite(walk) or walk - straight > detour_m


def _inside(p: Point, shape: tuple[int, int], cell: float) -> bool:
    return 0 <= p[0] < shape[1] * cell and 0 <= p[1] < shape[0] * cell


def _one_per_passage(gaps: list[Gap], index: Index) -> list[Gap]:
    """Gaps along one open stretch (a door seen from both jambs, the two ends of a corridor) are
    one passage: keep the narrowest. Input is sorted narrowest first."""
    kept: list[Gap] = []
    for gap in gaps:
        if not any(_joined(gap, other, index) for other in kept):
            kept.append(gap)
    return kept


def _joined(a: Gap, b: Gap, index: Index) -> bool:
    """Is open ground all the way from one gap's middle to the other's?"""
    (x0, y0), (x1, y1) = a.middle, b.middle
    length = hypot(x1 - x0, y1 - y0)
    if length > SAME_PASSAGE_M:
        return False
    steps = max(1, int(length / 0.25))
    return not any(
        index.covers_point((x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps))
        for k in range(steps + 1)
    )
