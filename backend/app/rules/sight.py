"""Line of sight, exact against the layout's geometry (no grid involved).

A sight line is the straight segment between two points in metres. It is blocked by
- a wall: the wall's centre line thickened to 0.4 m (round ends, the same shape the grid uses);
- a full cover: its polygon, the border included, and a point standing inside it is walled in;
and it passes over low cover. Touching counts as blocked (a line grazing a wall's surface or a
cover's corner is blocked), so nothing hides in a rounding error; a line that clears a surface by
any real margin is free. The edge of the map blocks nothing: sight lines may leave `size_m`.

Eye height is ignored: low is ~1 m and full ~3 m, so one flat test per height class is enough.

Markers: `Sight.from_layout` snaps a start or end point that stands in a blocked cell (a marker
drawn on a wall edge or inside a cover) to the same free cell centre the walking code uses
(`Grid.standing_point`), so "sees" and "walks to" talk about the same spot; a point with no free
cell near it sees nothing and is seen by nothing. `Sight.exact` skips this and tests the raw points.
"""

import numpy as np

from app.layout import Layout
from app.rules.grid import WALL_THICKNESS_M, Grid, point_in_polygon

Point = tuple[float, float]


class Sight:
    """The sight blockers of one layout. Build it with `Sight.from_layout`."""

    def __init__(
        self,
        walls: list[tuple[Point, Point]],
        full_covers: list[list[Point]],
        wall_radius: float = WALL_THICKNESS_M / 2,
        grid: Grid | None = None,
    ):
        self.full_covers = full_covers
        self.grid = grid  # when set, points in blocked cells are snapped (see the docstring)
        # every blocking segment with its radius: walls are thick, cover borders are lines
        self._segments = [(a, b, wall_radius) for a, b in walls]
        for poly in full_covers:
            self._segments += [(a, poly[i - 1], 0.0) for i, a in enumerate(poly)]

    @classmethod
    def from_layout(cls, layout: Layout, grid: Grid | None = None) -> Sight:
        """Sight with markers snapped like the walking code does (builds the grid if not given)."""
        return cls._build(layout, grid or Grid.from_layout(layout))

    @classmethod
    def exact(cls, layout: Layout) -> Sight:
        """Sight on the raw points, no snapping."""
        return cls._build(layout, None)

    @classmethod
    def _build(cls, layout: Layout, grid: Grid | None) -> Sight:
        return cls(
            [(w.a, w.b) for w in layout.walls],
            [c.points for c in layout.covers if c.height == "full"],
            grid=grid,
        )

    def _stand(self, point: Point) -> Point | None:
        return point if self.grid is None else self.grid.standing_point(point)

    def visible(self, a: Point, b: Point) -> bool:
        """Can a and b see each other?"""
        a, b = self._stand(a), self._stand(b)
        if a is None or b is None:
            return False
        return bool(self._visible_from(a, np.array([b]))[0])

    def visible_from(self, origin: Point, targets: np.ndarray) -> np.ndarray:
        """(n,) bool: which of the (n, 2) target points the origin can see. Origin and targets are
        snapped exactly like `visible` does (only points in blocked cells move)."""
        targets = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        origin = self._stand(origin)
        if origin is None:
            return np.zeros(len(targets), bool)
        if self.grid is None:
            return self._visible_from(origin, targets)
        targets, placed = self.grid.standing_points(targets)
        seen = np.zeros(len(targets), bool)
        seen[placed] = self._visible_from(origin, targets[placed])
        return seen

    def _visible_from(self, origin: Point, targets: np.ndarray) -> np.ndarray:
        targets = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        tx, ty = targets[:, 0], targets[:, 1]
        blocked = np.zeros(len(targets), bool)
        for poly in self.full_covers:
            blocked |= point_in_polygon(tx, ty, poly)
            if point_in_polygon(np.array(origin[0]), np.array(origin[1]), poly):
                blocked[:] = True
        for c, d, radius in self._segments:
            todo = ~blocked
            if not todo.any():
                break
            blocked[todo] |= _sight_hits(origin, tx[todo], ty[todo], c, d, radius)
        return ~blocked

    def visible_cells(self, origin: Point, grid: Grid | None = None) -> np.ndarray:
        """(rows, cols) bool: grid cells whose centre the origin can see. The origin is snapped; the
        cell centres are used as they are (a centre inside a wall or full cover is never seen)."""
        grid = grid or self.grid
        if grid is None:
            raise ValueError("visible_cells needs a grid")
        origin = self._stand(origin)
        if origin is None:
            return np.zeros(grid.shape, bool)
        return self._visible_from(origin, grid.centres.reshape(-1, 2)).reshape(grid.shape)


def _sight_hits(a: Point, tx, ty, c: Point, d: Point, radius: float) -> np.ndarray:
    """Does segment a-(tx, ty) come within `radius` of segment c-d (touching counts)?"""
    # Closed segment intersection: bounding boxes overlap and each segment straddles the other.
    o1 = _side(a, c, d)  # scalar: which side of c-d the origin is on
    o2 = _side_many(tx, ty, c, d)
    o3 = (tx - a[0]) * (c[1] - a[1]) - (ty - a[1]) * (c[0] - a[0])
    o4 = (tx - a[0]) * (d[1] - a[1]) - (ty - a[1]) * (d[0] - a[0])
    boxes = (
        (np.maximum(a[0], tx) >= min(c[0], d[0]))
        & (np.minimum(a[0], tx) <= max(c[0], d[0]))
        & (np.maximum(a[1], ty) >= min(c[1], d[1]))
        & (np.minimum(a[1], ty) <= max(c[1], d[1]))
    )
    hit = boxes & (o1 * o2 <= 0) & (o3 * o4 <= 0)
    if radius <= 0:
        return hit
    near = np.minimum(_point_segment(a[0], a[1], c, d), _point_segment(tx, ty, c, d))
    near = np.minimum(near, _point_to_many(c, a, tx, ty))
    near = np.minimum(near, _point_to_many(d, a, tx, ty))
    return hit | (near <= radius)


def _side(p: Point, c: Point, d: Point) -> float:
    return (d[0] - c[0]) * (p[1] - c[1]) - (d[1] - c[1]) * (p[0] - c[0])


def _side_many(px, py, c: Point, d: Point):
    return (d[0] - c[0]) * (py - c[1]) - (d[1] - c[1]) * (px - c[0])


def _point_segment(px, py, c: Point, d: Point):
    """Distance from point(s) to the fixed segment c-d."""
    dx, dy = d[0] - c[0], d[1] - c[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else np.clip(((px - c[0]) * dx + (py - c[1]) * dy) / length2, 0, 1)
    return np.hypot(px - (c[0] + t * dx), py - (c[1] + t * dy))


def _point_to_many(p: Point, a: Point, tx, ty):
    """Distance from the fixed point p to each segment a-(tx, ty)."""
    dx, dy = tx - a[0], ty - a[1]
    length2 = dx * dx + dy * dy
    safe = np.where(length2 == 0, 1.0, length2)
    t = np.where(length2 == 0, 0.0, np.clip(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / safe, 0, 1))
    return np.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))
