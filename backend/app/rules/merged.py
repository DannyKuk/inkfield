"""Approved fences read as one shape with the wall they lie along, for rule 9."""

from dataclasses import dataclass, field
from math import ceil, cos, hypot, radians

from app.rules.config import load_config
from app.rules.grid import WALL_THICKNESS_M

Point = tuple[float, float]
Edge = tuple[float, float, float, float]

R = WALL_THICKNESS_M / 2
# nearer than a closed gap (rule 9 rounds widths to 0.1 m first): nobody fits between a fence
# and its wall, so they are one shape
CLOSED_M = load_config()["passage_width"]["closed_below_m"] - 0.05 - 1e-9
PAST_M = R + 0.01  # the footprint runs this far past a wall's ends (a border fence's overhang)
NOISE_M = 0.001  # a fence this little past the footprint is inside it
ON_M = 0.03  # a fence end this close to the wall's line is no corner
END_M = 0.01  # a fence's line this close to a wall's end is at that end
ALONG_COS = cos(radians(15))  # a fence turned further than this from a wall is its own


@dataclass
class Merged:
    """What the fences lying along one wall add to its obstacle."""

    edges: list[Edge] = field(default_factory=list)  # centre lines, read like a drawn wall's
    bends: list[Point] = field(default_factory=list)  # their joins over the wall's shallow bends
    inner: list[Point] = field(default_factory=list)  # ends under the shape: no corner
    sizes: list[int] = field(default_factory=list)  # how many of the edges each fence gave
    fences: list[list[Point]] = field(default_factory=list)  # and its own outline
    shapes: list[list[Point]] = field(default_factory=list)  # and with the closed gap behind it


def merge(
    pieces: list[tuple[Point, Point]],
    walls: list[tuple[Point, Point]],
    bends: set[Point],
    fences: list[list[Point]],
) -> tuple[dict[int, Merged], list[int]]:
    """For each wall (a straight run of `pieces` as drawn), what the fences along it add; and the
    fences that stay covers of their own. A fence inside a piece's or a run's footprint adds
    nothing."""
    ends = [p for wall in walls for p in wall]
    merged: dict[int, Merged] = {}
    left = []
    for f, points in enumerate(fences):
        if any(_inside(points, _Frame(p, q)) for p, q in [*pieces, *walls]):
            continue
        best = None
        for k, (p, q) in enumerate(walls):
            frame = _Frame(p, q)
            if frame.length < 1e-9 or not frame.near(points):
                continue
            st = [frame.local(x) for x in points]
            ss = [s for s, _ in st]
            ts = [t for _, t in st]
            overlap = min(max(ss), frame.length) - max(min(ss), 0.0)
            if overlap < (max(ss) - min(ss)) / 2 and max(map(abs, ts)) > R + CLOSED_M:
                continue  # it crosses the wall's line, or runs on mostly past its end, aside
            if not _along(points, frame) or not _near(st, frame.length, CLOSED_M):
                continue
            rank = (_near(st, frame.length, 0.0), overlap)  # touching first, then the most beside
            if best is None or rank > best[0]:
                best = (rank, k, frame, st)
        if best is None:
            left.append(f)
            continue
        _, k, frame, st = best
        joined = [sum(hypot(e[0] - j[0], e[1] - j[1]) <= END_M for e in ends) > 1 for j in walls[k]]
        _twin(st, frame, joined, bends, out := merged.setdefault(k, Merged()))
        out.fences.append(points)
    return merged, left


class _Frame:
    """A wall's own coordinates: s along it from its first end, t across (left of it)."""

    def __init__(self, p: Point, q: Point):
        self.p, self.q = p, q
        self.length = hypot(q[0] - p[0], q[1] - p[1])
        size = self.length or 1.0
        self.u = (q[0] - p[0]) / size, (q[1] - p[1]) / size
        self.n = (-self.u[1], self.u[0])

    def local(self, x: Point) -> tuple[float, float]:
        dx, dy = x[0] - self.p[0], x[1] - self.p[1]
        return dx * self.u[0] + dy * self.u[1], dx * self.n[0] + dy * self.n[1]

    def world(self, s: float, t: float) -> Point:
        return (
            self.p[0] + self.u[0] * s + self.n[0] * t,
            self.p[1] + self.u[1] * s + self.n[1] * t,
        )

    def near(self, points: list[Point]) -> bool:
        xs, ys = [x for x, _ in points], [y for _, y in points]
        pad = PAST_M + R + CLOSED_M
        return (
            min(xs) <= max(self.p[0], self.q[0]) + pad
            and max(xs) >= min(self.p[0], self.q[0]) - pad
            and min(ys) <= max(self.p[1], self.q[1]) + pad
            and max(ys) >= min(self.p[1], self.q[1]) - pad
        )


def _inside(points: list[Point], frame: _Frame) -> bool:
    """Does the fence lie within the wall's footprint?"""
    if frame.length < 1e-9 or not frame.near(points):
        return False
    return all(
        -PAST_M - NOISE_M <= s <= frame.length + PAST_M + NOISE_M and abs(t) <= R + NOISE_M
        for s, t in map(frame.local, points)
    )


def _near(st: list[tuple[float, float]], length: float, within: float) -> bool:
    """Does the fence come within `within` of the wall's footprint?"""
    piece, s0, s1, t = st, -PAST_M - within, length + PAST_M + within, R + within
    for axis, cut, way in ((0, s0, 1), (0, s1, -1), (1, -t, 1), (1, t, -1)):
        piece = _clip(piece, axis, cut, way)
        if not piece:
            return False
    return True


def _clip(piece: list[tuple[float, float]], axis: int, cut: float, way: int):
    """The polygon's part where way * (coordinate - cut) >= 0."""
    out = []
    for k, cur in enumerate(piece):
        prev = piece[k - 1]
        a, b = way * (prev[axis] - cut), way * (cur[axis] - cut)
        if (a >= 0) != (b >= 0):
            t = a / (a - b)
            out.append((prev[0] + (cur[0] - prev[0]) * t, prev[1] + (cur[1] - prev[1]) * t))
        if b >= 0:
            out.append(cur)
    return out


def _along(points: list[Point], frame: _Frame) -> bool:
    """Does the fence's longest side run along the wall?"""
    pairs = [(points[k - 1], x) for k, x in enumerate(points)]
    a, b = max(pairs, key=lambda e: hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]))
    length = hypot(b[0] - a[0], b[1] - a[1])
    if length < 1e-9:
        return False
    return abs((b[0] - a[0]) * frame.u[0] + (b[1] - a[1]) * frame.u[1]) / length >= ALONG_COS


def _twin(
    st: list[tuple[float, float]],
    frame: _Frame,
    joined: list[bool],
    bends: set[Point],
    out: Merged,
) -> None:
    """The fence as centre lines a wall's thickness covers, from end to end (gaps to it are measured
    to its own outline), or to the wall's end when it is near."""
    ss = [s for s, _ in st]
    lo_s, hi_s = min(ss), max(ss)
    a, b = lo_s, hi_s
    ends = (0.0, frame.length)
    if -PAST_M <= lo_s <= END_M:  # it reaches the wall's end: it ends where the wall does
        a = 0.0
    if -END_M <= hi_s - frame.length <= PAST_M:
        b = frame.length
    if a > b:
        a = b = (a + b) / 2
    cuts = {a, b, *(s for s in (*ss, *ends) if a + END_M < s < b - END_M)}
    span = (lo_s + R, hi_s - R) if hi_s - lo_s > 2 * R else ((lo_s + hi_s) / 2,) * 2
    across = [(s, *_across(st, min(max(s, span[0]), span[1]))) for s in sorted(cuts)]
    # the face away from the wall's line is the fence's own, to the mm: it is the one that shows
    way = 1 if sum(lo + hi for _, lo, hi in across) >= 0 else -1
    face = [(s, hi - R if way > 0 else lo + R) for s, lo, hi in across]
    # as drawn, square ends, down to the wall's face: what the walk test marks (a line's round
    # cap would reach past the fence's end)
    rims = [(s, *_across(st, s)) for s in sorted(set(ss))]
    top = [(s, hi if way > 0 else lo) for s, lo, hi in rims]
    bottom = [(s, min(lo, R) if way > 0 else max(hi, -R)) for s, lo, hi in reversed(rims)]
    out.shapes.append([frame.world(s, t) for s, t in [*top, *bottom]])
    # it reaches back to the wall's face: a closed gap between them is no floor
    back = [
        (s, min(min(lo, R) + R, f) if way > 0 else max(max(hi, -R) - R, f))
        for (s, lo, hi), (_, f) in zip(across, face, strict=True)
    ]
    lines = [face]
    gaps = [abs(f - b) for (_, f), (_, b) in zip(face, back, strict=True)]
    if max(gaps) > 1e-6:  # thicker than a wall: both faces, lines between, the ends closed
        steps = ceil(max(gaps) / (2 * R))
        pairs = list(zip(face, back, strict=True))
        lines += [[(s, b + (f - b) * k / steps) for (s, f), (_, b) in pairs] for k in range(steps)]
        lines += [[b, f] for b, f in ((back[0], face[0]), (back[-1], face[-1])) if b != f]
    first = len(out.edges)
    for line in lines:
        pts = [frame.world(s, t) for s, t in line]
        out.edges += [(*x, *y) for x, y in zip(pts, pts[1:], strict=False)] or [(*pts[0], *pts[0])]
        for k, ((s, t), x) in enumerate(zip(line, pts, strict=True)):
            end = k in (0, len(line) - 1)
            at = next((i for i, j in enumerate(ends) if abs(s - j) <= END_M), None)
            wall_end = None if at is None else (frame.p, frame.q)[at]
            if wall_end is not None and joined[at]:
                if wall_end in bends:
                    out.bends.append(x)  # the wall's shallow bend, moved out to the fence's face
                elif not end:
                    out.inner.append(x)
            elif wall_end is not None:
                if not end:  # it runs on past the wall's free end
                    out.inner += [x, wall_end] if abs(t) <= ON_M else [x]
            elif not end or (abs(t) <= ON_M and 0 < s < frame.length):
                out.inner.append(x)
    out.sizes.append(len(out.edges) - first)


def _across(st: list[tuple[float, float]], s: float) -> tuple[float, float]:
    """The fence's lowest and highest t where it crosses the line at s."""
    found = []
    for k, (s1, t1) in enumerate(st):
        s0, t0 = st[k - 1]
        if min(s0, s1) - 1e-9 <= s <= max(s0, s1) + 1e-9:
            if abs(s1 - s0) < 1e-12:
                found += [t0, t1]
            else:
                found.append(t0 + (t1 - t0) * (s - s0) / (s1 - s0))
    return min(found), max(found)
