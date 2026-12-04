"""Round 3's code-made proposals: a low cover that fills each narrow passage rule 9 reports."""

from collections.abc import Iterator
from dataclasses import dataclass
from math import ceil, copysign, floor, hypot, radians, sin

from app.fixes.actions import ActionRefused, AddCover
from app.fixes.validate import check_change, validated
from app.layout import Layout, Point
from app.rules.base import RuleContext, RuleResult
from app.rules.gaps import Gap, Index, build_index, obstacles, to_edge
from app.rules.grid import point_in_polygon
from app.rules.rule_passage_width import held, passage_gaps

FILL_ROUND = 3
MAX_PASSAGES = 3
INTO_M = 0.2  # into each side: a wall's centre line
PLUG_M = 0.5  # a plug's depth, the smallest cover side
BEHIND_M = 0.1  # of it behind the gap line
NARROW_M = 2.0  # the stretch: floor where the two sides are closer than this
MAX_STRETCH_M = 6.0  # the largest cover side
STEP_M = 0.1  # the stretch is sampled this far apart
MARCH_M = 0.02  # and each sample walks to the sides in steps this small
SQUARE = sin(radians(5))  # a gap within 5 degrees of an axis gets a cover square to the axes
GONE_M = 0.5  # a marker after this close to the passage's own is the same passage


@dataclass(frozen=True)
class _Frame:
    """A gap's own axes: `u` along it from side a to side b, `n` across it."""

    u: Point
    n: Point
    square: bool

    def at(self, t: float, s: float) -> Point:
        return (t * self.u[0] + s * self.n[0], t * self.u[1] + s * self.n[1])

    def along(self, p: Point) -> float:
        return p[0] * self.u[0] + p[1] * self.u[1]

    def across(self, p: Point) -> float:
        return p[0] * self.n[0] + p[1] * self.n[1]


def fillers(
    before: Layout,
    before_results: list[RuleResult],
    asked: Layout | None = None,
    first_only: bool = False,
) -> list[list[AddCover]]:
    """The proposals: one filler per reported passage, then all of them together when 2 or 3.

    Each passage takes the first placement that passes validation and after which rule 9 no
    longer reports it. `first_only` (a large map): its first placement, checked only by the bots'
    round like any proposal."""
    r9 = next((r for r in before_results if r.id == 9), None)
    if r9 is None or r9.passed:
        return []
    ctx = RuleContext(before)
    gaps = passage_gaps(ctx)[:MAX_PASSAGES]
    index = build_index(obstacles(held(ctx)))
    found = []
    for k, gap in enumerate(gaps):
        for cover in _placements(gap, index, before):
            if first_only or _fills(before, cover, before_results, r9, r9.location[k], asked):
                found.append([cover])
                break
    return [*found, [c for (c,) in found]] if len(found) > 1 else found


def _fills(
    before: Layout,
    cover: AddCover,
    before_results: list[RuleResult],
    r9: RuleResult,
    where: Point,
    asked: Layout | None,
) -> bool:
    check = lambda b, a, r: check_change(b, a, r, asked)  # noqa: E731
    try:
        _, rules = validated(before, FILL_ROUND, [cover], before_results, check)
    except ActionRefused:
        return False
    after = next(r for r in rules if r.id == 9)
    near = any(hypot(p[0] - where[0], p[1] - where[1]) <= GONE_M for p in after.location)
    return (after.value or 0) < (r9.value or 0) and not near


def _placements(gap: Gap, index: Index, layout: Layout) -> Iterator[AddCover]:
    """A plug on the side away from the nearest spawn or X, one on the other side, then the whole
    narrow stretch; shapes a cover can't take are left out."""
    frame = _frame(gap)
    t0 = min(frame.along(gap.a), frame.along(gap.b)) - INTO_M
    t1 = max(frame.along(gap.a), frame.along(gap.b)) + INTO_M
    c = frame.across(gap.middle)
    away = _away(gap, frame, layout)
    for side in (away, -away):
        s0, s1 = sorted((c - side * BEHIND_M, c + side * (PLUG_M - BEHIND_M)))
        yield from _cover(frame, t0, t1, s0, s1)
    stretch = _stretch(gap, frame, index)
    if stretch is not None:
        yield from _cover(frame, *stretch)


def _frame(gap: Gap) -> _Frame:
    dx, dy = gap.b[0] - gap.a[0], gap.b[1] - gap.a[1]
    length = hypot(dx, dy)
    ux, uy = dx / length, dy / length
    square = min(abs(ux), abs(uy)) <= SQUARE
    if square:
        ux, uy = (copysign(1.0, ux), 0.0) if abs(ux) > abs(uy) else (0.0, copysign(1.0, uy))
    return _Frame((ux, uy), (-uy, ux), square)


def _away(gap: Gap, frame: _Frame, layout: Layout) -> int:
    """+1 when the side of the gap away from the nearest spawn or X lies along `n`, else -1."""
    m = layout.markers
    near = min(
        (m.spawn_a, m.spawn_b, m.objective),
        key=lambda p: hypot(p[0] - gap.middle[0], p[1] - gap.middle[1]),
    )
    return -1 if frame.across(near) > frame.across(gap.middle) else 1


def _stretch(gap: Gap, frame: _Frame, index: Index) -> tuple[float, float, float, float] | None:
    """t0, t1, s0, s1 of the floor where the gap's two sides stay under 2 m apart, 0.2 m into
    each; None past 6 m."""
    first, second = _owner(index, gap.a), _owner(index, gap.b)
    if frame.along(gap.a) > frame.along(gap.b):
        first, second = second, first
    c = frame.across(gap.middle)
    hits = [_across_at(gap.middle, frame, 0.0, index, first, second)]
    if hits[0] is None:
        return None
    s_lo = s_hi = 0.0
    for sign in (1, -1):
        for k in range(1, round(MAX_STRETCH_M / STEP_M) + 2):
            hit = _across_at(gap.middle, frame, sign * k * STEP_M, index, first, second)
            if hit is None:
                break
            hits.append(hit)
            s_lo, s_hi = min(s_lo, sign * k * STEP_M), max(s_hi, sign * k * STEP_M)
    if s_hi - s_lo > MAX_STRETCH_M + 1e-9:
        return None
    if s_hi - s_lo < PLUG_M:
        pad = (PLUG_M - (s_hi - s_lo)) / 2
        s_lo, s_hi = s_lo - pad, s_hi + pad
    t0 = min(h[0] for h in hits) - INTO_M
    t1 = max(h[1] for h in hits) + INTO_M
    return t0, t1, c + s_lo, c + s_hi


def _across_at(
    middle: Point, frame: _Frame, s: float, index: Index, first: int, second: int
) -> tuple[float, float] | None:
    """Where a line along the gap, `s` across from its middle, meets the two sides, when it meets
    them (and nothing else) less than 2 m apart."""
    start = (middle[0] + s * frame.n[0], middle[1] + s * frame.n[1])
    if _inside(index, start) is not None:
        return None
    ends = []
    for sign, owner in ((-1, first), (1, second)):
        for k in range(1, ceil(NARROW_M / MARCH_M) + 1):
            p = (
                start[0] + sign * k * MARCH_M * frame.u[0],
                start[1] + sign * k * MARCH_M * frame.u[1],
            )
            hit = _inside(index, p)
            if hit is not None:
                if hit != owner:
                    return None
                ends.append(frame.along(p))
                break
        else:
            return None
    lo, hi = sorted(ends)
    return (lo, hi) if hi - lo - MARCH_M < NARROW_M else None


def _inside(index: Index, p: Point) -> int | None:
    """The obstacle the point lies in, if any."""
    x, y = p
    for n in sorted(index.near_box((x - 0.5, y - 0.5, x + 0.5, y + 0.5))):
        item = index.items[n]
        if item.polygon is not None and point_in_polygon(x, y, item.polygon):
            return n
        if any(to_edge(x, y, e)[0] <= item.radius for e in item.edges):
            return n
    return None


def _owner(index: Index, p: Point) -> int:
    """The obstacle whose face the point lies on (the nearest face)."""
    x, y = p
    near = sorted(index.near_box((x - 0.5, y - 0.5, x + 0.5, y + 0.5)))
    face = lambda n: min(to_edge(x, y, e)[0] for e in index.items[n].edges) - index.items[n].radius  # noqa: E731
    return min(near, key=face)


def _cover(frame: _Frame, t0: float, t1: float, s0: float, s1: float) -> Iterator[AddCover]:
    """The low cover on the frame's rectangle: square to the axes on whole 0.1 m, reaching out
    along the gap and to the nearest 0.1 m across it; else turned, its corners on 0.01 m."""
    corners = [frame.at(t, s) for t, s in ((t0, s0), (t1, s0), (t1, s1), (t0, s1))]
    if frame.square:
        xs, ys = [p[0] for p in corners], [p[1] for p in corners]
        out_x, out_y = (frame.u[0] != 0), (frame.u[1] != 0)
        x0, x1 = _deci(min(xs), max(xs), out_x)
        y0, y1 = _deci(min(ys), max(ys), out_y)
        points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        points = [(round(x, 2), round(y, 2)) for x, y in corners]
    try:
        yield AddCover(action="add_cover", points=points, height="low")
    except ValueError:  # a side under 0.5 m or over 6 m
        return


def _deci(lo: float, hi: float, outward: bool) -> tuple[float, float]:
    """The two ends on whole 0.1 m: outward, or each to the nearest."""
    if outward:
        a, b = floor(lo * 10 + 1e-6), ceil(hi * 10 - 1e-6)
    else:
        a, b = round(lo * 10), round(hi * 10)
    return a / 10, b / 10
