"""Scores a drawn reading against its answer key by the confirmed match rule."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from math import degrees, dist, hypot, inf

import cv2
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from app.layout import Cover, Layout, Markers, Wall
from app.rules.base import RuleContext
from app.rules.config import load_config
from app.rules.gaps import TOUCH_M, Gap, find_gaps, rounded
from app.rules.grid import EDGE_TOLERANCE_M, WALL_THICKNESS_M

Point = tuple[float, float]
Seg = tuple[Point, Point]

NEAR_M = 0.8  # how far a wall or a cover's outline may lie from the key
WALL_SHARE = 0.9  # covered share that makes a full match
STRAIGHT_DEG = 20.0  # turns under this are one wall; a drawn wall may turn this much and cover
EXTRA_MIN_M = 0.5  # shortest extra stretch of wall that counts
PARTNER_M = EXTRA_MIN_M  # how much of a reading wall runs along a key wall it stands for
OPENING_M = 4.0  # rule 9's widest gap that is an opening
IGNORED_M = 5.5  # key gaps from OPENING_M up to here are neither an opening nor an extra
MARKER_M = 1.5  # how far a cover's middle or a marker may lie from the key
STEP_M = 0.05  # spacing of the points walked along walls and outlines
LINK_M = 0.5  # extra points this close are one stretch
JOIN_M = 0.05  # key wall ends this close are one joint
ON_M = TOUCH_M  # a gap end this close to an obstacle (or inside it) lies on it: rule 9's slack
LABELS = ("A", "B", "X")
_CONFIG = load_config()


@dataclass(frozen=True)
class Plan:
    """Walls, covers (corners, height) and markers in one frame, in metres."""

    walls: tuple[Seg, ...] = ()
    covers: tuple[tuple[tuple[Point, ...], str], ...] = ()
    markers: tuple[tuple[str, Point], ...] = ()  # label and point; no label for a blob: ""

    @classmethod
    def from_layout(cls, layout: Layout) -> Plan:
        m = layout.markers
        return cls(
            tuple((tuple(w.a), tuple(w.b)) for w in layout.walls),
            tuple((tuple(map(tuple, c.points)), c.height) for c in layout.covers),
            (("A", tuple(m.spawn_a)), ("B", tuple(m.spawn_b)), ("X", tuple(m.objective))),
        )

    def moved(self, f: Callable[[np.ndarray], np.ndarray]) -> Plan:
        """Every point through `f`, which maps an (n, 2) array."""

        def one(p: Point) -> Point:
            x, y = f(np.array([p], float))[0]
            return float(x), float(y)

        return Plan(
            tuple((one(a), one(b)) for a, b in self.walls),
            tuple((tuple(map(one, pts)), h) for pts, h in self.covers),
            tuple((name, one(p)) for name, p in self.markers),
        )


@dataclass
class Counts:
    tp: float = 0.0
    fn: float = 0.0
    fp: float = 0.0

    def add(self, other: Counts) -> None:
        self.tp, self.fn, self.fp = self.tp + other.tp, self.fn + other.fn, self.fp + other.fp

    @property
    def f1(self) -> float:
        total = 2 * self.tp + self.fn + self.fp
        return 1.0 if total == 0 else 2 * self.tp / total


@dataclass
class Score:
    """Wall counts include the openings, which are also kept apart."""

    walls: Counts = field(default_factory=Counts)
    openings: Counts = field(default_factory=Counts)
    covers: Counts = field(default_factory=Counts)
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------ geometry ----
def _sample(a: Point, b: Point, step: float = STEP_M) -> np.ndarray:
    length = hypot(b[0] - a[0], b[1] - a[1])
    n = max(1, int(np.ceil(length / step)))
    t = np.linspace(0.0, 1.0, n + 1)[:, None]
    return np.array(a, float) + t * (np.array(b, float) - np.array(a, float))


def outline(points: Sequence[Point], step: float = STEP_M) -> np.ndarray:
    pts = list(points)
    return np.vstack([_sample(p, q, step) for p, q in zip(pts, pts[1:] + pts[:1], strict=True)])


def _seg_array(walls: Sequence[Seg]) -> np.ndarray:
    return np.array(walls, float).reshape(-1, 2, 2)


def _distances(points: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """(n, m) distance from each point to each segment."""
    if len(segs) == 0 or len(points) == 0:
        return np.full((len(points), len(segs)), inf)
    a, d = segs[:, 0], segs[:, 1] - segs[:, 0]
    px, py = points[:, 0:1], points[:, 1:2]
    len2 = np.maximum((d**2).sum(1), 1e-18)
    t = np.clip(((px - a[:, 0]) * d[:, 0] + (py - a[:, 1]) * d[:, 1]) / len2, 0.0, 1.0)
    return np.hypot(a[:, 0] + t * d[:, 0] - px, a[:, 1] + t * d[:, 1] - py)


def _angles(segs: np.ndarray) -> np.ndarray:
    d = segs[:, 1] - segs[:, 0]
    return np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180.0


def _turn(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Smallest turn between two undirected directions in degrees, broadcast."""
    return np.abs((a - b + 90.0) % 180.0 - 90.0)


def _near_and_parallel(points: np.ndarray, dirs: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """Per point: some segment within NEAR_M that turns under STRAIGHT_DEG from the point's wall."""
    if len(points) == 0 or len(segs) == 0:
        return np.zeros(len(points), bool)
    near = _distances(points, segs) <= NEAR_M
    parallel = _turn(dirs[:, None], _angles(segs)[None, :]) < STRAIGHT_DEG
    return (near & parallel).any(axis=1)


def _near(points: np.ndarray, segs: np.ndarray, within: float = NEAR_M) -> np.ndarray:
    if len(points) == 0 or len(segs) == 0:
        return np.zeros(len(points), bool)
    return (_distances(points, segs) <= within).any(axis=1)


def _poly_segs(points: Sequence[Point]) -> np.ndarray:
    pts = list(points)
    return _seg_array(list(zip(pts, pts[1:] + pts[:1], strict=True)))


def _inside(p: Point, poly: Sequence[Point]) -> bool:
    return cv2.pointPolygonTest(np.array(poly, np.float32), (float(p[0]), float(p[1])), False) >= 0


def centroid(points: Sequence[Point]) -> Point:
    pts = np.array(points, float)
    x, y = pts[:, 0], pts[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    cross = x * y1 - x1 * y
    area = cross.sum() / 2
    if abs(area) < 1e-9:
        return float(x.mean()), float(y.mean())
    return float(((x + x1) * cross).sum() / (6 * area)), float(
        ((y + y1) * cross).sum() / (6 * area)
    )


def _area(pts: Sequence[Point]) -> float:
    a = np.array(pts, float)
    x, y = a[:, 0], a[:, 1]
    return float(abs((x * np.roll(y, -1) - np.roll(x, -1) * y).sum()) / 2)


def _convex(pts: Sequence[Point]) -> bool:
    a = np.array(pts, float)
    d1 = np.roll(a, -1, 0) - a
    d2 = np.roll(d1, -1, 0)
    cross = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    return bool((cross >= -1e-9).all() or (cross <= 1e-9).all())


def _clip(subject: Sequence[Point], clip: Sequence[Point]) -> list[Point]:
    """The part of `subject` inside the convex `clip` (Sutherland-Hodgman)."""
    c = np.array(clip, float)
    sign = 1.0 if _signed(c) > 0 else -1.0
    out = [tuple(p) for p in subject]
    for i in range(len(c)):
        a, b = c[i], c[(i + 1) % len(c)]

        def inside(p, a=a, b=b):
            return sign * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) >= 0

        def cut(p, q, a=a, b=b):
            d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
            d2 = (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])
            t = d1 / (d1 - d2)
            return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))

        given, out = out, []
        for p, q in zip(given, given[1:] + given[:1], strict=True):
            if inside(q):
                if not inside(p):
                    out.append(cut(p, q))
                out.append(q)
            elif inside(p):
                out.append(cut(p, q))
        if not out:
            break
    return out


def _signed(a: np.ndarray) -> float:
    x, y = a[:, 0], a[:, 1]
    return float((x * np.roll(y, -1) - np.roll(x, -1) * y).sum())


def area_share(a: Sequence[Point], b: Sequence[Point]) -> float:
    """Shared area over the larger area of two polygons; the shape must be convex on one side."""
    larger = max(_area(a), _area(b))
    if larger == 0:
        return 0.0
    for subject, clip in ((a, b), (b, a)):
        if _convex(clip):
            part = _clip(subject, clip)
            return _area(part) / larger if len(part) >= 3 else 0.0
    raise ValueError("neither cover is convex")


# --------------------------------------------------------------------------------- walls ----
def key_walls(walls: Sequence[Seg]) -> list[list[int]]:
    """Pieces meeting end to end that turn under STRAIGHT_DEG are one wall: numbers per wall."""
    parent = list(range(len(walls)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ends = [(n, k, np.array(walls[n][k], float)) for n in range(len(walls)) for k in (0, 1)]
    options = []
    for i, (n, k, p) in enumerate(ends):
        for m, j, q in ends[i + 1 :]:
            if n == m or hypot(*(p - q)) > JOIN_M:
                continue
            u = p - np.array(walls[n][1 - k], float)  # along n towards the joint
            v = np.array(walls[m][1 - j], float) - q  # along m away from it
            lu, lv = hypot(*u), hypot(*v)
            if lu == 0 or lv == 0:
                continue
            turn = degrees(np.arccos(np.clip((u @ v) / (lu * lv), -1, 1)))
            if turn < STRAIGHT_DEG:
                options.append((turn, n, k, m, j))
    used: set[tuple[int, int]] = set()
    for _, n, k, m, j in sorted(options):  # each end runs on into at most one piece
        if (n, k) not in used and (m, j) not in used:
            used |= {(n, k), (m, j)}
            parent[find(n)] = find(m)
    groups: dict[int, list[int]] = {}
    for n in range(len(walls)):
        groups.setdefault(find(n), []).append(n)
    return list(groups.values())


def _walk(walls: Sequence[Seg]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points along every wall piece, each point's piece direction and piece number."""
    pts, dirs, owner = [], [], []
    for n, (a, b) in enumerate(walls):
        p = _sample(a, b)
        pts.append(p)
        dirs.append(np.full(len(p), _angles(_seg_array([(a, b)]))[0]))
        owner.append(np.full(len(p), n))
    if not pts:
        return np.zeros((0, 2)), np.zeros(0), np.zeros(0, int)
    return np.vstack(pts), np.concatenate(dirs), np.concatenate(owner)


def _stretches(points: np.ndarray) -> list[np.ndarray]:
    """Points grouped into stretches (each within LINK_M of the next) that are EXTRA_MIN_M long."""
    if len(points) == 0:
        return []
    pairs = cKDTree(points).query_pairs(LINK_M, output_type="ndarray")
    graph = coo_matrix(
        (np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])) if len(pairs) else ([], ([], [])),
        shape=(len(points), len(points)),
    )
    count, label = connected_components(graph, directed=False)
    out = []
    for c in range(count):
        group = points[label == c]
        if _diameter(group) >= EXTRA_MIN_M - 1e-9:
            out.append(group)
    return out


def _diameter(points: np.ndarray) -> float:
    if len(points) < 2:
        return 0.0
    if len(points) > 400:  # the far corners of the bounding box and a thinned copy find it
        lo, hi = points.min(0), points.max(0)
        corners = points[
            [
                int(np.argmin(np.hypot(*(points - c).T)))
                for c in (lo, hi, [lo[0], hi[1]], [hi[0], lo[1]])
            ]
        ]
        points = np.vstack([points[:: len(points) // 300], corners])
    diff = points[:, None, :] - points[None, :, :]
    return float(np.sqrt((diff**2).sum(-1)).max())


# ------------------------------------------------------------------------------- openings ----
def _context(plan: Plan) -> RuleContext:
    """Rule 9's context over a plan, built without the layout's caps (a reading may pass them)."""
    walls = [Wall.model_construct(a=a, b=b) for a, b in plan.walls]
    covers = [Cover.model_construct(points=list(p), height=h, fence=False) for p, h in plan.covers]
    markers = Markers.model_construct(spawn_a=(0.0, 0.0), spawn_b=(0.0, 0.0), objective=(0.0, 0.0))
    layout = Layout.model_construct(
        version=1, size_m=(1.0, 1.0), walls=walls, covers=covers, markers=markers
    )
    return RuleContext(layout, _CONFIG)


def _gap_key(gap: Gap) -> tuple:
    return tuple(round(v, 6) for p in (gap.a, gap.b) for v in p)


def gaps_of(plan: Plan, within_m: float = OPENING_M) -> list[Gap]:
    return find_gaps(_context(plan), within_m)


def ignored_gaps(plan: Plan) -> list[Gap]:
    """Gaps the key's two obstacles leave from OPENING_M up to IGNORED_M clear."""
    context = _context(plan)
    kept = {_gap_key(g) for g in find_gaps(context, OPENING_M)}
    return [g for g in find_gaps(context, IGNORED_M) if _gap_key(g) not in kept]


def classify(width: float) -> str:
    """Rule 9's class of a clear width: shut, narrow or open."""
    section = _CONFIG["passage_width"]
    w = rounded(width)
    if w < section["closed_below_m"]:
        return "shut"
    return "narrow" if w < section["min_width_m"] else "open"


Item = tuple[str, int]  # ("w", number) a wall (a key wall chain or a reading piece), ("c", number)


def _owners(plan: Plan, chain_of: Sequence[int], points: Sequence[Point]) -> list[frozenset[Item]]:
    """Every obstacle each point lies on (within ON_M of its face, or inside), else the nearest;
    `chain_of` maps a wall piece to its wall."""
    p = np.array(points, float).reshape(-1, 2)
    items: list[Item] = [("w", chain_of[n]) for n in range(len(plan.walls))]
    on, face = [], []  # per obstacle: how far outside it, how far from its face
    if plan.walls:
        d = _distances(p, _seg_array(plan.walls)) - WALL_THICKNESS_M / 2
        on.append(np.maximum(d, 0.0))
        face.append(np.abs(d))
    for i, (pts, _) in enumerate(plan.covers):
        d = _distances(p, _poly_segs(pts)).min(axis=1)
        inside = np.array([_inside(tuple(q), pts) for q in p])
        on.append(np.where(inside, 0.0, d)[:, None])
        face.append(d[:, None])
        items.append(("c", i))
    on_all, face_all = np.hstack(on), np.hstack(face)
    out = []
    for k in range(len(p)):
        mine = frozenset(items[j] for j in np.flatnonzero(on_all[k] <= ON_M))
        out.append(mine or frozenset({items[int(face_all[k].argmin())]}))
    return out


def _sides(a: frozenset[Item], b: frozenset[Item]) -> tuple[frozenset[Item], frozenset[Item]]:
    """A gap's two ends' obstacles; one that both ends lie on stays only where it is alone."""
    return (a, b) if a == b else ((a - b) or a, (b - a) or b)


def _pairs(a: frozenset[Item], b: frozenset[Item]) -> set[frozenset[Item]]:
    """Every pair of obstacles a gap with these two sides lies between."""
    return {frozenset((x, y)) for x in a for y in b if x != y or a == b}


def _chain_of(walls: Sequence[Seg]) -> list[int]:
    out = [0] * len(walls)
    for n, chain in enumerate(key_walls(walls)):
        for i in chain:
            out[i] = n
    return out


def _partners(key: Plan, reading: Plan, cover_pairs: dict[int, int]) -> dict[Item, set[Item]]:
    """Per reading piece, the key walls and covers it stands for (empty: an extra piece)."""
    chains = key_walls(key.walls)
    targets = [(("w", n), _seg_array([key.walls[i] for i in ch])) for n, ch in enumerate(chains)]
    targets += [  # walls drawn along a missed cover's outline stand for it
        (("c", i), _poly_segs(key.covers[i][0]))
        for i in range(len(key.covers))
        if i not in cover_pairs
    ]
    out: dict[Item, set[Item]] = {}
    for j, (a, b) in enumerate(reading.walls):
        pts = _sample(a, b)
        dirs = np.full(len(pts), _angles(_seg_array([(a, b)]))[0])
        length = hypot(b[0] - a[0], b[1] - a[1])
        need = min(PARTNER_M, length)
        mine = set()
        for item, segs in targets:
            along = float(_near_and_parallel(pts, dirs, segs).mean()) * length
            if along > 0 and along >= need - 1e-9:
                mine.add(item)
        out[("w", j)] = mine
    of_reading = {j: i for i, j in cover_pairs.items()}
    key_segs = _seg_array(key.walls)
    for j, (pts, _) in enumerate(reading.covers):
        if j in of_reading:
            out[("c", j)] = {("c", of_reading[j])}
            continue
        ring = outline(pts)
        mine = set()
        if len(key.walls) and _near(ring, key_segs).mean() >= WALL_SHARE:  # key walls read as it
            for n, ch in enumerate(chains):
                segs = _seg_array([key.walls[i] for i in ch])
                if _near(ring, segs).sum() * STEP_M >= PARTNER_M:
                    mine.add(("w", n))
        out[("c", j)] = mine
    return out


def _piece(plan: Plan, item: Item) -> tuple[np.ndarray, float, Sequence[Point] | None]:
    """A reading piece's segments, the radius they are thickened by, and a cover's outline."""
    if item[0] == "w":
        return _seg_array([plan.walls[item[1]]]), WALL_THICKNESS_M / 2, None
    pts = plan.covers[item[1]][0]
    return _poly_segs(pts), 0.0, pts


def _cut(s: np.ndarray, t: np.ndarray) -> bool:
    def side(u, v, w):
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])

    return side(s[0], s[1], t[0]) * side(s[0], s[1], t[1]) < 0 and (
        side(t[0], t[1], s[0]) * side(t[0], t[1], s[1]) < 0
    )


def _apart(plan: Plan, a: Item, b: Item) -> float:
    """The clear distance between two reading pieces (0 where they touch or overlap)."""
    sa, ra, pa = _piece(plan, a)
    sb, rb, pb = _piece(plan, b)
    if (pa is not None and _inside(tuple(sb[0, 0]), pa)) or (
        pb is not None and _inside(tuple(sa[0, 0]), pb)
    ):
        return 0.0
    if any(_cut(s, t) for s in sa for t in sb):
        return 0.0
    d = min(_distances(sa.reshape(-1, 2), sb).min(), _distances(sb.reshape(-1, 2), sa).min())
    return max(float(d) - ra - rb, 0.0)


def _without_gap(reading: Plan, mine: list[Item], theirs: list[Item], same: bool) -> str:
    """The class of a key opening whose two obstacles' partners have no gap the finder reports."""
    if not same and set(mine) & set(theirs):
        return "shut"  # one piece stands for both: it runs across the opening
    clear = min((_apart(reading, a, b) for a in mine for b in theirs if a != b), default=inf)
    return "open" if clear >= OPENING_M - EDGE_TOLERANCE_M else "shut"


def _openings(
    key: Plan, reading: Plan, partners: dict[Item, set[Item]], out: Score
) -> tuple[list[Gap], list[Gap]]:
    """Counts the openings; returns the key gaps missed and the extra reading gaps."""
    chain_of = _chain_of(key.walls)

    def sides(g: Gap) -> tuple[frozenset[Item], frozenset[Item]]:
        return _sides(*_owners(key, chain_of, [g.a, g.b]))

    key_gaps: list[tuple[Gap, frozenset[Item], frozenset[Item]]] = []
    for g in sorted(gaps_of(key), key=lambda g: g.width):
        p, q = sides(g)
        for n, (k, a, b) in enumerate(key_gaps):
            if _pairs(p, q) & _pairs(a, b) and dist(g.middle, k.middle) <= NEAR_M:
                # measured once from each wall of a corner: one opening, between all their sides
                if not (p & a and q & b):
                    p, q = q, p
                key_gaps[n] = (k, *_sides(a | p, b | q))
                break
        else:
            key_gaps.append((g, p, q))
    known = {pair for _, a, b in key_gaps for pair in _pairs(a, b)}
    known |= {pair for g in ignored_gaps(key) for pair in _pairs(*sides(g))}

    kept = [item for item, s in partners.items() if s]  # unpaired pieces take no part
    walls = [i for kind, i in kept if kind == "w"]
    covers = [i for kind, i in kept if kind == "c"]
    paired = Plan(tuple(reading.walls[i] for i in walls), tuple(reading.covers[i] for i in covers))
    back = {("w", n): ("w", i) for n, i in enumerate(walls)}
    back |= {("c", n): ("c", i) for n, i in enumerate(covers)}
    read_gaps = []
    for g in gaps_of(paired):
        ends = _owners(paired, range(len(paired.walls)), [g.a, g.b])
        a, b = (frozenset(back[x] for x in end) for end in ends)
        both = [(x, y) for x in a for y in b if x != y]
        read_gaps.append((g, both or [(x, y) for x in a for y in b]))

    missed: list[Gap] = []
    scored: list[tuple[Gap, list[Item], list[Item], bool, list[int]]] = []
    pairs: list[set[frozenset[Item]]] = []
    for g, p, q in key_gaps:
        mine = [r for r, s in partners.items() if s & p]
        theirs = [r for r, s in partners.items() if s & q]
        if not mine or not theirs:
            out.notes.append(f"opening at {_at(g.middle)}: an obstacle not drawn, not scored")
            continue
        across = set(mine) & set(theirs) if p != q else set()  # runs across the opening
        found = [
            m
            for m, (_, combos) in enumerate(read_gaps)
            if any(
                a != b
                and not {a, b} & across
                and ((a in mine and b in theirs) or (a in theirs and b in mine))
                for a, b in combos
            )
        ]
        scored.append((g, mine, theirs, p == q, found))
        pairs.append(_pairs(p, q))

    # key gaps sharing a pair of obstacles: each takes the reading gap nearest it, each once
    group = list(range(len(scored)))
    for n in range(len(scored)):
        for k in range(n):
            if pairs[n] & pairs[k]:
                old, new = group[n], group[k]
                group = [new if x == old else x for x in group]
    chosen: dict[int, Gap | None] = dict.fromkeys(range(len(scored)))
    for label in set(group):
        members = [n for n in range(len(scored)) if group[n] == label]
        if len(members) == 1:
            n = members[0]
            chosen[n] = min(
                (read_gaps[m][0] for m in scored[n][4]), key=lambda r: r.width, default=None
            )
            continue
        options = sorted(
            (dist(scored[n][0].middle, read_gaps[m][0].middle), n, m)
            for n in members
            for m in scored[n][4]
        )
        taken: set[int] = set()
        for _, n, m in options:
            if chosen[n] is None and m not in taken:
                chosen[n] = read_gaps[m][0]
                taken.add(m)
    for n, (g, mine, theirs, same, _) in enumerate(scored):
        r = chosen[n]
        want = classify(g.width)
        got = classify(r.width) if r else _without_gap(reading, mine, theirs, same)
        if want == got:
            out.openings.tp += 1
        else:
            out.openings.fn += 1
            missed.append(g)
            out.notes.append(f"opening at {_at(g.middle)}: key {want}, read {got}")

    extras: list[Gap] = []
    for g, combos in read_gaps:
        if classify(g.width) == "shut":
            continue
        if any(
            frozenset((x, y)) in known and not ({x, y} <= partners[a] or {x, y} <= partners[b])
            for a, b in combos
            for x in partners[a]
            for y in partners[b]
            if x != y
        ):
            continue  # the key has a gap between these two: it is that opening
        if not any(
            any(x != y for x in partners[a] for y in partners[b])
            or (a[0] == b[0] == "w" and any(x[0] == "w" for x in partners[a] & partners[b]))
            for a, b in combos
        ):
            continue  # pieces of one missed item: that item's miss
        if any(dist(g.middle, e.middle) <= NEAR_M for e in extras):
            continue  # one mistake, one count
        extras.append(g)
        out.openings.fp += 1
        out.notes.append(f"extra opening at {_at(g.middle)}, {g.width:.1f} m")
    return missed, extras


# ------------------------------------------------------------------------------ the score ----
def score(key: Plan, reading: Plan) -> Score:
    """Walls (with openings) and covers of `reading` against `key`, both in one frame."""
    out = Score()
    cover_pairs = _pair_covers(key, reading)
    missed_gaps, extra_gaps = _openings(key, reading, _partners(key, reading, cover_pairs), out)

    cover_outcome = _score_covers(key, reading, cover_pairs, out)
    missed_covers = [key.covers[i][0] for i, credit in cover_outcome.items() if credit == 0.0]

    # wall pieces the reading covers
    kpts, kdir, kown = _walk(key.walls)
    rsegs = _seg_array(reading.walls)
    covered = _near_and_parallel(kpts, kdir, rsegs)
    inside = np.zeros(len(kpts), bool)  # key wall inside an extra opening is not required
    for gap in extra_gaps:
        inside |= _near(kpts, _seg_array([(gap.a, gap.b)])) & ~covered
    for chain in key_walls(key.walls):
        mine = np.isin(kown, chain)
        required = mine & ~inside
        if not required.any():
            out.notes.append(f"wall {chain}: inside an extra opening, dropped")
            continue
        share = float((covered & required).sum() / required.sum())
        credit = 1.0 if share >= WALL_SHARE else share
        out.walls.tp += credit
        out.walls.fn += 1.0 - credit
        if credit < 1.0:
            out.notes.append(f"wall {chain}: covered {share:.2f}")

    # reading wall that supports no key wall
    pts, dirs, _ = _walk(reading.walls)
    loose = ~_near_and_parallel(pts, dirs, _seg_array(key.walls))
    for gap in missed_gaps:  # a gap drawn shut: the stroke across it is not also an extra
        loose &= ~_near(pts, _seg_array([(gap.a, gap.b)]))
    for cover in missed_covers:  # a cover read as walls: its walls are not extras
        loose &= ~_near(pts, _poly_segs(cover))
    for stretch in _stretches(pts[loose]):
        out.walls.fp += 1
        out.notes.append(f"extra wall near {_at(tuple(stretch.mean(0)))}")
    out.walls.tp += out.openings.tp
    out.walls.fn += out.openings.fn
    out.walls.fp += out.openings.fp
    return out


def all_missed(key: Plan) -> Score:
    """Every item of the key a miss (a fit that failed): walls, openings and covers."""
    out = Score()
    out.openings.fn = len(gaps_of(key))
    out.walls.fn = len(key_walls(key.walls)) + out.openings.fn
    out.covers.fn = len(key.covers)
    return out


def _at(p: Sequence[float]) -> str:
    return f"({p[0]:.1f}, {p[1]:.1f})"


def _pair_covers(key: Plan, reading: Plan) -> dict[int, int]:
    """Key cover to reading cover, nearest middles first, each within MARKER_M and used once."""
    kc = [centroid(p) for p, _ in key.covers]
    rc = [centroid(p) for p, _ in reading.covers]
    pairs = sorted((dist(a, b), i, j) for i, a in enumerate(kc) for j, b in enumerate(rc))
    taken_k: dict[int, int] = {}
    taken_r: set[int] = set()
    for apart, i, j in pairs:
        if apart <= MARKER_M and i not in taken_k and j not in taken_r:
            taken_k[i] = j
            taken_r.add(j)
    return taken_k


def _score_covers(
    key: Plan, reading: Plan, taken_k: dict[int, int], out: Score
) -> dict[int, float]:
    """Counts the covers and returns each key cover's credit."""
    taken_r = set(taken_k.values())
    credit: dict[int, float] = {}
    for i, (kpts, kheight) in enumerate(key.covers):
        if i not in taken_k:
            credit[i] = 0.0
            out.notes.append(f"cover {i}: not found")
        else:
            rpts, rheight = reading.covers[taken_k[i]]
            if rheight != kheight:
                credit[i] = 0.0
                out.notes.append(f"cover {i}: read {rheight}, key {kheight}")
            else:
                share = float(_near(outline(kpts), _poly_segs(rpts)).mean())
                credit[i] = 1.0 if share >= WALL_SHARE else max(share, area_share(kpts, rpts))
                if credit[i] < 1.0:
                    out.notes.append(f"cover {i}: partial {credit[i]:.2f}")
        out.covers.tp += credit[i]
        out.covers.fn += 1.0 - credit[i]
    key_wall_segs = _seg_array(key.walls)
    for j, (rpts, _) in enumerate(reading.covers):
        if j in taken_r:
            continue
        if _near(outline(rpts), key_wall_segs).mean() >= WALL_SHARE:
            out.notes.append(f"cover {j}: key walls read as a cover, not an extra")
            continue  # the key's walls are the miss
        out.covers.fp += 1
        out.notes.append(f"extra cover near {_at(centroid(rpts))}")
    return credit


# ------------------------------------------------------------------------------- markers ----
def _crosses(p: Point, q: Point, key: Plan) -> bool:
    """The line from p to q cuts a key wall or cover."""
    seg = _seg_array([(p, q)])[0]

    def cut(a: np.ndarray, b: np.ndarray) -> bool:
        def side(u, v, w):
            return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])

        return side(seg[0], seg[1], a) * side(seg[0], seg[1], b) < 0 and (
            side(a, b, seg[0]) * side(a, b, seg[1]) < 0
        )

    for a, b in key.walls:
        if cut(np.array(a), np.array(b)):
            return True
    for pts, _ in key.covers:
        if any(cut(a, b) for a, b in _poly_segs(pts)) or _inside(q, pts) != _inside(p, pts):
            return True
    return False


def marker_hits(key: Plan, found: Sequence[tuple[str, Point]], labelled: bool) -> dict[str, bool]:
    """Per key marker: a found one (same label if `labelled`) within MARKER_M, no wall between."""
    out = {}
    for label, point in key.markers:
        out[label] = any(
            (not labelled or name == label)
            and hypot(point[0] - p[0], point[1] - p[1]) <= MARKER_M
            and not _crosses(point, p, key)
            for name, p in found
        )
    return out


def letter_truth(key: Plan, position: Point) -> str:
    """The key marker's label a cutout stands on (within MARKER_M), else "other"."""
    best, name = MARKER_M, "other"
    for label, point in key.markers:
        d = hypot(point[0] - position[0], point[1] - position[1])
        if d <= best:
            best, name = d, label
    return name


__all__ = [
    "IGNORED_M",
    "LABELS",
    "OPENING_M",
    "Counts",
    "all_missed",
    "Plan",
    "Score",
    "area_share",
    "centroid",
    "classify",
    "gaps_of",
    "ignored_gaps",
    "key_walls",
    "letter_truth",
    "marker_hits",
    "score",
]
