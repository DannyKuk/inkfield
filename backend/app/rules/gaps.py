"""Narrow gaps between walls and covers, for rule 9."""

from dataclasses import dataclass
from itertools import combinations
from math import cos, floor, hypot, radians

import numpy as np

from app.layout import Layout
from app.rules.base import RuleContext
from app.rules.grid import EDGE_TOLERANCE_M, WALL_THICKNESS_M, point_in_polygon
from app.rules.merged import merge

Point = tuple[float, float]
Edge = tuple[float, float, float, float]

BUCKET_M = 4.0  # size of the lookup squares
TOUCH_M = 0.05  # float slack when asking "is this point on that obstacle"
INSIDE_M = 0.005  # a gap end this far inside its own obstacle's other parts is no gap end
JOIN_M = 0.01  # wall ends this close are joined
STRAIGHT_M = 0.08  # joins this close to one line are one wall drawn a little crooked
TURN_COS = cos(radians(45))  # pieces that turn more than this at a join are two walls


@dataclass(frozen=True)
class Obstacle:
    """Edges of a wall's centre line or of a cover's outline, thickened by `radius`."""

    edges: list[Edge]
    radius: float
    polygon: list[Point] | None
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 of the edges
    bends: tuple[Point, ...] = ()  # a wall's ends where it runs on into the next piece
    inner: tuple[Point, ...] = ()  # ends of its centre lines that lie inside it: no corner


@dataclass(frozen=True)
class Gap:
    width: float
    a: Point  # on one obstacle's face
    b: Point  # on the other's

    @property
    def middle(self) -> Point:
        return (self.a[0] + self.b[0]) / 2, (self.a[1] + self.b[1]) / 2


def find_gaps(ctx: RuleContext, within_m: float, index: Index | None = None) -> list[Gap]:
    """The narrowest open gap under `within_m` for every pair of obstacles that are close."""
    index = index or build_index(obstacles(ctx.layout))
    items = index.items
    gaps = []
    for i, first in enumerate(items):
        pad = within_m + first.radius
        box = (first.box[0] - pad, first.box[1] - pad, first.box[2] + pad, first.box[3] + pad)
        for j in sorted(index.near_box(box)):
            if j <= i:
                continue
            second = items[j]
            if box_gap(first.box, second.box) >= within_m + first.radius + second.radius:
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


def obstacles(layout: Layout) -> list[Obstacle]:
    """One per straight run of wall, with the approved fences along it (runs one fence lies beside
    are one), then one per cover."""
    items = []
    pieces = [(w.a, w.b) for w in layout.walls]
    walls, bends = merged_walls(pieces)
    fences = [c for c in layout.covers if c.fence]
    along, left, group = merge(pieces, walls, bends, [list(c.points) for c in fences])
    members: dict[int, list[int]] = {}
    for k, top in enumerate(group):
        members.setdefault(top, []).append(k)
    for ks in sorted(members.values()):
        runs = [(*walls[k][0], *walls[k][1]) for k in ks]
        here = tuple(p for k in ks for p in walls[k] if p in bends)
        extra = [along[k] for k in ks if k in along]
        if not extra and len(ks) == 1:
            items.append(_obstacle(runs, WALL_THICKNESS_M / 2, None, here))
        else:
            edges = [*runs, *(e for m in extra for e in m.edges)]
            turns = (*here, *(p for m in extra for p in m.bends))
            inner = tuple(p for m in extra for p in m.inner)
            items.append(_obstacle(edges, WALL_THICKNESS_M / 2, None, turns, inner))
    kept = {id(fences[f]) for f in left}
    for cover in layout.covers:
        if cover.fence and id(cover) not in kept:
            continue  # read with the wall it lies along
        pts = list(cover.points)
        edges = [(*pts[k - 1], *p) for k, p in enumerate(pts)]
        items.append(_obstacle(edges, 0.0, pts))
    return items


def merged_walls(walls: list[tuple[Point, Point]]) -> tuple[list[tuple[Point, Point]], set[Point]]:
    """Walls drawn in pieces end to end, straight or a little crooked by hand (every join within
    STRAIGHT_M of one line), become one wall: a join is not a gap. Also the joins left as drawn
    where two pieces run on within 45 degrees: shallow bends."""
    node: dict[tuple[int, int], int] = {}  # piece end -> its join
    keys: dict[tuple[int, int], int] = {}
    for n, wall in enumerate(walls):
        for k, (x, y) in enumerate(wall):
            kx, ky = round(x / JOIN_M), round(y / JOIN_M)
            near = [
                keys[q]
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                if (q := (kx + dx, ky + dy)) in keys
            ]
            node[(n, k)] = keys.setdefault((kx, ky), near[0] if near else len(keys))
    at: dict[int, list[tuple[int, int]]] = {}
    for end, j in node.items():
        at.setdefault(j, []).append(end)
    link: dict[tuple[int, int], tuple[int, int]] = {}
    turns: dict[int, float] = {}
    for j, here in at.items():  # at each join the two pieces that run on straightest are one wall
        pairs = []
        for e, f in combinations(here, 2):
            c = _carry_on(walls, e, f)
            if e[0] != f[0] and c >= TURN_COS:
                pairs.append(
                    (-round(c, 9), sorted((walls[e[0]][1 - e[1]], walls[f[0]][1 - f[1]])), e, f)
                )
        for c, _, e, f in sorted(pairs):
            if e not in link and f not in link:
                link[e], link[f] = f, e
                turns[j] = min(turns.get(j, 1.0), -c)
    out, done, bends = [], set(), set()
    starts = sorted(
        ((walls[n][k], n, k) for n in range(len(walls)) for k in (0, 1) if (n, k) not in link),
        key=lambda s: (s[0], walls[s[1]][1 - s[2]]),
    )
    loops = sorted(  # a closed ring starts at its sharpest turn
        ((turns.get(node[e], 1.0), walls[e[0]][e[1]], walls[e[0]][1 - e[1]], *e) for e in link),
    )
    for start in [(n, k) for _, n, k in starts] + [(n, k) for *_, n, k in loops]:
        if start[0] in done:
            continue
        points, end, joins = [walls[start[0]][start[1]]], start, []
        while end[0] not in done:
            done.add(end[0])
            far = (end[0], 1 - end[1])
            points.append(walls[far[0]][far[1]])
            if far not in link:
                break
            joins.append(node[far])
            end = link[far]
        runs = _straight_runs(points)
        if len(runs) > 1:  # every piece end at a kept join, a third wall's too
            bends.update(walls[n][k] for j in joins for n, k in at[j])
        out += runs
    return out, bends


def _carry_on(walls: list[tuple[Point, Point]], e: tuple[int, int], f: tuple[int, int]) -> float:
    """How straight piece f carries on from piece e at their shared end (1 = straight on)."""
    (n, k), (m, j) = e, f
    u = (walls[n][k][0] - walls[n][1 - k][0], walls[n][k][1] - walls[n][1 - k][1])
    v = (walls[m][1 - j][0] - walls[m][j][0], walls[m][1 - j][1] - walls[m][j][1])
    lu, lv = hypot(*u), hypot(*v)
    return -1.0 if lu == 0 or lv == 0 else (u[0] * v[0] + u[1] * v[1]) / (lu * lv)


def _straight_runs(points: list[Point]) -> list[tuple[Point, Point]]:
    """A chain of joins as one wall when every join lies within STRAIGHT_M of the line from its
    first end to its last; else the pieces as drawn."""
    (ax, ay), (bx, by) = points[0], points[-1]
    length = hypot(bx - ax, by - ay)
    if length > 0 and all(
        abs((x - ax) * (by - ay) - (y - ay) * (bx - ax)) <= STRAIGHT_M * length for x, y in points
    ):
        return [(points[0], points[-1])]
    return list(zip(points, points[1:], strict=False))


def _obstacle(
    edges: list[Edge],
    radius: float,
    polygon: list[Point] | None,
    bends: tuple[Point, ...] = (),
    inner: tuple[Point, ...] = (),
) -> Obstacle:
    xs = [e[k] for e in edges for k in (0, 2)]
    ys = [e[k] for e in edges for k in (1, 3)]
    return Obstacle(edges, radius, polygon, (min(xs), min(ys), max(xs), max(ys)), bends, inner)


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
            if any(to_edge(x, y, e)[0] - item.radius < distance for e in item.edges):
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
            if n in skip or box_gap(item.box, box) > item.radius:
                continue
            if item.polygon is None:
                if any(_segments_apart(p, q, e) < item.radius - TOUCH_M for e in item.edges):
                    return True
            elif any(crossing((*p, *q), e) for e in item.edges) or any(
                bool(point_in_polygon(np.float64(x), np.float64(y), item.polygon))
                for x, y in (p, q)
            ):
                return True
        return False


def _segments_apart(p: Point, q: Point, e: Edge) -> float:
    """Shortest distance between segment p-q and edge e."""
    if crossing((*p, *q), e):
        return 0.0
    return min(
        to_edge(*p, e)[0],
        to_edge(*q, e)[0],
        to_edge(e[0], e[1], (*p, *q))[0],
        to_edge(e[2], e[3], (*p, *q))[0],
    )


def build_index(items: list[Obstacle]) -> Index:
    return Index(items)


def _on_obstacle(item: Obstacle, x: float, y: float) -> bool:
    if item.polygon is not None and bool(
        point_in_polygon(np.float64(x), np.float64(y), item.polygon)
    ):
        return True
    return any(to_edge(x, y, e)[0] <= item.radius + TOUCH_M for e in item.edges)


def box_gap(a: tuple, b: tuple) -> float:
    return hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _narrowest_open(
    first: Obstacle, second: Obstacle, within_m: float, index: Index, ids: tuple[int, int]
) -> Gap | None:
    """The narrowest gap between two obstacles that is not plugged; None if they touch."""
    if _overlap(first, second):
        return None
    options = _endpoint_distances(first, second)
    reach = first.radius + second.radius
    # the true nearest, not the first sorted (ties go leftmost); a touch within float noise too
    if min(d for d, _, _ in options) - reach <= EDGE_TOLERANCE_M:
        return None  # they touch: closed
    for dist, p, q in options:
        width = dist - reach
        if width >= within_m:
            return None
        unit = ((q[0] - p[0]) / dist, (q[1] - p[1]) / dist)
        a = (p[0] + unit[0] * first.radius, p[1] + unit[1] * first.radius)
        b = (q[0] - unit[0] * second.radius, q[1] - unit[1] * second.radius)
        gap = Gap(width, a, b)
        if (
            not index.covers_point(gap.middle, skip=ids)
            and not index.crosses(a, b, skip=ids)
            and not _hidden(first, a, b)
            and not _hidden(second, b, a)
        ):
            return gap  # not plugged or cut through by a third wall or cover
    return None


def _hidden(item: Obstacle, end: Point, other: Point) -> bool:
    """Does a gap from one centre line's face start inside another of the same wall (a wall with
    a fence along it), or run through one: that face is hidden behind the fence's."""
    if item.polygon is not None or len(item.edges) == 1:
        return False
    length = hypot(other[0] - end[0], other[1] - end[1])
    step = ((other[0] - end[0]) / length, (other[1] - end[1]) / length) if length else (0.0, 0.0)
    start = (end[0] + step[0] * TOUCH_M, end[1] + step[1] * TOUCH_M)
    return any(
        to_edge(*end, e)[0] < item.radius - INSIDE_M
        or _segments_apart(start, other, e) < item.radius - TOUCH_M
        for e in item.edges
    )


def apart(first: Obstacle, second: Obstacle) -> float:
    """The clear distance between two obstacles (0 when they touch or overlap)."""
    if _overlap(first, second):
        return 0.0
    return max(_endpoint_distances(first, second)[0][0] - first.radius - second.radius, 0.0)


def _endpoint_distances(first: Obstacle, second: Obstacle) -> list[tuple[float, Point, Point]]:
    """Every (distance, point on first, point on second) from an edge end to the other's edges,
    narrowest first. The narrowest place between two straight pieces is always at an end."""
    found = []
    for one, other, flip in ((first, second, False), (second, first, True)):
        for e in one.edges:
            for x, y in ((e[0], e[1]), (e[2], e[3])):
                for edge in other.edges:
                    d, fx, fy = to_edge(x, y, edge)
                    found.append((d, (fx, fy), (x, y)) if flip else (d, (x, y), (fx, fy)))
    # ties (parallel faces) go to the leftmost, then topmost place, whatever the drawing order
    return sorted(found, key=lambda f: (round(f[0], 6), f[1][0] + f[2][0], f[1][1] + f[2][1]))


def to_edge(px: float, py: float, e: Edge) -> tuple[float, float, float]:
    """Distance from a point to an edge and the nearest point on it."""
    dx, dy = e[2] - e[0], e[3] - e[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else min(max(((px - e[0]) * dx + (py - e[1]) * dy) / length2, 0.0), 1.0)
    fx, fy = e[0] + t * dx, e[1] + t * dy
    return hypot(px - fx, py - fy), fx, fy


def _overlap(first: Obstacle, second: Obstacle) -> bool:
    if any(crossing(a, b) for a in first.edges for b in second.edges):
        return True
    for one, other in ((first, second), (second, first)):
        if other.polygon is not None:
            x, y = one.edges[0][:2]
            if bool(point_in_polygon(np.float64(x), np.float64(y), other.polygon)):
                return True
    return False


def crossing(a: Edge, b: Edge) -> bool:
    def side(e: Edge, x: float, y: float) -> float:
        return (e[2] - e[0]) * (y - e[1]) - (e[3] - e[1]) * (x - e[0])

    return (
        side(b, a[0], a[1]) * side(b, a[2], a[3]) < 0
        and side(a, b[0], b[1]) * side(a, b[2], b[3]) < 0
    )


def free_run(index: Index, start: Point, way: Point, limit: float) -> float:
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
