"""Rule 9's passages: narrow gaps grouped into doors and lanes, one marker per passage."""

from dataclasses import dataclass
from math import cos, hypot, radians, sin
from weakref import WeakKeyDictionary

import numpy as np

from app.rules.gaps import Edge, Gap, Index, Point, apart, box_gap, free_run, rounded, to_edge
from app.rules.grid import EDGE_TOLERANCE_M, point_in_polygon

LANE_M = 2.0  # sides at least this long make a lane; shorter ones a door
SIDE_OPEN_M = 4.0  # a lane carries on past an opening up to this wide on one side
CROSS_OPEN_M = 2.0  # and past openings on both sides that overlap less than this
SAME_WAY = sin(radians(15))  # edges or lanes closer than 15 degrees run the same way
IN_LINE = cos(radians(15))
SLOT_WAY = sin(radians(30))  # crates drawn a little turned still face each other across a slot
ACROSS = sin(radians(45))  # a gap within 45 degrees of square across a lane runs across it
SAME_LINE = sin(radians(10))
ON_M = 0.03  # slack for "this gap end lies on that wall or cover"
CUT_M = 0.05  # how far a third obstacle must reach into a strip to cut it
ROUND = 0.05  # numbers are compared after rounding to 0.1 m
BEND_ON_M = 1.0  # a corner may reach this far past both stretches' ends (a cut-off corner)
BEND_BACK_M = 0.3  # or start this far before them (the stretches overlap at a sharp kink)
OPEN_M = 4.0  # floor this deep past a stretch's end is a room, not a bend's corner
END_M = 0.45  # a fence's outline edge this short is its square end
POST_M = 0.1  # a wall shorter than this is a post: its direction says nothing


@dataclass(frozen=True)
class Passage:
    width: float  # the narrowest gap in it
    where: Point  # its marker


@dataclass
class Strip:
    """Narrow floor between two facing edges: a piece of a lane."""

    u: Point  # along the strip
    v: Point  # across it, from the lo side to the hi side
    s0: float  # extent along u (world coordinates projected on u)
    s1: float
    lo: float  # faces across (projected on v)
    hi: float
    sides: tuple[tuple[int, Edge], tuple[int, Edge]]  # (obstacle, edge) on the lo and hi side
    width: float

    def point(self, s: float, t: float) -> Point:
        return (s * self.u[0] + t * self.v[0], s * self.u[1] + t * self.v[1])

    def corners(self) -> list[Point]:
        return [self.point(s, t) for s in (self.s0, self.s1) for t in (self.lo, self.hi)]


def one_per_passage(
    gaps: list[Gap], index: Index, min_m: float, shut_m: float, quiet: frozenset[int] = frozenset()
) -> list[Passage]:
    """Doors and lanes from the counted narrow gaps, narrowest first. A door or lane whose gaps
    are all `quiet` (never a passage on their own) gets no marker."""
    if not gaps:
        return []
    strips = _strips(index, min_m, shut_m)
    chains = _chains(strips, index)
    lanes = _lanes(chains, strips, index)
    owner: dict[int, int] = {}  # gap -> lane
    short: dict[int, int] = {}  # gap -> short group (part of a door)
    for g, gap in enumerate(gaps):
        for n, lane in enumerate(lanes):
            if _across(gap, lane.members, strips, chains, index):
                (owner if lane.long else short).setdefault(g, n)
    for g, gap in enumerate(gaps):
        if g not in owner and g not in short and not _in_line(index, gap):
            for n, lane in enumerate(lanes):
                on = _on_floor(gap.middle, lane.members, strips, chains)
                if lane.long and (on or _in_corner(gap.middle, lane)):
                    owner[g] = n
                    break
    mouths = {j: owner[g] for g in owner for j in _in_line_at(index, gaps[g])}
    for g, gap in enumerate(gaps):
        if g not in owner and g not in short:  # a lane's mouth measured from the same jamb
            lane = next((mouths[j] for j in sorted(_in_line_at(index, gap)) if j in mouths), None)
            if lane is not None:
                owner[g] = lane
    ends = [_vertices(index, gap.a) | _vertices(index, gap.b) for gap in gaps]
    doors = set().union(
        *(ends[g] for g in range(len(gaps)) if g not in owner and _in_line(index, gaps[g]))
    )
    walls = {v: owner[g] for g in owner for v in ends[g]}
    for g, gap in enumerate(gaps):  # a gap beside a lane's mouth, not beside a door, is the lane's
        if g not in owner and g not in short and not _in_line(index, gap) and not ends[g] & doors:
            lane = next((walls[v] for v in sorted(ends[g]) if v in walls), None)
            if lane is not None:
                owner[g] = lane
    passages = []
    for n in sorted(set(owner.values())):
        if all(g in quiet for g in owner if owner[g] == n):
            continue
        mine = [gaps[g] for g in owner if owner[g] == n]
        best = min(mine, key=_rank)
        passages.append(Passage(best.width, best.middle))
    rest = [g for g in range(len(gaps)) if g not in owner]
    floors = {
        n: [strips[m].corners() for c in lane.members for m in chains[c].members]
        for n, lane in enumerate(lanes)
        if not lane.long
    }
    groups = [short.get(g) for g in rest]
    floor = [floors.get(n, []) for n in groups]
    passages += _doors([gaps[g] for g in rest], groups, floor, [g in quiet for g in rest], index)
    return sorted(passages, key=lambda p: (rounded(p.width, 2), p.where))


def across_lanes(gaps: list[Gap], index: Index, min_m: float, shut_m: float) -> list[bool]:
    """Does each gap run across the floor of a lane 2 m or longer?"""
    strips = _strips(index, min_m, shut_m)
    chains = _chains(strips, index)
    lanes = [lane for lane in _lanes(chains, strips, index) if lane.long]
    return [any(_across(g, lane.members, strips, chains, index) for lane in lanes) for g in gaps]


def cover_slots(index: Index, min_m: float, shut_m: float) -> list[Strip]:
    """Narrow floor between covers that runs on along one way for `LANE_M` or longer: a lane on
    its own. Strips join where one side carries on (one cover, or covers closed up by seams, as a
    row drawn in pieces), past an opening up to `SIDE_OPEN_M` on the other side, as lanes do."""
    items = index.items
    strips = [
        s
        for s in _strips(index, min_m, shut_m, SLOT_WAY)
        if all(items[n].polygon is not None for n, _ in s.sides)
    ]
    side = closed_up(index, shut_m)
    group = list(range(len(strips)))

    def root(k: int) -> int:
        while group[k] != k:
            k = group[k]
        return k

    boxes = [_box(st.corners()) for st in strips]
    for a, one in enumerate(strips):
        mine = {side[n] for n, _ in one.sides}
        for b in range(a + 1, len(strips)):
            two = strips[b]
            if box_gap(boxes[a], boxes[b]) > SIDE_OPEN_M or root(a) == root(b):
                continue
            if abs(one.u[0] * two.u[1] - one.u[1] * two.u[0]) > SLOT_WAY:
                continue
            if not mine & {side[n] for n, _ in two.sides}:
                continue
            s = [x * one.u[0] + y * one.u[1] for x, y in two.corners()]
            t = [x * one.v[0] + y * one.v[1] for x, y in two.corners()]
            if min(t) > one.hi - ROUND or max(t) < one.lo + ROUND:
                continue  # beside it, not on the same floor
            if max(min(s) - one.s1, one.s0 - max(s)) <= SIDE_OPEN_M:
                group[root(a)] = root(b)
    out = []
    for top in sorted({root(k) for k in range(len(strips))}):
        members = [k for k in range(len(strips)) if root(k) == top]
        first = strips[members[0]]
        corners = [p for k in members for p in strips[k].corners()]
        along = [x * first.u[0] + y * first.u[1] for x, y in corners]
        across = [x * first.v[0] + y * first.v[1] for x, y in corners]
        longest = max(_facing(index, strips[k], min_m) for k in members)
        if max(max(along) - min(along), longest) >= LANE_M - ROUND - 1e-6:  # 1.95 m reads 2.0
            width = min(strips[k].width for k in members)
            out.append(
                Strip(
                    first.u,
                    first.v,
                    min(along),
                    max(along),
                    min(across),
                    max(across),
                    first.sides,
                    width,
                )
            )
    return out


def _facing(index: Index, strip: Strip, min_m: float) -> float:
    """How far the two sides face each other across narrow floor, measured along each side (the
    shorter): a slot between covers drawn a little turned is as long as the covers."""
    (i, e1), (j, e2) = strip.sides
    r = index.face(i, e1).radius + index.face(j, e2).radius
    return min(_near_part(e1, e2, min_m + r), _near_part(e2, e1, min_m + r))


def _near_part(e: Edge, other: Edge, within: float) -> float:
    """The length of edge e closer than `within` to the other edge (sampled every 5 cm)."""
    length = hypot(e[2] - e[0], e[3] - e[1])
    steps = max(int(length / 0.05), 1)
    near = [
        to_edge(e[0] + (e[2] - e[0]) * k / steps, e[1] + (e[3] - e[1]) * k / steps, other)[0]
        < within - ROUND
        for k in range(steps + 1)
    ]
    return length * (sum(near) - 1) / steps if sum(near) > 1 else 0.0


def closed_up(index: Index, shut_m: float) -> list[int]:
    """For every obstacle, its group: covers that touch or sit closer than `shut_m` are one."""
    items = index.items
    group = list(range(len(items)))

    def root(k: int) -> int:
        while group[k] != k:
            k = group[k]
        return k

    for i, first in enumerate(items):
        if first.polygon is None:
            continue
        pad = shut_m
        box = (first.box[0] - pad, first.box[1] - pad, first.box[2] + pad, first.box[3] + pad)
        for j in sorted(index.near_box(box)):
            second = items[j]
            if j > i and second.polygon is not None and rounded(apart(first, second)) < shut_m:
                group[root(i)] = root(j)
    return [root(k) for k in range(len(items))]


def _box(points: list[Point]) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _rank(gap: Gap) -> tuple:
    return rounded(gap.width, 2), rounded(gap.middle[0], 2), rounded(gap.middle[1], 2)


# --- strips: narrow floor between two facing edges -------------------------------------------


def _strips(index: Index, min_m: float, shut_m: float, way: float = SAME_WAY) -> list[Strip]:
    """The strips whose sides turn at most `way` from each other; built once per index (lanes and
    slots ask for them several times a check) at the slots' turn and kept to `way`; a wider turn
    is built on its own."""
    if way > SLOT_WAY:
        return _all_strips(index, min_m, shut_m, way)
    built = _STRIPS.setdefault(index, {})
    if (min_m, shut_m) not in built:
        built[min_m, shut_m] = _all_strips(index, min_m, shut_m, SLOT_WAY)
    return [s for s in built[min_m, shut_m] if _turn(s) <= way]


_STRIPS: WeakKeyDictionary = WeakKeyDictionary()


def _turn(strip: Strip) -> float:
    """How far the strip's sides turn from each other, as `_strip` measures it."""
    (u, _), (u2, _) = (_unit(e) for _, e in strip.sides)
    return abs(u[0] * u2[1] - u[1] * u2[0])


def _all_strips(index: Index, min_m: float, shut_m: float, way: float) -> list[Strip]:
    items = index.items
    out: list[Strip] = []
    for i, first in enumerate(items):
        pad = min_m + first.radius + 0.4
        box = (first.box[0] - pad, first.box[1] - pad, first.box[2] + pad, first.box[3] + pad)
        for j in sorted(index.near_box(box)):
            second = items[j]
            if j <= i or box_gap(first.box, second.box) >= min_m + first.radius + second.radius:
                continue
            for e1 in _faces(index, i):
                for e2 in _faces(index, j):
                    out += _strip(index, (i, e1), (j, e2), min_m, shut_m, way)
    return out


def _faces(index: Index, n: int) -> list[Edge]:
    """Its edges, and the square end of each fence along a wall: its centre lines end round."""
    item = index.items[n]
    return [
        *item.edges,
        *(
            e
            for p in index.faces[n]
            if p.polygon is not item.polygon
            for e in p.edges
            if hypot(e[2] - e[0], e[3] - e[1]) <= END_M
        ),
    ]


def _unit(e: Edge) -> tuple[Point, float]:
    dx, dy = e[2] - e[0], e[3] - e[1]
    length = hypot(dx, dy)
    return ((dx / length, dy / length) if length else (0.0, 0.0)), length


def _strip(
    index: Index, one: tuple, two: tuple, min_m: float, shut_m: float, way: float = SAME_WAY
) -> list[Strip]:
    (i, e1), (j, e2) = one, two
    (u, len1), (u2, len2) = _unit(e1), _unit(e2)
    if len1 == 0 or len2 == 0 or abs(u[0] * u2[1] - u[1] * u2[0]) > way:
        return []
    if u[0] < -1e-9 or (abs(u[0]) <= 1e-9 and u[1] < 0):
        u = (-u[0], -u[1])  # the same frame whichever way the wall was drawn
    v = (-u[1], u[0])
    sl = lambda x, y: (x * u[0] + y * u[1], x * v[0] + y * v[1])  # noqa: E731
    (a1, l1), (b1, _) = sl(e1[0], e1[1]), sl(e1[2], e1[3])
    (a2, la), (b2, lb) = sl(e2[0], e2[1]), sl(e2[2], e2[3])
    s0, s1 = max(min(a1, b1), min(a2, b2)), min(max(a1, b1), max(a2, b2))
    if s1 < s0 - 1e-9 or a2 == b2:
        return []
    s1 = max(s1, s0)  # ends that meet within float noise meet: a strip of no length
    across = lambda s: la + (lb - la) * (s - a2) / (b2 - a2) - l1  # noqa: E731
    d0, d1 = across(s0), across(s1)
    if d0 * d1 <= 0:
        return []
    sign = 1.0 if d0 > 0 else -1.0
    r1, r2 = index.face(i, e1).radius, index.face(j, e2).radius
    for n, e, toward in ((i, e1, sign), (j, e2, -sign)):
        face = index.face(n, e).polygon
        if face is not None and toward * _outward(face, e, v) <= 0:
            return []  # the other edge is behind this cover's (or fence's) face
    s0, s1 = _where_narrow(s0, s1, abs(d0) - r1 - r2, abs(d1) - r1 - r2, min_m, shut_m)
    if s1 < s0:
        return []
    width = min(abs(across(s)) for s in (s0, s1)) - r1 - r2
    l2 = l1 + across((s0 + s1) / 2)  # the second edge's line, at the strip's middle
    if sign > 0:
        lo, hi, sides = l1 + r1, l2 - r2, ((i, e1), (j, e2))
    else:
        lo, hi, sides = l2 + r2, l1 - r1, ((j, e2), (i, e1))
    pieces = _uncut(index, (i, j), u, v, s0, s1, lo, hi, (e1, e2))
    return [Strip(u, v, p0, p1, lo, hi, sides, width) for p0, p1 in pieces]


def _outward(polygon: list[Point], e: Edge, v: Point) -> float:
    """How much the cover edge's outward normal points along v."""
    turned = polygon[1:] + polygon[:1]
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(polygon, turned, strict=True))
    dx, dy = e[2] - e[0], e[3] - e[1]
    nx, ny = (dy, -dx) if area > 0 else (-dy, dx)
    return nx * v[0] + ny * v[1]


def _where_narrow(s0: float, s1: float, c0: float, c1: float, min_m: float, shut_m: float):
    """The part of [s0, s1] where the clear width (c0 at s0, c1 at s1, linear) is narrow."""
    lo, hi = shut_m - ROUND - EDGE_TOLERANCE_M, min_m - ROUND - EDGE_TOLERANCE_M  # as widths round
    if s1 - s0 <= 1e-9:
        return (s0, s1) if lo <= c0 < hi else (1.0, 0.0)
    for limit, keep_below in ((hi, True), (lo, False)):
        inside0 = (c0 < limit) == keep_below
        inside1 = (c1 < limit) == keep_below
        if not inside0 and not inside1:
            return 1.0, 0.0
        if inside0 != inside1:
            cut = s0 + (limit - c0) / (c1 - c0) * (s1 - s0)
            if inside0:
                s1, c1 = cut, limit
            else:
                s0, c0 = cut, limit
    return s0, s1


def _uncut(
    index: Index, own: tuple, u: Point, v: Point, s0, s1, lo, hi, sides: tuple = ()
) -> list[tuple]:
    """[s0, s1] less the stretches where a third wall or cover reaches into the strip, or where
    a side's face lies behind another centre line of its own wall (a fence along it)."""
    corners = [(s * u[0] + t * v[0], s * u[1] + t * v[1]) for s in (s0, s1) for t in (lo, hi)]
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    cuts = []
    near = index.near((min(xs) - 0.4, min(ys) - 0.4, max(xs) + 0.4, max(ys) + 0.4))
    for n in own:
        item = index.items[n]
        side = sides[own.index(n)]
        if near[n] and item.polygon is None and len(item.edges) > 1:
            ahead = _in_front(item.edges, side, u, v, (lo + hi) / 2)
            cuts += [(c0, c1) for c0, c1 in ahead if c1 > s0 and c0 < s1]
        if item.polygon is not None or index.face(n, side).polygon is None:
            near[n] = False  # from a fence's square end, its wall's run cuts as a third one would
    cuts += _reach_in(index, near, u, v, (s0, s1, lo, hi))
    pieces, start = [], s0
    for c0, c1 in sorted(cuts):  # a cut within float noise of a piece's end leaves none
        if c0 > start + EDGE_TOLERANCE_M:
            pieces.append((start, c0))
        start = max(start, c1)
    if not cuts or start < s1 - EDGE_TOLERANCE_M:
        pieces.append((start, s1))
    return pieces


def _reach_in(index: Index, near: np.ndarray, u: Point, v: Point, strip: tuple) -> list[tuple]:
    """The s-ranges where the edges of the `near` obstacles reach `CUT_M` or more into the strip
    (exactly `CUT_M` within float noise), each widened by its radius (`_clip` on every edge at
    once, the same sums in order), or a cover's body is in the band `CUT_M` or more from both
    faces. A fence stands as drawn: nothing of it past its ends."""
    s0, s1, lo, hi = strip
    own, e, r = index.solid_table
    keep = near[own]
    e, r = e[keep], r[keep]
    sa, la = e[:, 0] * u[0] + e[:, 1] * u[1], e[:, 0] * v[0] + e[:, 1] * v[1]
    sb, lb = e[:, 2] * u[0] + e[:, 3] * u[1], e[:, 2] * v[0] + e[:, 3] * v[1]
    low, high = lo + CUT_M - r - EDGE_TOLERANCE_M, hi - CUT_M + r + EDGE_TOLERANCE_M
    flat = la == lb
    with np.errstate(divide="ignore", invalid="ignore"):  # a flat edge's t is unused
        ta, tb = (low - la) / (lb - la), (high - la) / (lb - la)
        t0, t1 = np.maximum(np.minimum(ta, tb), 0.0), np.minimum(np.maximum(ta, tb), 1.0)
        p0 = np.where(flat, sa, sa + (sb - sa) * t0)
        p1 = np.where(flat, sb, sa + (sb - sa) * t1)
    hit = (low <= high) & np.where(flat, (low <= la) & (la <= high), t0 <= t1)
    c0, c1 = np.minimum(p0, p1) - r, np.maximum(p0, p1) + r
    hit &= (c1 > s0) & (c0 < s1)
    out = list(zip(c0[hit].tolist(), c1[hit].tolist(), strict=True))
    body = _polygon_ids(index)[keep]
    on = body >= 0
    if not on.any():
        return out
    # a cover standing across the band with no edge in it: where the band's lines run through it
    sa, sb, la, lb, body = sa[on], sb[on], la[on], lb[on], body[on]
    for line in (lo + CUT_M, hi - CUT_M):
        x = (la > line) != (lb > line)
        if not x.any():
            continue
        t = (line - la[x]) / (lb[x] - la[x])
        at = sa[x] + (sb[x] - sa[x]) * t
        at = at[np.lexsort((at, body[x]))]
        a, b = at[0::2], at[1::2]
        inside = (b > s0) & (a < s1)
        out += list(zip(a[inside].tolist(), b[inside].tolist(), strict=True))
    return out


_BODIES: WeakKeyDictionary = WeakKeyDictionary()


def _polygon_ids(index: Index) -> np.ndarray:
    """For each row of `solid_table`, which polygon it is an edge of; -1 for a wall's line."""
    if index not in _BODIES:
        ids, k = [], 0
        for parts in index.solids:
            for part in parts:
                ids += [k if part.polygon is not None else -1] * len(part.edges)
                k += 1
        _BODIES[index] = np.array(ids, dtype=np.int64)
    return _BODIES[index]


def _in_front(edges: list[Edge], side: Edge, u: Point, v: Point, floor: float) -> list[tuple]:
    """The s-ranges where another centre line of the side's own wall (a fence along it) stands
    `CUT_M` or more nearer the strip's floor than the side's line: the face there is its."""
    sa, la = side[0] * u[0] + side[1] * u[1], side[0] * v[0] + side[1] * v[1]
    sb, lb = side[2] * u[0] + side[3] * u[1], side[2] * v[0] + side[3] * v[1]
    if abs(sb - sa) < 1e-9:
        return []
    way = 1.0 if (la + lb) / 2 < floor else -1.0
    out = []
    for e in edges:
        if e == side:
            continue
        ends = [(x * u[0] + y * u[1], x * v[0] + y * v[1]) for x, y in (e[:2], e[2:])]
        ahead = [(s, way * (t - la - (lb - la) * (s - sa) / (sb - sa))) for s, t in ends]
        part = _clip(*ahead, CUT_M - EDGE_TOLERANCE_M, float("inf"))
        if part is None:
            continue
        out.append((min(part), max(part)))
    return out


def _clip(a: Point, b: Point, lo: float, hi: float) -> tuple[float, float] | None:
    """The s-range of segment a-b (as (s, l)) where lo <= l <= hi."""
    if lo > hi:
        return None
    (sa, la), (sb, lb) = a, b
    if la == lb:
        return (sa, sb) if lo <= la <= hi else None
    t0, t1 = sorted(((lo - la) / (lb - la), (hi - la) / (lb - la)))
    t0, t1 = max(t0, 0.0), min(t1, 1.0)
    if t0 > t1:
        return None
    return sa + (sb - sa) * t0, sa + (sb - sa) * t1


# --- lanes: strips joined along the way and round bends --------------------------------------


class _Sets:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def root(self, n: int) -> int:
        while self.parent[n] != n:
            self.parent[n] = self.parent[self.parent[n]]
            n = self.parent[n]
        return n

    def join(self, a: int, b: int) -> None:
        a, b = self.root(a), self.root(b)
        if a != b:
            self.parent[max(a, b)] = min(a, b)

    def groups(self) -> list[list[int]]:
        out: dict[int, list[int]] = {}
        for n in range(len(self.parent)):
            out.setdefault(self.root(n), []).append(n)
        return list(out.values())


@dataclass
class Chain:
    """Strips that carry on one after another the same way: a straight stretch of lane."""

    members: list[int]
    u: Point
    v: Point
    s0: float
    s1: float
    ends: tuple[Point, Point]  # middle of the floor at s0 and at s1
    mouths: tuple[tuple[Point, Point], tuple[Point, Point]]  # across the floor at s0 and s1
    width: float
    flipped: set[int]  # strips whose lo and hi sides swap in this chain's frame
    past: float = 0.0  # how far one side runs on past the ends, across a short opening


def _frame(strip: Strip, u: Point) -> bool:
    return strip.u[0] * u[0] + strip.u[1] * u[1] < 0


def _span(strip: Strip, u: Point, v: Point) -> tuple[float, float, float, float]:
    pts = strip.corners()
    s = [p[0] * u[0] + p[1] * u[1] for p in pts]
    l_ = [p[0] * v[0] + p[1] * v[1] for p in pts]
    return min(s), max(s), min(l_), max(l_)


def _near_pairs(boxes: list[tuple], pad: float):
    """Pairs of boxes closer than `pad`, via 4 m squares."""
    squares: dict[tuple[int, int], list[int]] = {}
    for n, (x0, y0, x1, y1) in enumerate(boxes):
        for ix in range(int((x0 - pad) // 4), int((x1 + pad) // 4) + 1):
            for iy in range(int((y0 - pad) // 4), int((y1 + pad) // 4) + 1):
                squares.setdefault((ix, iy), []).append(n)
    seen = set()
    for members in squares.values():
        for a in members:
            for b in members:
                if a < b and (a, b) not in seen and box_gap(boxes[a], boxes[b]) <= pad:
                    seen.add((a, b))
                    yield a, b


def _box(points: list[Point]) -> tuple[float, float, float, float]:
    return (
        min(p[0] for p in points),
        min(p[1] for p in points),
        max(p[0] for p in points),
        max(p[1] for p in points),
    )


def _chains(strips: list[Strip], index: Index) -> list[Chain]:
    sets = _Sets(len(strips))
    boxes = [_box(s.corners()) for s in strips]
    for a, b in _near_pairs(boxes, 2 * SIDE_OPEN_M + CROSS_OPEN_M + 1.0):  # the longest bridge
        if _carries_on(strips[a], strips[b], index):
            sets.join(a, b)
    chains = []
    for members in sets.groups():
        main = max(members, key=lambda m: strips[m].s1 - strips[m].s0)
        u, v = strips[main].u, strips[main].v
        spans = {m: _span(strips[m], u, v) for m in members}
        first = min(members, key=lambda m: spans[m][0])
        last = max(members, key=lambda m: spans[m][1])
        s0, s1 = spans[first][0], spans[last][1]
        ends = _centre(spans[first], s0, u, v), _centre(spans[last], s1, u, v)
        mouths = _mouth(spans[first], s0, u, v), _mouth(spans[last], s1, u, v)
        width = min(strips[m].width for m in members)
        flipped = {m for m in members if _frame(strips[m], u)}
        chain = Chain(members, u, v, s0, s1, ends, mouths, width, flipped)
        chain.past = _past(chain, strips[first], -1, index) + _past(chain, strips[last], 1, index)
        chains.append(chain)
    return chains


def _past(chain: Chain, strip: Strip, way: int, index: Index) -> float:
    """How far the floor runs on past the chain's end (way 1: at s1, -1: at s0) along a wall or
    cover behind a door: the other side is a wall with a door in it (pieces 2 m or longer either
    side of an opening under SIDE_OPEN_M), and the thing behind ends within the opening."""
    u, v = chain.u, chain.v
    end = chain.s1 if way > 0 else chain.s0
    reach = [max(way * a for a in _along(e, u)) for _, e in strip.sides]
    on = [r > way * end + ROUND for r in reach]
    if on[0] == on[1]:
        return 0.0  # both sides end here, or both carry on (something stands across)
    side, open_side = (0, 1) if on[0] else (1, 0)
    n, e = strip.sides[open_side]
    if _unit(e)[1] < LANE_M - ROUND:
        return 0.0  # a short piece: no wall with a door in it
    line = (e[0] + e[2]) / 2 * v[0] + (e[1] + e[3]) / 2 * v[1]
    start = way * end
    lo = chain.ends[1 if way > 0 else 0]
    resume = None
    pad = SIDE_OPEN_M + 1.0
    box = (lo[0] - pad, lo[1] - pad, lo[0] + pad, lo[1] + pad)
    for m in index.near_box(box):
        if m == n:
            continue
        for f in index.items[m].edges:
            fu, _ = _unit(f)
            if abs(fu[0] * u[1] - fu[1] * u[0]) > SAME_WAY:
                continue
            across = [f[0] * v[0] + f[1] * v[1], f[2] * v[0] + f[3] * v[1]]
            if min(abs(a - line) for a in across) > 0.15 + EDGE_TOLERANCE_M:
                continue
            near = min(way * a for a in _along(f, u))
            if near >= start - ROUND and (resume is None or near < resume[0]):
                resume = (near, _unit(f)[1])
    radius = index.face(n, e).radius
    if resume is None or resume[1] < LANE_M - ROUND:
        return 0.0
    if rounded(resume[0] - start - 2 * radius) > SIDE_OPEN_M or reach[side] > resume[0]:
        return 0.0  # a wide opening, or the thing behind runs past it (a strip there already)
    run = reach[side] - start
    hi = (lo[0] + way * run * u[0], lo[1] + way * run * u[1])
    return 0.0 if run <= 0 or index.crosses(lo, hi) else run


def _centre(span: tuple, s: float, u: Point, v: Point) -> Point:
    l_ = (span[2] + span[3]) / 2
    return (s * u[0] + l_ * v[0], s * u[1] + l_ * v[1])


def _mouth(span: tuple, s: float, u: Point, v: Point) -> tuple[Point, Point]:
    return tuple((s * u[0] + t * v[0], s * u[1] + t * v[1]) for t in (span[2], span[3]))


def _carries_on(a: Strip, b: Strip, index: Index) -> bool:
    """Is b the same lane as a, further along (or alongside) the same way?"""
    if abs(a.u[0] * b.u[1] - a.u[1] * b.u[0]) > SAME_WAY:
        return False
    flip = _frame(b, a.u)
    bs0, bs1, bl0, bl1 = _span(b, a.u, a.v)
    if min(a.hi, bl1) - max(a.lo, bl0) < 0.5 * min(a.width, b.width):
        return False  # side by side, not one after the other
    if bs0 > a.s1 + 1e-6:
        first, second, ahead = a, b, True
    elif bs1 < a.s0 - 1e-6:
        first, second, ahead = b, a, False
    else:
        return True  # they overlap: one floor
    u, v = a.u, a.v
    f_span = _span(first, u, v)
    s_span = _span(second, u, v)
    if index.crosses(_centre(f_span, f_span[1], u, v), _centre(s_span, s_span[0], u, v)):
        return False  # something stands across the way between them
    open_at = []
    for side in (0, 1):
        f_side = first.sides[side if not (flip and not ahead) else 1 - side]
        s_side = second.sides[side if not (flip and ahead) else 1 - side]
        if f_side[0] == s_side[0] and _runs_on(index, f_side, s_side, u):
            continue  # the same wall or cover runs on: closed
        f_end = max(_along(f_side[1], u))
        s_start = min(_along(s_side[1], u))
        r = index.face(*f_side).radius, index.face(*s_side).radius
        start, stop = f_end + r[0], s_start - r[1]
        if stop > start:
            if rounded(stop - start) > SIDE_OPEN_M:
                return False  # a wide opening on one side ends the lane
            open_at.append((start, stop))
    if len(open_at) == 2:
        both = min(open_at[0][1], open_at[1][1]) - max(open_at[0][0], open_at[1][0])
        if rounded(both) >= CROSS_OPEN_M:
            return False  # a cross street: open on both sides for 2 m or more
    return True


def _runs_on(index: Index, one: tuple[int, Edge], two: tuple[int, Edge], u: Point) -> bool:
    """Does the obstacle's face run on between two of its edges, not round a pocket in a cover?"""
    item = index.items[one[0]]
    if item.polygon is None:
        return True
    e = one[1]
    mid = (max(_along(e, u)) + min(_along(two[1], u))) / 2
    a = _along(e, u)
    if abs(a[1] - a[0]) < 1e-9:
        return True
    t = (mid - a[0]) / (a[1] - a[0])
    x, y = e[0] + (e[2] - e[0]) * t, e[1] + (e[3] - e[1]) * t
    if point_in_polygon(np.float64(x), np.float64(y), item.polygon):
        return True
    return min(to_edge(x, y, f)[0] for f in item.edges) <= ON_M


def _along(e: Edge, u: Point) -> tuple[float, float]:
    return e[0] * u[0] + e[1] * u[1], e[2] * u[0] + e[3] * u[1]


@dataclass
class Lane:
    members: list[int]  # chains
    long: bool  # 2 m or longer: a lane; shorter: part of a door
    corners: list[list[Point]]  # the floor where two stretches meet round a bend


def _lanes(chains: list[Chain], strips: list[Strip], index: Index) -> list[Lane]:
    """Chains joined round bends; where three or more meet, only the two straightest join."""
    found = []  # (how far from straight on, end of one, end of other, corner floor)
    boxes = [_box(list(c.ends)) for c in chains]
    for a, b in _near_pairs(boxes, 2 * LANE_M):
        one, two = chains[a], chains[b]
        if abs(one.u[0] * two.u[1] - one.u[1] * two.u[0]) <= SAME_WAY:
            continue
        if _on_floor(_halfway(one), [b], strips, chains) or _on_floor(
            _halfway(two), [a], strips, chains
        ):
            continue  # one floor seen both ways (a small box), not two lanes meeting
        found += _bends(a, one, b, two, index)
    best: dict[tuple, tuple] = {}
    for _, end, other, _ in sorted(found, key=lambda f: f[:3]):  # straightest first
        best.setdefault(end, other)
        best.setdefault(other, end)
    sets = _Sets(len(chains))
    corners = []
    for _, end, other, corner in found:
        if best[end] == other and best[other] == end:
            sets.join(end[0], other[0])
            corners.append((end[0], corner))
    lanes = []
    for members in sets.groups():
        length = sum(chains[c].s1 - chains[c].s0 + chains[c].past for c in members)
        mine = [corner for c, corner in corners if c in members]
        lanes.append(Lane(members, length >= LANE_M - ROUND - EDGE_TOLERANCE_M, mine))
    return lanes


def _bends(a: int, one: Chain, b: int, two: Chain, index: Index) -> list[tuple]:
    """Ends of the two stretches that meet in a walled corner: both end where their middle
    lines cross, and a wall stands across the way just past each end."""
    (ux, uy), (wx, wy) = one.u, two.u
    det = ux * wy - uy * wx
    out = []
    for k, p in enumerate(one.ends):
        for j, q in enumerate(two.ends):
            sk, sj = (1 if k else -1), (1 if j else -1)  # outwards from each end
            t = ((q[0] - p[0]) * wy - (q[1] - p[1]) * wx) / det * sk
            r = ((q[0] - p[0]) * uy - (q[1] - p[1]) * ux) / det * sj
            reach = [(t, one.width, two.width), (r, two.width, one.width)]
            if not all(-w / 2 - BEND_BACK_M <= d <= w + BEND_ON_M for d, w, _ in reach):
                continue
            if index.crosses(p, q):
                continue
            ways = ((p, (sk * ux, sk * uy), two.width), (q, (sj * wx, sj * wy), one.width))
            if any(free_run(index, e, d, OPEN_M) >= OPEN_M for e, d, _ in ways):
                continue  # it opens out past the end (into a room), not a corner
            turn = sk * ux * sj * wx + sk * uy * sj * wy  # -1 when the two go straight on
            corner = [*one.mouths[k], *two.mouths[j][::-1]]
            out.append((round(turn, 6), (a, k), (b, j), corner))
    return out


def _halfway(chain: Chain) -> Point:
    (x0, y0), (x1, y1) = chain.ends
    return (x0 + x1) / 2, (y0 + y1) / 2


def _across(gap: Gap, members: list[int], strips: list[Strip], chains: list[Chain], index) -> bool:
    """Does the gap run across the lane on its floor: from one side to the other, or from one
    side to something that pokes into the floor (a wall drawn a little too far, a stub)?"""
    for c in members:
        chain = chains[c]
        lo_edges = [strips[m].sides[1 if m in chain.flipped else 0] for m in chain.members]
        hi_edges = [strips[m].sides[0 if m in chain.flipped else 1] for m in chain.members]
        if not _on_floor(gap.middle, [c], strips, chains, reach=gap.width / 2 + 0.1):
            continue
        end = min(chain.ends, key=lambda e: hypot(e[0] - gap.middle[0], e[1] - gap.middle[1]))
        if index.crosses(end, gap.middle):
            continue  # just past the lane's end, but behind a wall across it
        for p, q in ((gap.a, gap.b), (gap.b, gap.a)):
            for side, other in ((lo_edges, hi_edges), (hi_edges, lo_edges)):
                if not _touches(p, side, index):
                    continue
                if _touches(q, other, index):
                    return True
                along = abs((q[0] - p[0]) * chain.u[0] + (q[1] - p[1]) * chain.u[1])
                if along <= ACROSS * gap.width and _on_floor(q, [c], strips, chains):
                    return True
    return False


def _touches(p: Point, sides: list[tuple[int, Edge]], index: Index) -> bool:
    return any(to_edge(*p, e)[0] <= index.face(n, e).radius + ON_M for n, e in sides)


def _in_corner(p: Point, lane: Lane) -> bool:
    return any(_in_polygon(p, corner) for corner in lane.corners)


def _in_polygon(p: Point, pts: list[Point]) -> bool:
    inside = False
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True):
        if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def _on_floor(p: Point, members, strips, chains, reach: float = 0.0) -> bool:
    for c in members:
        chain = chains[c]
        u, v = chain.u, chain.v
        s = p[0] * u[0] + p[1] * u[1]
        if not chain.s0 - reach <= s <= chain.s1 + reach:
            continue
        l_ = p[0] * v[0] + p[1] * v[1]
        for m in chain.members:
            _, _, l0, l1 = _span(strips[m], u, v)
            if l0 - 0.1 <= l_ <= l1 + 0.1:
                return True
    return False


# --- doors -----------------------------------------------------------------------------------


def _doors(
    gaps: list[Gap], groups: list, floors: list, quiet: list[bool], index: Index
) -> list[Passage]:
    """One passage per opening; gaps beside, behind or around it are part of it."""
    jambs = [_in_line_at(index, g) for g in gaps]
    opening = [bool(j) for j in jambs]
    at = [_vertices(index, g.a) | _vertices(index, g.b) for g in gaps]
    corner = [_wall_ends(index, g) for g in gaps]  # a room corner where both walls stop short
    sets = _Sets(len(gaps))
    same = _Sets(len(gaps))
    for a in range(len(gaps)):
        for b in range(a + 1, len(gaps)):
            if groups[a] is not None and groups[a] == groups[b]:
                sets.join(a, b)  # both ends of a short narrow box: one door
                same.join(a, b)
            elif (not opening[a] or not opening[b]) and at[a] & at[b]:
                sets.join(a, b)
            elif opening[a] != opening[b]:
                door, side = (a, b) if opening[a] else (b, a)
                walls = {n for n, *_ in jambs[door]}
                if not corner[side] and _beside(gaps[side], floors[side], gaps[door], walls, index):
                    sets.join(a, b)
            in_line = opening[a] and opening[b]
            if jambs[a] & jambs[b] or (in_line and _same_opening(gaps[a], gaps[b])):
                sets.join(a, b)
                same.join(a, b)
    out = []
    for members in sets.groups():
        if all(quiet[m] for m in members):
            continue
        doors: dict[int, list[int]] = {}
        for m in members:
            if opening[m]:
                doors.setdefault(same.root(m), []).append(m)
        if not doors:
            best = min((gaps[m] for m in members), key=_rank)
            out.append(Passage(best.width, best.middle))
            continue
        for ms in doors.values():  # the opening with walls at both ends first: the door itself
            best = min(ms, key=lambda m: (-len(jambs[m]), _rank(gaps[m])))
            out.append(Passage(gaps[best].width, gaps[best].middle))
    return out


def _beside(gap: Gap, floor: list, door: Gap, walls: set[int], index: Index) -> bool:
    """Does the gap run to the door's own walls, with it or the short narrow floor it crosses
    less than 2 m from the opening: narrow floor beside or behind the door?"""
    ends = (gap.a, gap.b)
    on_walls = any(
        to_edge(*p, e)[0] <= index.items[n].radius + ON_M
        for p in ends
        for n in walls
        for e in index.items[n].edges
    )
    if not on_walls:
        return False
    lines = [(*gap.a, *gap.b)]
    for a, b, c, d in floor:  # corners at (s0, lo), (s0, hi), (s1, lo), (s1, hi)
        lines += [(*a, *b), (*b, *d), (*d, *c), (*c, *a)]
    near = min(min(to_edge(*q, e)[0] for q in (door.a, door.b)) for e in lines)
    near = min(
        near, *(to_edge(*e[k : k + 2], (*door.a, *door.b))[0] for e in lines for k in (0, 2))
    )
    return near < LANE_M - ROUND


def at_bends(index: Index, gap: Gap) -> bool:
    """Does the gap run from a shallow wall bend to another or to a wall's face, so no wall end,
    corner or cover makes it?"""
    bend = False
    for p in gap.a, gap.b:
        found = _vertices(index, p)
        if not found:
            x, y = p
            near = index.near_box((x - ON_M, y - ON_M, x + ON_M, y + ON_M))
            sides = [
                (n, e)
                for n in near
                if index.items[n].polygon is not None
                for e in index.items[n].edges
            ]
            if _touches(p, sides, index):
                return False  # a cover's face
            continue
        bends = {(round(x, 3), round(y, 3)) for n, *_ in found for x, y in index.items[n].bends}
        if any(index.items[n].polygon is not None or (x, y) not in bends for n, x, y in found):
            return False
        bend = True
    return bend


def _wall_ends(index: Index, gap: Gap) -> bool:
    """Does the gap run from one wall's end to another wall's end?"""
    ends = [
        {n for n, *_ in _vertices(index, p) if index.items[n].polygon is None}
        for p in (gap.a, gap.b)
    ]
    return bool(ends[0]) and bool(ends[1]) and ends[0] != ends[1]


def _vertices(index: Index, p: Point) -> set[tuple]:
    """The wall ends and cover corners this gap end sits at."""
    x, y = p
    found = set()
    for n in index.near_box((x - 0.5, y - 0.5, x + 0.5, y + 0.5)):
        item = index.items[n]
        for e in item.edges:
            for vx, vy in ((e[0], e[1]), (e[2], e[3])):
                if hypot(x - vx, y - vy) <= item.radius + ON_M and (vx, vy) not in item.inner:
                    found.add((n, round(vx, 3), round(vy, 3)))
        for _, outline in item.parts:  # a fence along a wall: its own corners, as a cover's
            for vx, vy in outline or ():
                if hypot(x - vx, y - vy) <= ON_M:
                    found.add((n, round(vx, 3), round(vy, 3)))
    return found


def _in_line(index: Index, gap: Gap) -> bool:
    return bool(_in_line_at(index, gap))


def _in_line_at(index: Index, gap: Gap) -> set[tuple]:
    """The wall ends at which the gap is an opening: the wall carries on along the gap's line.
    Two openings from one such jamb are one door measured to different far sides."""
    found = set()
    for p, q in ((gap.a, gap.b), (gap.b, gap.a)):
        length = hypot(p[0] - q[0], p[1] - q[1])
        if length == 0:
            continue
        d = ((p[0] - q[0]) / length, (p[1] - q[1]) / length)
        x, y = p
        for n in index.near_box((x - 0.5, y - 0.5, x + 0.5, y + 0.5)):
            item = index.items[n]
            if item.polygon is not None:
                continue
            fence = {k for ks, outline in item.parts if outline is not None for k in ks}
            for k, e in enumerate(item.edges):
                if k in fence:
                    continue  # a fence's square end is no jamb, as a cover's corner is none
                v, w = (e[0], e[1]), (e[2], e[3])
                for (vx, vy), (wx, wy) in ((v, w), (w, v)):
                    run = hypot(wx - vx, wy - vy)
                    if run < POST_M or hypot(x - vx, y - vy) > item.radius + ON_M:
                        continue  # a tiny post has no line of its own
                    if (vx, vy) not in item.inner and (
                        (wx - vx) * d[0] + (wy - vy) * d[1]
                    ) / run >= IN_LINE:
                        found.add((n, round(vx, 3), round(vy, 3)))
    return found


def _same_opening(g: Gap, h: Gap) -> bool:
    """Do two openings lie on one line and overlap: one door measured twice?"""
    length = hypot(g.b[0] - g.a[0], g.b[1] - g.a[1])
    other = hypot(h.b[0] - h.a[0], h.b[1] - h.a[1])
    if length == 0 or other == 0:
        return False
    d = ((g.b[0] - g.a[0]) / length, (g.b[1] - g.a[1]) / length)
    e = ((h.b[0] - h.a[0]) / other, (h.b[1] - h.a[1]) / other)
    if abs(d[0] * e[1] - d[1] * e[0]) > SAME_LINE:
        return False
    mx, my = h.middle[0] - g.a[0], h.middle[1] - g.a[1]
    if abs(d[0] * my - d[1] * mx) > 0.1:
        return False
    ts = [(p[0] - g.a[0]) * d[0] + (p[1] - g.a[1]) * d[1] for p in (h.a, h.b)]
    return min(length, max(ts)) - max(0.0, min(ts)) > ROUND
