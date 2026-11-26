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

BUCKET_M = 4.0  # size of the lookup squares
TOUCH_M = 0.05  # float slack when asking "is this point on that obstacle"
JOIN_M = 0.01  # wall ends this close are joined
MERGE_COS_SLACK = 4e-5  # pieces within about half a degree of one line are one wall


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
    index = build_index(obstacles(ctx))
    narrow = [g for g in find_gaps(ctx, min_m, index) if shut_m <= round(g.width, 1) < min_m]
    narrow = sorted(
        (g for g in narrow if is_way_through(ctx, g, narrow, cfg, index)),
        key=lambda g: g.width,
    )
    passages = _one_per_passage(narrow, index, min_m)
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


def find_gaps(ctx: RuleContext, within_m: float, index: Index | None = None) -> list[Gap]:
    """The narrowest open gap under `within_m` for every pair of obstacles that are close."""
    index = index or build_index(obstacles(ctx))
    items = index.items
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
    seen: set[frozenset] = set()
    unique = []
    for gap in gaps:  # one door measured from two pairs of walls gives the same gap twice
        key = frozenset((round(x, 2), round(y, 2)) for x, y in (gap.a, gap.b))
        if key not in seen:
            seen.add(key)
            unique.append(gap)
    return unique


def obstacles(ctx: RuleContext) -> list[Obstacle]:
    items = []
    for a, b in merged_walls([(w.a, w.b) for w in ctx.layout.walls]):
        items.append(_obstacle([(*a, *b)], WALL_THICKNESS_M / 2, None))
    for cover in ctx.layout.covers:
        pts = list(cover.points)
        edges = [(*pts[k - 1], *p) for k, p in enumerate(pts)]
        items.append(_obstacle(edges, 0.0, pts))
    return items


def merged_walls(walls: list[tuple[Point, Point]]) -> list[tuple[Point, Point]]:
    """Walls drawn in pieces along one line, end to end, become one wall: a join is not a gap."""
    ends: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for n, wall in enumerate(walls):
        for k, (x, y) in enumerate(wall):
            ends.setdefault((round(x / JOIN_M), round(y / JOIN_M)), []).append((n, k))
    parent = list(range(len(walls)))

    def root(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for (kx, ky), here in ends.items():
        near = [
            e for dx in (-1, 0, 1) for dy in (-1, 0, 1) for e in ends.get((kx + dx, ky + dy), ())
        ]
        for n, k in here:
            for m, j in near:
                if m > n and _continues(walls[n], k, walls[m], j):
                    parent[root(m)] = root(n)
    groups: dict[int, list[int]] = {}
    for n in range(len(walls)):
        groups.setdefault(root(n), []).append(n)
    out = []
    for members in groups.values():
        line = _one_line([walls[n] for n in members])
        out += [line] if line else [walls[n] for n in members]
    return out


def _continues(first: tuple[Point, Point], k: int, second: tuple[Point, Point], j: int) -> bool:
    """Does `second` carry on along `first`'s line from the end they share?"""
    p, q = first[k], second[j]
    if hypot(p[0] - q[0], p[1] - q[1]) > JOIN_M:
        return False
    u = (first[k][0] - first[1 - k][0], first[k][1] - first[1 - k][1])
    v = (second[1 - j][0] - second[j][0], second[1 - j][1] - second[j][1])
    lu, lv = hypot(*u), hypot(*v)
    if lu == 0 or lv == 0:
        return False
    return (u[0] * v[0] + u[1] * v[1]) / (lu * lv) > 1 - MERGE_COS_SLACK


def _one_line(walls: list[tuple[Point, Point]]) -> tuple[Point, Point] | None:
    """The single wall that covers these pieces, or None if they stray from one line."""
    if len(walls) == 1:
        return walls[0]
    (ax, ay), (bx, by) = max(walls, key=lambda w: hypot(w[1][0] - w[0][0], w[1][1] - w[0][1]))
    length = hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / length, (by - ay) / length
    along = []
    for p in (p for w in walls for p in w):
        if abs((p[0] - ax) * uy - (p[1] - ay) * ux) > JOIN_M:
            return None
        along.append((p[0] - ax) * ux + (p[1] - ay) * uy)
    lo, hi = min(along), max(along)
    return (ax + lo * ux, ay + lo * uy), (ax + hi * ux, ay + hi * uy)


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

    def within(self, point: Point, distance: float) -> bool:
        """Is some obstacle's face closer to the point than `distance`?"""
        x, y = point
        pad = distance + 0.4
        for n in self.near_box((x - pad, y - pad, x + pad, y + pad)):
            item = self.items[n]
            if any(_to_edge(x, y, e)[0] - item.radius < distance for e in item.edges):
                return True
        return False

    def covers_point(self, point: Point, skip: tuple[int, ...] = ()) -> bool:
        """Is the point on (or within float slack of) an obstacle?"""
        x, y = point
        for n in self.near_box((x - TOUCH_M, y - TOUCH_M, x + TOUCH_M, y + TOUCH_M)):
            if n not in skip and _on_obstacle(self.items[n], x, y):
                return True
        return False

    def crosses(self, a: Point, b: Point, skip: tuple[int, ...] = ()) -> bool:
        """Does the line a-b run through a third obstacle (not just touch one)?"""
        length = hypot(b[0] - a[0], b[1] - a[1])
        if length <= 2 * TOUCH_M:
            return False
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        p = (a[0] + ux * TOUCH_M, a[1] + uy * TOUCH_M)
        q = (b[0] - ux * TOUCH_M, b[1] - uy * TOUCH_M)
        box = (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
        for n in self.near_box(box):
            item = self.items[n]
            if n in skip or _box_gap(item.box, box) > item.radius:
                continue
            if item.polygon is None:
                if any(_segments_apart(p, q, e) < item.radius - TOUCH_M for e in item.edges):
                    return True
            elif any(_crossing((*p, *q), e) for e in item.edges) or any(
                bool(point_in_polygon(np.float64(x), np.float64(y), item.polygon))
                for x, y in (p, q)
            ):
                return True
        return False


def _segments_apart(p: Point, q: Point, e: Edge) -> float:
    """Shortest distance between segment p-q and edge e."""
    if _crossing((*p, *q), e):
        return 0.0
    return min(
        _to_edge(*p, e)[0],
        _to_edge(*q, e)[0],
        _to_edge(e[0], e[1], (*p, *q))[0],
        _to_edge(e[2], e[3], (*p, *q))[0],
    )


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
        if not index.covers_point(gap.middle, skip=ids) and not index.crosses(a, b, skip=ids):
            return gap  # not plugged or cut through by a third wall or cover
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
        free = _free_run(index, (mx, my), (side * nx, side * ny), probe_m + 0.5)
        step = probe_m if free > probe_m else free / 2  # don't jump a narrow hall's far wall
        p = (mx + side * step * nx - ox, my + side * step * ny - oy)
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
    walk = float(field[sealed.cell_of(probes[1])])
    return not np.isfinite(walk) or walk - straight > detour_m


def _free_run(index: Index, start: Point, way: Point, limit: float) -> float:
    """How far from `start` along the unit vector `way` until a wall or cover face (or `limit`)."""
    x, y = start
    end = (x + way[0] * limit, y + way[1] * limit)
    pad = 0.4
    box = (min(x, end[0]) - pad, min(y, end[1]) - pad, max(x, end[0]) + pad, max(y, end[1]) + pad)
    best = limit
    for n in index.near_box(box):
        item = index.items[n]
        for e in item.edges:
            best = min(best, _ray_to_capsule(start, way, e, item.radius, best))
    return best


def _ray_to_capsule(o: Point, d: Point, e: Edge, r: float, limit: float) -> float:
    """Distance along the ray o + t*d to the edge thickened by r (limit if it misses)."""
    best = limit
    ex, ey = e[2] - e[0], e[3] - e[1]
    length = hypot(ex, ey)
    for cx, cy in ((e[0], e[1]), (e[2], e[3])):  # the round ends
        fx, fy = o[0] - cx, o[1] - cy
        b = fx * d[0] + fy * d[1]
        c = fx * fx + fy * fy - r * r
        disc = b * b - c
        if disc >= 0:
            t = -b - disc**0.5
            if 0 <= t < best:
                best = t
    if length > 0:
        nx, ny = -ey / length, ex / length
        for side in (r, -r) if r > 0 else (0.0,):  # the two long faces
            ax, ay = e[0] + nx * side, e[1] + ny * side
            den = d[0] * ey - d[1] * ex
            if abs(den) < 1e-12:
                continue
            t = ((ax - o[0]) * ey - (ay - o[1]) * ex) / den
            u = ((ax - o[0]) * d[1] - (ay - o[1]) * d[0]) / den
            if 0 <= t < best and 0 <= u <= 1:
                best = t
    return best


def _inside(p: Point, shape: tuple[int, int], cell: float) -> bool:
    return 0 <= p[0] < shape[1] * cell and 0 <= p[1] < shape[0] * cell


def _one_per_passage(gaps: list[Gap], index: Index, min_m: float) -> list[Gap]:
    """The two ends of one corridor, or one door seen from both jambs, are one passage: keep the
    narrowest. Input is sorted narrowest first."""
    kept: list[Gap] = []
    for gap in gaps:
        if not any(_one_corridor(gap, other, index, min_m) for other in kept):
            kept.append(gap)
    return kept


def _one_corridor(a: Gap, b: Gap, index: Index, min_m: float) -> bool:
    """Is a narrow strip of floor, narrower than the minimum, all the way from one gap's middle to
    the other's? Two doors across a room or a hallway are joined by wide floor, so they are not."""
    (x0, y0), (x1, y1) = a.middle, b.middle
    steps = max(1, int(hypot(x1 - x0, y1 - y0) / 0.25))
    for k in range(steps + 1):
        point = (x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps)
        if index.covers_point(point) or not index.within(point, min_m / 2):
            return False
    return True
