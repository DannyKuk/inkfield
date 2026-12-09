"""How far a fix's new wall or cover runs into a cover; a new wall is trimmed or cut at one."""

import heapq
import math

from pydantic import ValidationError

from app.fixes.actions import ActionRefused, AddWall, FixAction, covers_after
from app.fixes.config import load_config
from app.layout import Layout, Point
from app.rules.grid import WALL_THICKNESS_M

TOUCH_M: float = load_config()["validation"]["touch_m"]
_HALF = WALL_THICKNESS_M / 2
_PRECISION_M = 0.0005  # of the circle's radius
_EPS = 1e-6
_EDGE_M = 0.01  # an end this close to a cover's edge counts as on it, not inside


def _inside(p: Point, pts: list[Point]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(pts, [*pts[1:], pts[0]], strict=True):
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2, 0), 1)
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _depth(p: Point, pts: list[Point]) -> float:
    """Distance to the outline, negative outside."""
    edge = min(_to_segment(p, pts[i - 1], pts[i]) for i in range(len(pts)))
    return edge if _inside(p, pts) else -edge


def _within(p: Point, cover: list[Point]) -> bool:
    """Strictly inside the cover: a point on its edge is not, whichever side the edge is on."""
    return _inside(p, cover) and _depth(p, cover) > _EDGE_M


def strip(a: Point, b: Point) -> list[Point]:
    """A wall's 0.4 m body between its end points, without the rounded ends past them."""
    length = math.dist(a, b)
    nx, ny = (b[1] - a[1]) / length * _HALF, (a[0] - b[0]) / length * _HALF
    return [
        (a[0] + nx, a[1] + ny),
        (b[0] + nx, b[1] + ny),
        (b[0] - nx, b[1] - ny),
        (a[0] - nx, a[1] - ny),
    ]


def _deepest(
    one: list[Point], two: list[Point], precision: float, over: float | None = None
) -> float:
    """The largest circle's radius inside both outlines, within `precision`; once it is known to
    pass `over` or not, a bound that tells which. Under 0 when they don't overlap.

    Branch and bound over squares: the smaller depth changes by at most the distance moved."""
    x0 = max(min(p[0] for p in one), min(p[0] for p in two))
    y0 = max(min(p[1] for p in one), min(p[1] for p in two))
    x1 = min(max(p[0] for p in one), max(p[0] for p in two))
    y1 = min(max(p[1] for p in one), max(p[1] for p in two))
    width, height = x1 - x0, y1 - y0
    if min(width, height) <= _EPS:
        return 0.0

    def depth(x: float, y: float) -> float:
        return min(_depth((x, y), one), _depth((x, y), two))

    size = max(min(width, height), max(width, height) / 32)  # a thin sliver needs few squares
    best = depth(x0 + width / 2, y0 + height / 2)
    heap: list[tuple[float, float, float, float]] = []

    def push(x: float, y: float, half: float) -> None:
        nonlocal best
        d = depth(x, y)
        best = max(best, d)
        heapq.heappush(heap, (-(d + half * math.sqrt(2)), x, y, half))

    for i in range(math.ceil(width / size)):
        for j in range(math.ceil(height / size)):
            push(x0 + (i + 0.5) * size, y0 + (j + 0.5) * size, size / 2)
    while heap and (over is None or best <= over):
        bound, x, y, half = heapq.heappop(heap)
        if -bound - best <= precision or (over is not None and -bound <= over):
            break  # found to within `precision`, or it can't pass `over`
        h = half / 2
        for dx, dy in ((-h, -h), (h, -h), (-h, h), (h, h)):
            push(x + dx, y + dy, h)
    return best


def thickness(one: list[Point], two: list[Point]) -> float:
    """How thick the part two outlines share is, to 5 mm: twice the largest circle inside both."""
    return 2 * max(_deepest(one, two, 0.0025), 0.0)


def over_touch(one: list[Point], two: list[Point]) -> bool:
    """Do the outlines share a part thicker than the touch allowed?"""
    return _deepest(one, two, _PRECISION_M, TOUCH_M / 2 + _EPS) > TOUCH_M / 2 + _EPS


def wall_over_touch(a: Point, b: Point, cover: list[Point]) -> bool:
    return math.dist(a, b) > _EPS and over_touch(strip(a, b), cover)


def how_wall_meets(a: Point, b: Point, cover: list[Point]) -> str:
    """'inside' (both ends in the cover), 'end' (one end in it) or 'through'."""
    ins = _inside(a, cover) + _inside(b, cover)
    return ("through", "end", "inside")[ins]


def _back_to_edge(keep: Point, end: Point, cover: list[Point]) -> Point:
    """The end moved back along the wall to the last point where it crosses the cover's edge."""
    dx, dy = end[0] - keep[0], end[1] - keep[1]
    best = None
    for (px, py), (qx, qy) in zip(cover, [*cover[1:], cover[0]], strict=True):
        ex, ey = qx - px, qy - py
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = ((px - keep[0]) * ey - (py - keep[1]) * ex) / den
        s = ((px - keep[0]) * dy - (py - keep[1]) * dx) / den
        if 0 <= t <= 1 and 0 <= s <= 1 and (best is None or t > best):
            best = t
    if best is None:
        return end
    return (round(keep[0] + best * dx, 2), round(keep[1] + best * dy, 2))


def _inside_spans(a: Point, b: Point, cover: list[Point]) -> list[tuple[float, float]]:
    """The stretches (as 0 to 1 along a to b) where the wall's centre line is inside the cover."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    cuts = {0.0, 1.0}
    for (px, py), (qx, qy) in zip(cover, [*cover[1:], cover[0]], strict=True):
        ex, ey = qx - px, qy - py
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = ((px - a[0]) * ey - (py - a[1]) * ex) / den
        s = ((px - a[0]) * dy - (py - a[1]) * dx) / den
        if 0 <= t <= 1 and 0 <= s <= 1:
            cuts.add(t)
    ts = sorted(cuts)
    return [
        (t0, t1)
        for t0, t1 in zip(ts, ts[1:], strict=False)
        if _within((a[0] + dx * (t0 + t1) / 2, a[1] + dy * (t0 + t1) / 2), cover)
    ]


def _longest_piece(a: Point, b: Point, spans: list[tuple[float, float]]) -> tuple[Point, Point]:
    """The longest part of the wall left once the spans are cut out, cut ends rounded to the cm."""
    pieces: list[tuple[float, float]] = []
    start = 0.0
    for t0, t1 in sorted(spans):
        if t0 > start + _EPS:
            pieces.append((start, t0))
        start = max(start, t1)
    if start < 1 - _EPS:
        pieces.append((start, 1.0))
    t0, t1 = max(pieces, key=lambda p: round(p[1] - p[0], 9), default=(0.0, 1.0))

    def at(t: float) -> Point:
        if t <= 0:
            return a
        if t >= 1:
            return b
        return (round(a[0] + t * (b[0] - a[0]), 2), round(a[1] + t * (b[1] - a[1]), 2))

    return at(t0), at(t1)


def _cut(a: Point, b: Point, covers: list[list[Point]]) -> tuple[Point, Point]:
    """The wall cut at the covers it runs through, the longest piece kept; the same piece (the one
    nearer the lower end point on a tie) whichever way the wall is drawn."""
    flip = b < a
    p, q = (b, a) if flip else (a, b)
    spans = [
        span
        for cover in covers
        if not _within(p, cover) and not _within(q, cover) and wall_over_touch(p, q, cover)
        for span in _inside_spans(p, q, cover)
    ]
    if spans:
        p, q = _longest_piece(p, q, spans)
    return (q, p) if flip else (p, q)


def _trim(i: int, act: AddWall, covers: list[list[Point]]) -> AddWall:
    a, b = act.a, act.b
    for _ in range(len(covers)):
        moved = False
        for cover in covers:
            in_a, in_b = _inside(a, cover), _inside(b, cover)
            if in_a == in_b or not wall_over_touch(a, b, cover):
                continue
            a, b = (a, _back_to_edge(a, b, cover)) if in_b else (_back_to_edge(b, a, cover), b)
            moved = True
        if not moved:
            break
    a, b = _cut(a, b, covers)
    if (a, b) == (act.a, act.b):
        return act
    try:
        return AddWall(action="add_wall", a=a, b=b)
    except ValidationError as err:
        raise ActionRefused(
            f"action {i}: ended at the cover's edge, the new wall is {math.dist(a, b):.2f} m; "
            f"{err.errors()[0]['msg'].removeprefix('Value error, ')}",
            "short_wall",
            "ended at a cover's edge, the wall would be too short",
        ) from err


def trim_new_walls(layout: Layout, actions: list[FixAction]) -> list[FixAction]:
    """The proposal with each new wall's end that runs past the touch into a cover moved back to
    the cover's edge, and a wall through a cover cut there keeping the longer piece, on the covers
    after the fix; ActionRefused if one gets too short."""
    if not any(isinstance(act, AddWall) for act in actions):
        return actions
    covers = covers_after(layout, actions)
    if covers is None:
        return actions  # the round check refuses it
    return [
        _trim(i, act, covers) if isinstance(act, AddWall) else act for i, act in enumerate(actions)
    ]
