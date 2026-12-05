"""Narrow gaps between walls and covers, for rule 9."""

from dataclasses import dataclass, replace
from functools import cached_property
from itertools import combinations
from math import ceil, cos, floor, hypot, radians, sin

import numpy as np

from app.layout import Layout
from app.rules.base import RuleContext
from app.rules.grid import EDGE_TOLERANCE_M, WALL_THICKNESS_M, point_in_polygon
from app.rules.merged import merge

Point = tuple[float, float]
Edge = tuple[float, float, float, float]

BUCKET_M = 4.0  # size of the lookup squares
TOUCH_M = 0.05  # float slack when asking "is this point on that obstacle"
JOIN_M = 0.01  # wall ends this close are joined
STRAIGHT_M = 0.08  # joins this close to one line are one wall drawn a little crooked
TURN_COS = cos(radians(45))  # pieces that turn more than this at a join are two walls
NOISE_M = 1e-9  # measured at once, a face this close to the limit is measured again one by one
MANY_SQUARES = 64  # a lookup over more squares than this scans the items' spans instead
SQUARE_SIN = sin(radians(15))  # a slit's faces within 15 degrees of square to it
SAME_FLOOR_M = 0.05  # slits with floor no wider than this past them between are one opening


@dataclass(frozen=True)
class Obstacle:
    """Edges of a wall's centre line or of a cover's outline, thickened by `radius`."""

    edges: list[Edge]
    radius: float
    polygon: list[Point] | None
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 of the edges
    bends: tuple[Point, ...] = ()  # a wall's ends where it runs on into the next piece
    inner: tuple[Point, ...] = ()  # ends of its centre lines that lie inside it: no corner
    # a wall with fences: each run's edges, and each fence's with its own outline
    parts: tuple[tuple[tuple[int, ...], tuple[Point, ...] | None], ...] = ()
    shapes: tuple[tuple[Point, ...], ...] = ()  # each fence with the closed gap behind it


@dataclass(frozen=True)
class Gap:
    width: float
    a: Point  # on one obstacle's face
    b: Point  # on the other's

    @property
    def middle(self) -> Point:
        return (self.a[0] + self.b[0]) / 2, (self.a[1] + self.b[1]) / 2


def rounded(value: float, digits: int = 1) -> float:
    """Rounded half up, a value within float noise of halfway counting as halfway."""
    return round(value + EDGE_TOLERANCE_M, digits)


def find_gaps(ctx: RuleContext, within_m: float, index: Index | None = None) -> list[Gap]:
    """The narrowest open gap under `within_m` for every pair of obstacles that are close, then
    every other open place between two of them under the closed width, shut like a seam."""
    index = index or build_index(obstacles(ctx.layout))
    shut_m = ctx.section("passage_width")["closed_below_m"]
    items = index.items
    gaps, shut = [], []
    for i, first in enumerate(items):
        pad = within_m + first.radius
        box = (first.box[0] - pad, first.box[1] - pad, first.box[2] + pad, first.box[3] + pad)
        for j in sorted(index.near_box(box)):
            if j <= i:
                continue
            second = items[j]
            if box_gap(first.box, second.box) >= within_m + first.radius + second.radius:
                continue
            found, closed = _pair_gaps(first, second, within_m, shut_m, index, (i, j))
            gaps += found
            shut += closed
    for n, item in enumerate(items):  # a notch between a wall's run and its fence: a seam too
        found, closed = _fence_seams(item, n, shut_m, index)
        gaps += found
        shut += closed
    seen: set[frozenset] = set()
    unique = []
    for gap in gaps + shut:  # one door measured from two pairs of walls gives the same gap twice
        key = frozenset((rounded(x, 2), rounded(y, 2)) for x, y in (gap.a, gap.b))
        if key not in seen:
            seen.add(key)
            unique.append(gap)
    return unique


def _pair_gaps(
    first: Obstacle,
    second: Obstacle,
    within_m: float,
    shut_m: float,
    index: Index,
    ids: tuple[int, int],
) -> tuple[list[Gap], list[Gap]]:
    """The open gaps between two obstacles, and every other place between them to shut; for a
    wall with fences, those of each part (its runs, each fence), so a fence closes only what its
    own face closes."""
    near = box_gap(first.box, second.box) < shut_m + first.radius + second.radius
    whole = (first, second)
    if not first.parts and not second.parts:
        options = _endpoint_distances(first, second)
        found = _open_gaps(first, second, within_m, shut_m, index, ids, options=options)
        closed = _closed(first, second, options, shut_m, index, ids, whole) if near else []
        return found, closed
    found, closed = [], []
    for one, mine in _parts(first):
        for two, theirs in _parts(second):
            options = _endpoint_distances(one, two)
            own = (mine, theirs)
            found += _open_gaps(one, two, within_m, shut_m, index, ids, whole, own, options)
            if near:
                closed += _closed(one, two, options, shut_m, index, ids, whole, own)
    return found, closed


def _fence_seams(
    item: Obstacle, n: int, shut_m: float, index: Index
) -> tuple[list[Gap], list[Gap]]:
    """The seam between each two parts of a wall with fences (its run, each fence): under
    `shut_m`, not touching; and every other place between them to shut."""
    if not item.parts:
        return [], []
    found, closed = [], []
    for (one, mine), (two, theirs) in combinations(_parts(item), 2):
        options = _endpoint_distances(one, two)
        closed += _closed(one, two, options, shut_m, index, (n, n), (item, item), (mine, theirs))
        if _overlap(one, two):
            continue
        dist, p, q = options[0]
        if (
            EDGE_TOLERANCE_M < dist - one.radius - two.radius
            and rounded(dist - one.radius - two.radius) < shut_m
        ):
            found.append(_gap(one, two, dist, p, q))
    return found, closed


def _closed(
    first: Obstacle,
    second: Obstacle,
    options: list[tuple[float, Point, Point]],
    shut_m: float,
    index: Index,
    ids: tuple[int, int],
    outer: tuple[Obstacle, Obstacle],
    own: tuple[tuple[int, ...], tuple[int, ...]] = ((), ()),
) -> list[Gap]:
    """Every place between two obstacles narrower than `shut_m`, not only the narrowest: open as a
    gap is and not along either one. Nobody fits through, so each is shut on the walk grid."""
    reach = first.radius + second.radius
    found = []
    for dist, p, q in options:
        width = dist - reach
        if rounded(width) >= shut_m:
            break
        if width <= EDGE_TOLERANCE_M:
            continue  # they touch there: shut already
        gap = _gap(first, second, dist, p, q)
        # the open check first: it turns most of them down more cheaply
        if _is_open(gap, first, second, index, ids, outer, own) and not _through_either(
            gap, first, second
        ):
            found.append(gap)
    return found


def _parts(item: Obstacle) -> list[tuple[Obstacle, tuple[int, ...]]]:
    """Each part with the edges of the whole it stands for; a fence by its own outline, so its
    corners are square as drawn."""
    if not item.parts:
        return [(item, tuple(range(len(item.edges))))]
    out = []
    for ks, outline in item.parts:
        if outline is None:
            out.append((replace(item, edges=[item.edges[k] for k in ks]), ks))
        else:
            pts = list(outline)
            out.append((_obstacle([(*pts[k - 1], *p) for k, p in enumerate(pts)], 0.0, pts), ks))
    return out


def obstacles(layout: Layout) -> list[Obstacle]:
    """One per straight run of wall, with the approved fences along it, then one per cover."""
    items = []
    pieces = [(w.a, w.b) for w in layout.walls]
    walls, bends = merged_walls(pieces)
    fences = [c for c in layout.covers if c.fence]
    along, left = merge(pieces, walls, bends, [list(c.points) for c in fences])
    for k, wall in enumerate(walls):
        runs = [(*wall[0], *wall[1])]
        here = tuple(p for p in wall if p in bends)
        extra = [along[k]] if k in along else []
        if not extra:
            items.append(_obstacle(runs, WALL_THICKNESS_M / 2, None, here))
        else:
            edges = [*runs, *(e for m in extra for e in m.edges)]
            turns = (*here, *(p for m in extra for p in m.bends))
            # a fence's corners at a shallow bend it follows are that bend's
            near = WALL_THICKNESS_M / 2 + JOIN_M
            turns += tuple(
                c
                for m in extra
                for outline in m.fences
                for c in outline
                if any(hypot(c[0] - b[0], c[1] - b[1]) <= near for b in m.bends)
            )
            inner = tuple(p for m in extra for p in m.inner)
            parts, at = [((k,), None) for k in range(len(runs))], len(runs)
            for m in extra:
                for size, outline in zip(m.sizes, m.fences, strict=True):
                    parts.append((tuple(range(at, at + size)), tuple(outline)))
                    at += size
            shapes = tuple(tuple(x) for m in extra for x in m.shapes)
            item = _obstacle(edges, WALL_THICKNESS_M / 2, None, turns, inner, tuple(parts))
            items.append(replace(item, shapes=shapes))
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
    parts: tuple[tuple[int, ...], ...] = (),
) -> Obstacle:
    xs = [e[k] for e in edges for k in (0, 2)]
    ys = [e[k] for e in edges for k in (1, 3)]
    box = (min(xs), min(ys), max(xs), max(ys))
    return Obstacle(edges, radius, polygon, box, bends, inner, parts)


class Index:
    """Obstacles filed in 4 m squares, so a lookup only sees what is nearby."""

    def __init__(self, items: list[Obstacle]):
        self.items = items
        self.solids = [solids(item) for item in items]
        # each face as drawn: a wall's runs, and each fence along it by its own outline
        self.faces = [[part for part, _ in _parts(item)] for item in items]
        self._face = {
            (n, e): part for n, parts in enumerate(self.faces) for part in parts for e in part.edges
        }
        self.squares: dict[tuple[int, int], list[int]] = {}
        spans = []
        for n, item in enumerate(items):
            x0, y0, x1, y1 = item.box
            pad = item.radius
            spans.append(self._span(x0 - pad, y0 - pad, x1 + pad, y1 + pad))
            for key in self._keys(x0 - pad, y0 - pad, x1 + pad, y1 + pad):
                self.squares.setdefault(key, []).append(n)
        self.spans = np.array(spans, dtype=np.int64).reshape(-1, 4)  # squares each one is filed in
        self._squares: dict = {}

    @staticmethod
    def _keys(x0: float, y0: float, x1: float, y1: float):
        for ix in range(floor(x0 / BUCKET_M), floor(x1 / BUCKET_M) + 1):
            for iy in range(floor(y0 / BUCKET_M), floor(y1 / BUCKET_M) + 1):
                yield ix, iy

    def face(self, n: int, edge: Edge) -> Obstacle:
        """The part of obstacle n that the edge belongs to."""
        return self._face.get((n, edge), self.items[n])

    @staticmethod
    def _span(x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
        return (
            floor(x0 / BUCKET_M),
            floor(y0 / BUCKET_M),
            floor(x1 / BUCKET_M),
            floor(y1 / BUCKET_M),
        )

    def near(self, box: tuple[float, float, float, float]) -> np.ndarray:
        """`near_box` as a mask over the obstacles."""
        kx0, ky0, kx1, ky1 = self._span(*box)
        s = self.spans
        hit = (s[:, 0] <= kx1) & (s[:, 2] >= kx0) & (s[:, 1] <= ky1) & (s[:, 3] >= ky0)
        return hit & (kx0 <= kx1 and ky0 <= ky1)

    @cached_property
    def edge_table(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Every obstacle's edges with its owner and radius, as arrays."""
        own = [n for n, item in enumerate(self.items) for _ in item.edges]
        edges = [e for item in self.items for e in item.edges]
        radii = [item.radius for item in self.items for _ in item.edges]
        return np.array(own, dtype=np.int64), np.array(edges, float).reshape(-1, 4), np.array(radii)

    @cached_property
    def solid_table(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """`edge_table` of what stands: each fence by its own outline, nothing past its ends."""
        rows = [
            (n, e, part.radius)
            for n, parts in enumerate(self.solids)
            for part in parts
            for e in part.edges
        ]
        own = np.array([n for n, _, _ in rows], dtype=np.int64)
        return (
            own,
            np.array([e for _, e, _ in rows], float).reshape(-1, 4),
            np.array([r for *_, r in rows]),
        )

    def near_box(self, box: tuple[float, float, float, float]) -> set[int]:
        kx0, ky0, kx1, ky1 = self._span(*box)
        if (kx1 - kx0 + 1) * (ky1 - ky0 + 1) <= MANY_SQUARES:
            found: set[int] = set()
            for key in self._keys(*box):
                found.update(self.squares.get(key, ()))
            return found
        # a box over many squares: the items filed in any of them, added in the order the squares
        # would add them (the first square each shares with the box), so the set iterates alike
        ns = np.flatnonzero(self.near(box))
        first_x, first_y = np.maximum(self.spans[ns, 0], kx0), np.maximum(self.spans[ns, 1], ky0)
        return set(ns[np.lexsort((ns, first_y, first_x))].tolist())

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
        """Is the point on (or within float slack of) an obstacle? Asked for every gap candidate,
        so a square's faces and polygons are measured at once; a face within `NOISE_M` of the
        limit is measured again one by one, as `_on_obstacle` does."""
        x, y = point
        for key in self._keys(x - TOUCH_M, y - TOUCH_M, x + TOUCH_M, y + TOUCH_M):
            sq = self._square(key)
            if sq is None:
                continue
            own, ax, ay, dx, dy, inv, lo2, hi2, edges, radii, poly = sq
            px, py = x - ax, y - ay
            t = np.clip((px * dx + py * dy) * inv, 0.0, 1.0)
            qx, qy = px - t * dx, py - t * dy
            d2 = qx * qx + qy * qy
            if any(n not in skip for n in own[d2 < lo2].tolist()):
                return True
            for k in np.flatnonzero((d2 >= lo2) & (d2 <= hi2)).tolist():
                limit = radii[k] + TOUCH_M + EDGE_TOLERANCE_M
                if own[k] not in skip and to_edge(x, y, edges[k])[0] <= limit:
                    return True
            if poly is not None:  # the even-odd test of `point_in_polygon`, every polygon at once
                which, xi, yi, xj, yj, count = poly
                yy = np.float64(y)
                crosses = (yi > yy) != (yj > yy)
                crosses &= np.float64(x) < (xj - xi) * (yy - yi) / (yj - yi) + xi
                inside = np.bincount(which[crosses], minlength=len(count)) % 2 == 1
                if any(n not in skip for n in count[inside].tolist()):
                    return True
        return False

    def _square(self, key: tuple[int, int]):
        """A square's faces (owner, start, run, 1 / length squared, the limit squared just under
        and over) and polygon edges, for `covers_point`."""
        if key not in self._squares:
            own, edges, radii, polys = [], [], [], []
            for n in self.squares.get(key, ()):
                for part in self.solids[n]:
                    own += [n] * len(part.edges)
                    edges += part.edges
                    radii += [part.radius] * len(part.edges)
                    if part.polygon is not None:
                        polys.append((n, part.polygon))
            if not edges:
                self._squares[key] = None
                return None
            e = np.array(edges, float)
            dx, dy = e[:, 2] - e[:, 0], e[:, 3] - e[:, 1]
            length2 = dx * dx + dy * dy
            inv = np.divide(1.0, length2, out=np.zeros_like(length2), where=length2 > 0)
            limit = np.array(radii) + (TOUCH_M + EDGE_TOLERANCE_M)  # as `_on_obstacle`
            lo2 = np.maximum(limit - NOISE_M, 0.0) ** 2
            poly = None
            if polys:
                rows = [
                    (k, *pts[i], *pts[i - 1])
                    for k, (_, pts) in enumerate(polys)
                    for i in range(len(pts))
                    if pts[i][1] != pts[i - 1][1]
                ]
                arr = np.array(rows, float).reshape(-1, 5)
                count = np.array([n for n, _ in polys], dtype=np.int64)
                poly = (arr[:, 0].astype(np.int64), *arr[:, 1:].T, count)
            self._squares[key] = (
                np.array(own, dtype=np.int64),
                e[:, 0],
                e[:, 1],
                dx,
                dy,
                inv,
                lo2,
                (limit + NOISE_M) ** 2,
                edges,
                radii,
                poly,
            )
        return self._squares[key]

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
            if n in skip or box_gap(self.items[n].box, box) > self.items[n].radius:
                continue
            for item in self.solids[n]:
                if item.polygon is None:
                    if any(
                        _segments_apart(p, q, e) < item.radius - TOUCH_M - EDGE_TOLERANCE_M
                        for e in item.edges
                    ):
                        return True
                elif _through(p, q, item):
                    return True
        return False


def solids(item: Obstacle) -> list[Obstacle]:
    """What stands: a wall's runs, and each fence along it as drawn (square ends) with the closed
    gap behind it."""
    if not item.shapes:
        return [item]
    runs = [item.edges[k] for ks, outline in item.parts if outline is None for k in ks]
    out = [replace(item, edges=runs, parts=(), shapes=())]
    for shape in item.shapes:
        pts = list(shape)
        out.append(_obstacle([(*pts[k - 1], *p) for k, p in enumerate(pts)], 0.0, pts))
    return out


def _through(p: Point, q: Point, item: Obstacle) -> bool:
    """Does the segment p-q run through a polygon obstacle?"""
    return any(crossing((*p, *q), e) for e in item.edges) or any(
        bool(point_in_polygon(np.float64(x), np.float64(y), item.polygon))
        and min(to_edge(x, y, e)[0] for e in item.edges) > EDGE_TOLERANCE_M  # on its face: no
        for x, y in (p, q)
    )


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
    return any(to_edge(x, y, e)[0] <= item.radius + TOUCH_M + EDGE_TOLERANCE_M for e in item.edges)


def box_gap(a: tuple, b: tuple) -> float:
    return hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _narrowest_open(
    first: Obstacle,
    second: Obstacle,
    within_m: float,
    index: Index,
    ids: tuple[int, int],
    whole: tuple[Obstacle, Obstacle] | None = None,
    own: tuple[tuple[int, ...], tuple[int, ...]] = ((), ()),
) -> Gap | None:
    """The narrowest gap between two obstacles (or parts of `whole`) that is not plugged; None
    if they touch."""
    return _narrowest(first, second, within_m, index, ids, whole or (first, second), own)[0]


def _open_gaps(
    first: Obstacle,
    second: Obstacle,
    within_m: float,
    shut_m: float,
    index: Index,
    ids: tuple[int, int],
    whole: tuple[Obstacle, Obstacle] | None = None,
    own: tuple[tuple[int, ...], tuple[int, ...]] = ((), ()),
    options: list[tuple[float, Point, Point]] | None = None,
) -> list[Gap]:
    """The narrowest open gap; where the two touch or close to a seam there, also each slit
    where the floor between them opens again."""
    outer = whole or (first, second)
    gap, options, closed = _narrowest(first, second, within_m, index, ids, outer, own, options)
    found = [] if gap is None else [gap]
    reach = first.radius + second.radius
    if not closed and rounded(min(d for d, _, _ in options) - reach) >= shut_m:
        return found  # open at its narrowest place: that place is the gap, as ever
    narrow = [g for g in found if rounded(g.width) >= shut_m]
    return found + _slits(first, second, options, within_m, shut_m, index, ids, outer, own, narrow)


def _narrowest(
    first: Obstacle,
    second: Obstacle,
    within_m: float,
    index: Index,
    ids: tuple[int, int],
    outer: tuple[Obstacle, Obstacle],
    own: tuple[tuple[int, ...], tuple[int, ...]],
    options: list[tuple[float, Point, Point]] | None = None,
) -> tuple[Gap | None, list[tuple[float, Point, Point]], bool]:
    """The narrowest open gap, every candidate, and whether the two touch or overlap."""
    options = _endpoint_distances(first, second) if options is None else options
    if _overlap(first, second):
        return None, options, True
    reach = first.radius + second.radius
    # the true nearest, not the first sorted (ties go leftmost); a touch within float noise too
    if min(d for d, _, _ in options) - reach <= EDGE_TOLERANCE_M:
        return None, options, True  # they touch: closed
    for dist, p, q in options:
        width = dist - reach
        if width >= within_m - EDGE_TOLERANCE_M:
            return None, options, False
        gap = _gap(first, second, dist, p, q)
        if _is_open(gap, first, second, index, ids, outer, own):
            return gap, options, False  # not plugged or cut through by a third wall or cover
    return None, options, False


def _gap(first: Obstacle, second: Obstacle, dist: float, p: Point, q: Point) -> Gap:
    unit = ((q[0] - p[0]) / dist, (q[1] - p[1]) / dist)
    a = (p[0] + unit[0] * first.radius, p[1] + unit[1] * first.radius)
    b = (q[0] - unit[0] * second.radius, q[1] - unit[1] * second.radius)
    return Gap(dist - (first.radius + second.radius), a, b)


def _is_open(
    gap: Gap,
    first: Obstacle,
    second: Obstacle,
    index: Index,
    ids: tuple[int, int],
    outer: tuple[Obstacle, Obstacle],
    own: tuple[tuple[int, ...], tuple[int, ...]],
) -> bool:
    a, b = gap.a, gap.b
    return (
        not index.covers_point(gap.middle, skip=ids)
        and not index.crosses(a, b, skip=ids)
        and not _hidden(outer[0], own[0], first, a, b)
        and not _hidden(outer[1], own[1], second, b, a)
        and not _plugs(outer[0], own[0], gap.middle)
        and not _plugs(outer[1], own[1], gap.middle)
    )


def _slits(
    first: Obstacle,
    second: Obstacle,
    options: list[tuple[float, Point, Point]],
    within_m: float,
    shut_m: float,
    index: Index,
    ids: tuple[int, int],
    outer: tuple[Obstacle, Obstacle],
    own: tuple[tuple[int, ...], tuple[int, ...]],
    known: list[Gap],
) -> list[Gap]:
    """Narrow places between two obstacles that close somewhere: one per opening (`known` holds
    one already), each between faces that stay apart, square to it within 15 degrees (no wedge
    running into the close)."""
    reach = first.radius + second.radius
    found: list[Gap] = []
    for dist, p, q in options:
        width = dist - reach
        if width >= within_m - EDGE_TOLERANCE_M:
            break
        if rounded(width) < shut_m:
            continue
        gap = _gap(first, second, dist, p, q)
        unit = ((q[0] - p[0]) / dist, (q[1] - p[1]) / dist)
        if not (_square(first, p, unit) and _square(second, q, (-unit[0], -unit[1]))):
            continue  # a face at its end runs on toward the other: not the narrowest place there
        if _faces_close(first, p, second, q, shut_m):
            continue  # a wedge into the place where they close
        if any(_one_floor(gap, g, first, second) for g in [*known, *found]):
            continue  # the same opening as a narrower one
        if not _through_either(gap, first, second) and _is_open(
            gap, first, second, index, ids, outer, own
        ):
            found.append(gap)
    return found


def _square(item: Obstacle, p: Point, unit: Point) -> bool:
    """Does every face at p turn away from the way across, or run within 15 degrees of square?"""
    for e in item.edges:
        if to_edge(*p, e)[0] > EDGE_TOLERANCE_M:
            continue
        for x, y in (e[:2], e[2:]):
            length = hypot(x - p[0], y - p[1])
            if (
                length > EDGE_TOLERANCE_M
                and ((x - p[0]) * unit[0] + (y - p[1]) * unit[1]) / length > SQUARE_SIN
            ):
                return False
    return True


def _one_floor(gap: Gap, other: Gap, first: Obstacle, second: Obstacle) -> bool:
    """Do two slits lie on one stretch of narrow floor: from one middle to the other, the floor
    across is nowhere wider than the wider slit (a pocket between them makes two doors)?"""
    (ax, ay), (bx, by) = gap.middle, other.middle
    widest = max(gap.width, other.width) + SAME_FLOOR_M
    steps = max(ceil(hypot(bx - ax, by - ay) / 0.05), 1)
    for k in range(steps + 1):
        pt = (ax + (bx - ax) * k / steps, ay + (by - ay) * k / steps)
        one, two = _clearance(first, pt), _clearance(second, pt)
        if one <= 0.0 or two <= 0.0 or one + two > widest:
            return False
    return True


def _clearance(item: Obstacle, point: Point) -> float:
    """How far the point is from the obstacle's face (0 inside it)."""
    x, y = point
    if item.polygon is not None and bool(
        point_in_polygon(np.float64(x), np.float64(y), item.polygon)
    ):
        return 0.0
    return max(min(to_edge(x, y, e)[0] for e in item.edges) - item.radius, 0.0)


def _faces_close(first: Obstacle, p: Point, second: Obstacle, q: Point, shut_m: float) -> bool:
    """Do the faces at the two ends of a gap meet, or close to a seam, somewhere?"""
    mine = [e for e in first.edges if to_edge(*p, e)[0] <= EDGE_TOLERANCE_M]
    theirs = [e for e in second.edges if to_edge(*q, e)[0] <= EDGE_TOLERANCE_M]
    reach = first.radius + second.radius
    return any(
        rounded(max(_segments_apart(e[:2], e[2:], f) - reach, 0.0)) < shut_m
        for e in mine
        for f in theirs
    )


def _through_either(gap: Gap, first: Obstacle, second: Obstacle) -> bool:
    """Does the gap, less its ends, run through or along one of its own two obstacles?"""
    length = hypot(gap.b[0] - gap.a[0], gap.b[1] - gap.a[1])
    ux, uy = (gap.b[0] - gap.a[0]) / length, (gap.b[1] - gap.a[1]) / length
    p = (gap.a[0] + ux * TOUCH_M, gap.a[1] + uy * TOUCH_M)
    q = (gap.b[0] - ux * TOUCH_M, gap.b[1] - uy * TOUCH_M)
    # half the end trim: a slit square to a face clears it by about TOUCH_M past its end
    return any(
        (item.polygon is not None and _through(p, q, item))
        or any(_segments_apart(p, q, e) < item.radius + TOUCH_M / 2 for e in item.edges)
        for item in (first, second)
    )


def _others(item: Obstacle, mine: tuple[int, ...]) -> list[Obstacle]:
    """The wall's parts other than the one a gap is measured from."""
    return [part for part, ks in _parts(item) if ks != mine] if item.parts else []


def _plugs(item: Obstacle, mine: tuple[int, ...], middle: Point) -> bool:
    """Does another part of the wall (a fence along it) stand on the gap's middle, as a third
    obstacle there would?"""
    return any(_on_obstacle(part, *middle) for part in _others(item, mine))


def _hidden(item: Obstacle, mine: tuple[int, ...], own: Obstacle, end: Point, other: Point) -> bool:
    """Does a gap from one part of a wall run through another part (a fence along it), as it
    would through a third wall or cover, or back through its own fence?"""
    length = hypot(other[0] - end[0], other[1] - end[1])
    if not item.parts or length <= 2 * TOUCH_M:
        return False
    ux, uy = (other[0] - end[0]) / length, (other[1] - end[1]) / length
    p = (end[0] + ux * TOUCH_M, end[1] + uy * TOUCH_M)
    q = (other[0] - ux * TOUCH_M, other[1] - uy * TOUCH_M)
    if own.polygon is not None and _through(p, q, own):
        return True
    for part in _others(item, mine):
        if part.polygon is None:
            if any(
                _segments_apart(p, q, e) < part.radius - TOUCH_M - EDGE_TOLERANCE_M
                for e in part.edges
            ):
                return True
        elif _through(p, q, part):
            return True
    return False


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
    return sorted(
        found,
        key=lambda f: (
            round(f[0], 6),
            round(f[1][0] + f[2][0], 6),  # an ulp along a stretch doesn't pick the other end
            round(f[1][1] + f[2][1], 6),
        ),
    )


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
    """Do the two edges cross, each end more than float noise off the other's line?"""

    def apart(e: Edge, x: float, y: float, x1: float, y1: float) -> bool:
        length = hypot(e[2] - e[0], e[3] - e[1])
        one = (e[2] - e[0]) * (y - e[1]) - (e[3] - e[1]) * (x - e[0])
        two = (e[2] - e[0]) * (y1 - e[1]) - (e[3] - e[1]) * (x1 - e[0])
        return one * two < 0 and min(abs(one), abs(two)) > EDGE_TOLERANCE_M * length

    return apart(b, *a) and apart(a, *b)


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
