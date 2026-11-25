"""Rule 9: passages wide enough (every gap between obstacles is at least the minimum, or closed)."""

from dataclasses import dataclass

import numpy as np

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.grid import WALL_THICKNESS_M, point_in_polygon

NAME = "Passages wide enough"
UNIT = "narrow gaps"
Point = tuple[float, float]


@dataclass(frozen=True)
class Obstacle:
    """Edges (n, 4) of a wall's centre line or a cover's outline, thickened by `radius`."""

    edges: np.ndarray
    radius: float
    polygon: list[Point] | None
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 of the edges


@dataclass(frozen=True)
class Gap:
    width: float
    a: Point
    b: Point

    @property
    def middle(self) -> Point:
        return round((self.a[0] + self.b[0]) / 2, 1), round((self.a[1] + self.b[1]) / 2, 1)


@rule(9)
def passage_width(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    # Widths are rounded to 0.1 m first so the shown numbers always match the verdict.
    narrow = sorted(
        (g for g in find_gaps(ctx, min_m) if shut_m <= round(g.width, 1) < min_m),
        key=lambda g: g.width,
    )
    where = [g.middle for g in narrow]
    if not narrow:
        text = f"Every passage is at least {min_m:.1f} m wide, or closed."
        return RuleResult(9, NAME, cfg["type"], True, 0.0, 0.0, UNIT, text, where)
    first = narrow[0]
    if len(narrow) == 1:
        text = f"A passage near ({where[0][0]}, {where[0][1]}) is only {first.width:.1f} m wide; "
    else:
        text = (
            f"{len(narrow)} passages are narrower than {min_m:.1f} m; the narrowest, "
            f"near ({where[0][0]}, {where[0][1]}), is only {first.width:.1f} m wide; "
        )
    text += f"widen it to at least {min_m:.1f} m or close it with a wall."
    return RuleResult(9, NAME, cfg["type"], False, float(len(narrow)), 0.0, UNIT, text, where)


def find_gaps(ctx: RuleContext, within_m: float) -> list[Gap]:
    """Open gaps under `within_m` between pairs of obstacles, measured on the exact geometry."""
    items = obstacles(ctx)
    gaps = []
    for i, first in enumerate(items):
        for j in range(i + 1, len(items)):
            second = items[j]
            reach = within_m + first.radius + second.radius
            if _box_gap(first.box, second.box) >= reach:
                continue
            gap = _gap_between(first, second)
            if gap is None or gap.width >= within_m:
                continue
            others = [o for k, o in enumerate(items) if k not in (i, j)]
            if not _filled(gap, others) and not any(_same(gap, seen) for seen in gaps):
                gaps.append(gap)
    return gaps


def _same(a: Gap, b: Gap) -> bool:
    """One door can sit between several wall pieces: count it once."""
    return abs(a.width - b.width) < 0.1 and np.hypot(a.a[0] - b.a[0], a.a[1] - b.a[1]) < 0.3


def obstacles(ctx: RuleContext) -> list[Obstacle]:
    items = []
    for wall in ctx.layout.walls:
        edges = np.array([[*wall.a, *wall.b]], dtype=np.float64)
        items.append(_obstacle(edges, WALL_THICKNESS_M / 2, None))
    for cover in ctx.layout.covers:
        pts = cover.points
        edges = np.array([[*pts[k - 1], *p] for k, p in enumerate(pts)], dtype=np.float64)
        items.append(_obstacle(edges, 0.0, list(pts)))
    return items


def _obstacle(edges: np.ndarray, radius: float, polygon: list[Point] | None) -> Obstacle:
    xs, ys = edges[:, [0, 2]], edges[:, [1, 3]]
    box = (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))
    return Obstacle(edges, radius, polygon, box)


def _box_gap(a: tuple, b: tuple) -> float:
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return float(np.hypot(dx, dy))


def _gap_between(first: Obstacle, second: Obstacle) -> Gap | None:
    """The narrowest open gap between two obstacles; None when they touch or overlap."""
    if _overlap(first, second):
        return None
    dist, p, q = _closest(first.edges, second.edges)
    width = dist - first.radius - second.radius
    if width <= 0:
        return None
    unit = (q - p) / dist
    a, b = p + unit * first.radius, q - unit * second.radius
    return Gap(width, (float(a[0]), float(a[1])), (float(b[0]), float(b[1])))


def _overlap(first: Obstacle, second: Obstacle) -> bool:
    if _crossing(first.edges, second.edges):
        return True
    for one, other in ((first, second), (second, first)):
        if other.polygon is not None:
            for x, y in one.edges[:, :2]:
                if bool(point_in_polygon(np.float64(x), np.float64(y), other.polygon)):
                    return True
    return False


def _crossing(a: np.ndarray, b: np.ndarray) -> bool:
    """Do any edge of `a` and any edge of `b` cross each other?"""
    a0, a1, b0, b1 = a[:, None, :2], a[:, None, 2:], b[None, :, :2], b[None, :, 2:]

    def side(p, q, r):
        return (q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (
            r[..., 0] - p[..., 0]
        )

    d1, d2 = side(b0, b1, a0), side(b0, b1, a1)
    d3, d4 = side(a0, a1, b0), side(a0, a1, b1)
    return bool(np.any((d1 * d2 < 0) & (d3 * d4 < 0)))


def _to_edges(points: np.ndarray, edges: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Distance and nearest point from each of k points to each of m edges: (k, m), (k, m, 2)."""
    start, step = edges[:, :2], edges[:, 2:] - edges[:, :2]
    length2 = (step**2).sum(axis=1)
    rel = points[:, None, :] - start[None]
    t = np.clip((rel * step[None]).sum(axis=2) / np.where(length2 == 0, 1.0, length2), 0.0, 1.0)
    foot = start[None] + t[..., None] * step[None]
    return np.hypot(*(points[:, None, :] - foot).transpose(2, 0, 1)), foot


def _closest(a: np.ndarray, b: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
    """Shortest distance between two edge sets that don't cross, and the nearest point on each."""
    ends_a, ends_b = np.concatenate([a[:, :2], a[:, 2:]]), np.concatenate([b[:, :2], b[:, 2:]])
    d_ab, foot_b = _to_edges(ends_a, b)
    d_ba, foot_a = _to_edges(ends_b, a)
    i = np.unravel_index(int(np.argmin(d_ab)), d_ab.shape)
    j = np.unravel_index(int(np.argmin(d_ba)), d_ba.shape)
    if d_ab[i] <= d_ba[j]:
        return float(d_ab[i]), ends_a[i[0]], foot_b[i]
    return float(d_ba[j]), foot_a[j], ends_b[j[0]]


def _filled(gap: Gap, others: list[Obstacle]) -> bool:
    """Is the line across the gap cut by a third obstacle (a jog in a wall, a cover in the way)?"""
    line = np.array([[*gap.a, *gap.b]])
    mid = ((gap.a[0] + gap.b[0]) / 2, (gap.a[1] + gap.b[1]) / 2)
    lo = (min(gap.a[0], gap.b[0]), min(gap.a[1], gap.b[1]))
    hi = (max(gap.a[0], gap.b[0]), max(gap.a[1], gap.b[1]))
    for other in others:
        if _box_gap((*lo, *hi), other.box) > other.radius:
            continue
        if other.polygon is not None and bool(
            point_in_polygon(np.float64(mid[0]), np.float64(mid[1]), other.polygon)
        ):
            return True
        if _crossing(line, other.edges):
            return True
        if _closest(line, other.edges)[0] <= other.radius:
            return True
    return False
