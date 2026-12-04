"""The 0.5 m walk grid every rule reads: a cell is blocked by any overlap with a wall or cover."""

from dataclasses import dataclass
from functools import cached_property
from math import ceil, floor

import numpy as np
from scipy.sparse import csr_matrix

from app.layout import Layout

CELL_M = 0.5
WALL_THICKNESS_M = 0.4
STRAIGHT_DEG = 20.0  # pieces end to end that turn less than this are one straight run
TIE_M = 1e-6  # joint ends this close in distance or reach tie: rounding
# a capsule blocks a cell only when it comes this much nearer than its radius, so float noise on
# a cell line never adds or drops a row
EDGE_TOLERANCE_M = 1e-9

_DIAGONAL = 2**0.5
# (d_row, d_col, cost factor): the 8 moves
_MOVES = [(0, 1, 1.0), (0, -1, 1.0), (1, 0, 1.0), (-1, 0, 1.0)] + [
    (dr, dc, _DIAGONAL) for dr in (-1, 1) for dc in (-1, 1)
]


def grid_shape(size_m: tuple[float, float], cell_m: float) -> tuple[int, int]:
    """(rows, cols) of a grid of `cell_m` cells over a sheet of `size_m` (width, depth)."""
    return max(1, ceil(size_m[1] / cell_m)), max(1, ceil(size_m[0] / cell_m))


@dataclass(frozen=True, eq=False)
class Grid:
    """Which cells can be walked on. Build it with `Grid.from_layout`."""

    size_m: tuple[float, float]
    cell_m: float
    blocked: np.ndarray  # (rows, cols) bool, True = cannot walk here

    @classmethod
    def from_layout(cls, layout: Layout, cell_m: float = CELL_M) -> Grid:
        width, depth = layout.size_m
        blocked = np.zeros(grid_shape(layout.size_m, cell_m), bool)
        mark_walls(blocked, cell_m, [(w.a, w.b) for w in layout.walls])
        for cover in layout.covers:  # low and full both block movement
            _mark_polygon(blocked, cell_m, cover.points)
        return cls((width, depth), cell_m, blocked)

    @property
    def shape(self) -> tuple[int, int]:
        return self.blocked.shape

    @property
    def walkable(self) -> np.ndarray:
        return ~self.blocked

    def with_blocked(self, extra: np.ndarray) -> Grid:
        """A copy with more cells blocked (for example to look for a second route)."""
        return Grid(self.size_m, self.cell_m, self.blocked | extra)

    def cell_of(self, point: tuple[float, float]) -> tuple[int, int]:
        """(row, col) of the cell holding a point; points outside are clamped to the edge. A point
        on a cell line, give or take float noise, is in the cell past it."""
        rows, cols = self.shape
        row = min(max(floor((point[1] + EDGE_TOLERANCE_M) / self.cell_m), 0), rows - 1)
        col = min(max(floor((point[0] + EDGE_TOLERANCE_M) / self.cell_m), 0), cols - 1)
        return row, col

    def centre_of(self, cell: tuple[int, int]) -> tuple[float, float]:
        """(x, y) in metres of a cell's centre."""
        return (cell[1] + 0.5) * self.cell_m, (cell[0] + 0.5) * self.cell_m

    @cached_property
    def centres(self) -> np.ndarray:
        """(rows, cols, 2) float64: x, y of every cell centre."""
        rows, cols = self.shape
        ys, xs = np.mgrid[0:rows, 0:cols]
        return np.stack([(xs + 0.5) * self.cell_m, (ys + 0.5) * self.cell_m], axis=-1)

    def nearest_walkable(
        self, point: tuple[float, float], max_dist_m: float = 1.5
    ) -> tuple[int, int] | None:
        """The cell to stand in for a point: its own cell if free, else the free cell whose centre
        is nearest within max_dist_m (a marker drawn on a wall edge still counts), else None."""
        row, col = self.cell_of(point)
        if not self.blocked[row, col]:
            return row, col
        reach = ceil(max_dist_m / self.cell_m)
        r0, c0 = max(row - reach, 0), max(col - reach, 0)
        window = self.blocked[r0 : row + reach + 1, c0 : col + reach + 1]
        rr, cc = np.nonzero(~window)
        if rr.size == 0:
            return None
        centres = self.centres[r0 + rr, c0 + cc]
        dist = np.hypot(centres[:, 0] - point[0], centres[:, 1] - point[1])
        # centres as near as each other give or take float noise: the first one, not the rounding
        best = int(np.flatnonzero(dist <= dist.min() + EDGE_TOLERANCE_M)[0])
        if dist[best] > max_dist_m + EDGE_TOLERANCE_M:  # at the limit within noise still counts
            return None
        return r0 + int(rr[best]), c0 + int(cc[best])

    def standing_point(
        self, point: tuple[float, float], max_dist_m: float = 1.5
    ) -> tuple[float, float] | None:
        """Where something at `point` stands: the point itself if its cell is free, else the centre
        of `nearest_walkable`, else None. Sight and walking both use this for markers."""
        if not self.blocked[self.cell_of(point)]:
            return point
        cell = self.nearest_walkable(point, max_dist_m)
        return None if cell is None else self.centre_of(cell)

    def standing_points(
        self, points: np.ndarray, max_dist_m: float = 1.5
    ) -> tuple[np.ndarray, np.ndarray]:
        """`standing_point` for an (n, 2) array: (points, placed). Points in free cells come back
        unchanged; `placed` is False where no free cell is near enough (that row stays as given)."""
        points = np.array(points, dtype=np.float64).reshape(-1, 2)
        rows, cols = self.shape
        index = np.floor((points + EDGE_TOLERANCE_M) / self.cell_m).astype(int)
        row, col = np.clip(index[:, 1], 0, rows - 1), np.clip(index[:, 0], 0, cols - 1)
        placed = np.ones(len(points), bool)
        for i in np.nonzero(self.blocked[row, col])[0]:
            stand = self.standing_point((points[i, 0], points[i, 1]), max_dist_m)
            if stand is None:
                placed[i] = False
            else:
                points[i] = stand
        return points, placed

    @cached_property
    def walk_graph(self) -> csr_matrix:
        """Move graph over the flattened cells (index = row * cols + col), weights in metres."""
        rows, cols = self.shape
        padded = np.pad(self.walkable, 1)

        def shifted(dr: int, dc: int) -> np.ndarray:
            return padded[1 + dr : 1 + dr + rows, 1 + dc : 1 + dc + cols]

        index = np.arange(rows * cols).reshape(rows, cols)
        free = self.walkable
        src, dst, cost = [], [], []
        for dr, dc, factor in _MOVES:
            ok = free & shifted(dr, dc)
            if dr and dc:  # no corner cutting: both cells the diagonal passes between are free
                ok &= shifted(dr, 0) & shifted(0, dc)
            src.append(index[ok])
            dst.append(index[ok] + dr * cols + dc)
            cost.append(np.full(int(ok.sum()), factor * self.cell_m))
        n = rows * cols
        return csr_matrix(
            (np.concatenate(cost), (np.concatenate(src), np.concatenate(dst))), shape=(n, n)
        )


def onward(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(ends, ends), a ends then b ends: two walls that meet end to end and run straight on."""
    n = len(a)
    d = b - a
    unit = d / np.maximum(np.hypot(*d.T), 1e-12)[:, None]
    ends, outward = np.concatenate([a, b]), np.concatenate([-unit, unit])
    apart = np.hypot(*(ends[:, None, :] - ends[None]).transpose(2, 0, 1))
    straight = -(outward @ outward.T) >= np.cos(np.radians(STRAIGHT_DEG))
    owner = np.tile(np.arange(n), 2)
    return straight & (apart <= WALL_THICKNESS_M) & (owner[:, None] != owner[None])


def mark_walls(blocked: np.ndarray, cell_m: float, walls: list) -> None:
    """Block each wall's cells and the gap at each joint, which is wall as drawn whole. A joint's
    two ends are each other's nearest straight-on end, so a stroke ending beside a joint (a cut
    in another wall) is not joined across to it."""
    for a, b in walls:
        _mark_capsule(blocked, cell_m, a, b, WALL_THICKNESS_M / 2)
    if len(walls) < 2:
        return
    a, b = (np.array([w[k] for w in walls], float) for k in (0, 1))
    ends = np.concatenate([a, b])
    apart = np.hypot(*(ends[:, None, :] - ends[None]).transpose(2, 0, 1))
    apart = np.where(onward(a, b), apart, np.inf)
    first = apart <= apart.min(axis=1, keepdims=True) + TIE_M  # ties fill every tied pair
    for k, f in zip(*np.nonzero(np.triu(first & first.T & np.isfinite(apart))), strict=True):
        if (ends[k] != ends[f]).any():
            _mark_capsule(blocked, cell_m, tuple(ends[k]), tuple(ends[f]), WALL_THICKNESS_M / 2)


def first_cell(v: float, cell_m: float) -> int:
    """The first cell a window from `v` takes in; a cell line within float noise counts as hit."""
    return floor((v + EDGE_TOLERANCE_M) / cell_m)


def end_cell(v: float, cell_m: float) -> int:
    """One past the last cell a window up to `v` takes in, by the same reading."""
    return ceil((v - EDGE_TOLERANCE_M) / cell_m)


def _window(
    blocked: np.ndarray, cell_m: float, lo: tuple[float, float], hi: tuple[float, float]
) -> tuple[int, int, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """Rows and columns a bounding box touches: (row0, col0) and the x0, y0, x1, y1 of each cell."""
    span = _window_rows(blocked, cell_m, lo, hi)
    if span is None:
        return None
    row0, row1, col0, col1 = span
    ys, xs = np.mgrid[row0 : row1 + 1, col0 : col1 + 1]
    return row0, col0, xs * cell_m, ys * cell_m, (xs + 1) * cell_m, (ys + 1) * cell_m


def _window_rows(
    blocked: np.ndarray, cell_m: float, lo: tuple[float, float], hi: tuple[float, float]
) -> tuple[int, int, int, int] | None:
    """First and last row and column a bounding box touches, or None when it misses the grid."""
    rows, cols = blocked.shape
    col0, col1 = max(floor(lo[0] / cell_m), 0), min(floor(hi[0] / cell_m), cols - 1)
    row0, row1 = max(floor(lo[1] / cell_m), 0), min(floor(hi[1] / cell_m), rows - 1)
    if col0 > col1 or row0 > row1:
        return None
    return row0, row1, col0, col1


def _mark_capsule(
    blocked: np.ndarray,
    cell_m: float,
    a: tuple[float, float],
    b: tuple[float, float],
    radius: float,
) -> None:
    """Block every cell the segment passes within `radius` (less the tolerance) of, testing only
    cells in its band."""
    window = _window_rows(
        blocked,
        cell_m,
        (min(a[0], b[0]) - radius, min(a[1], b[1]) - radius),
        (max(a[0], b[0]) + radius, max(a[1], b[1]) + radius),
    )
    if window is None:
        return
    row0, row1, col0, col1 = window
    rows = np.arange(row0, row1 + 1)
    # per row, the part of the segment within `radius` of the row; a cell is only a candidate
    # when its columns reach that part's x range; a cell of slack in y and in x keeps the band a
    # superset, so a wall tilted by a few ulps on a band edge loses no cell to rounding
    lo_y, hi_y = rows * cell_m - radius - cell_m, (rows + 1) * cell_m + radius + cell_m
    dy = b[1] - a[1]
    if dy == 0:
        t_lo, t_hi = np.zeros(len(rows)), np.ones(len(rows))
        keep = (lo_y <= a[1]) & (a[1] <= hi_y)
    else:
        with np.errstate(over="ignore"):  # a tilt of a few ulps divides to a huge t, clipped below
            t1, t2 = (lo_y - a[1]) / dy, (hi_y - a[1]) / dy
        t_lo, t_hi = np.maximum(np.minimum(t1, t2), 0.0), np.minimum(np.maximum(t1, t2), 1.0)
        keep = t_lo <= t_hi
    x_lo = a[0] + (b[0] - a[0]) * t_lo
    x_hi = a[0] + (b[0] - a[0]) * t_hi
    first = np.maximum(np.floor((np.minimum(x_lo, x_hi) - radius) / cell_m).astype(int) - 1, col0)
    last = np.minimum(np.floor((np.maximum(x_lo, x_hi) + radius) / cell_m).astype(int) + 1, col1)
    keep &= first <= last
    rows, first, last = rows[keep], first[keep], last[keep]
    if rows.size == 0:
        return
    count = last - first + 1
    row = np.repeat(rows, count)
    col = (
        np.arange(count.sum())
        - np.repeat(np.cumsum(count) - count, count)
        + np.repeat(first, count)
    )
    x0, y0 = col * cell_m, row * cell_m
    distance = _segment_box_distance(a, b, x0, y0, (col + 1) * cell_m, (row + 1) * cell_m)
    hit = distance < radius - EDGE_TOLERANCE_M
    blocked[row[hit], col[hit]] = True


def _mark_polygon(blocked: np.ndarray, cell_m: float, points: list[tuple[float, float]]) -> None:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    span = _window_rows(blocked, cell_m, (min(xs), min(ys)), (max(xs), max(ys)))
    if span is None:
        return
    row0, row1, col0, col1 = span
    # per row, only the columns the polygon's part in that row reaches (a cell of slack each way):
    # a long thin slanted cover's box is mostly empty
    rows = np.arange(row0, row1 + 1)
    lo_y, hi_y = rows * cell_m - cell_m, (rows + 1) * cell_m + cell_m
    x_lo, x_hi = np.full(len(rows), np.inf), np.full(len(rows), -np.inf)
    for i, a in enumerate(points):
        b = points[i - 1]
        dy = b[1] - a[1]
        if dy == 0:
            t_lo, t_hi = np.zeros(len(rows)), np.ones(len(rows))
            keep = (lo_y <= a[1]) & (a[1] <= hi_y)
        else:
            t1, t2 = (lo_y - a[1]) / dy, (hi_y - a[1]) / dy
            t_lo, t_hi = np.maximum(np.minimum(t1, t2), 0.0), np.minimum(np.maximum(t1, t2), 1.0)
            keep = t_lo <= t_hi
        ends = (a[0] + (b[0] - a[0]) * t_lo, a[0] + (b[0] - a[0]) * t_hi)
        x_lo = np.where(keep, np.minimum(x_lo, np.minimum(*ends)), x_lo)
        x_hi = np.where(keep, np.maximum(x_hi, np.maximum(*ends)), x_hi)
    keep = x_lo <= x_hi
    first = np.maximum(np.floor(np.where(keep, x_lo, 0) / cell_m).astype(int) - 1, col0)
    last = np.minimum(np.floor(np.where(keep, x_hi, 0) / cell_m).astype(int) + 1, col1)
    keep &= first <= last
    rows, first, last = rows[keep], first[keep], last[keep]
    if rows.size == 0:
        return
    count = last - first + 1
    row = np.repeat(rows, count)
    col = (
        np.arange(count.sum())
        - np.repeat(np.cumsum(count) - count, count)
        + np.repeat(first, count)
    )
    x0, y0, x1, y1 = col * cell_m, row * cell_m, (col + 1) * cell_m, (row + 1) * cell_m
    hit = point_in_polygon((x0 + x1) / 2, (y0 + y1) / 2, points)  # cell inside the polygon
    # an edge runs through the cell shrunk by the tolerance, so float noise on a cell line or
    # corner never adds or drops a cell
    tol = EDGE_TOLERANCE_M
    for i, a in enumerate(points):
        hit |= _segment_crosses_box(a, points[i - 1], x0 + tol, y0 + tol, x1 - tol, y1 - tol)
    blocked[row[hit], col[hit]] = True


def point_in_polygon(px: np.ndarray, py: np.ndarray, points: list[tuple[float, float]]):
    """Even-odd test for arrays of points (a point exactly on the border may go either way)."""
    inside = np.zeros(np.shape(px), bool)
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[i - 1]
        if yi == yj:
            continue
        crosses = (yi > py) != (yj > py)
        inside ^= crosses & (px < (xj - xi) * (py - yi) / (yj - yi) + xi)
    return inside


def _segment_crosses_box(a, b, x0, y0, x1, y1) -> np.ndarray:
    """Does segment a-b pass through the inside of each box (touching a side doesn't count)?"""
    overlap = (
        (max(a[0], b[0]) > x0)
        & (min(a[0], b[0]) < x1)
        & (max(a[1], b[1]) > y0)
        & (min(a[1], b[1]) < y1)
    )
    dx, dy = b[0] - a[0], b[1] - a[1]
    sides = [
        dx * (cy - a[1]) - dy * (cx - a[0]) for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))
    ]
    lowest, highest = np.minimum.reduce(sides), np.maximum.reduce(sides)
    return overlap & (lowest < 0) & (highest > 0)


def _segment_box_distance(a, b, x0, y0, x1, y1) -> np.ndarray:
    """Shortest distance from segment a-b to each box (0 when it runs through the box)."""
    best = np.minimum(
        _point_box_distance(a, x0, y0, x1, y1), _point_box_distance(b, x0, y0, x1, y1)
    )
    for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
        best = np.minimum(best, _point_segment_distance(cx, cy, a, b))
    return np.where(_segment_crosses_box(a, b, x0, y0, x1, y1), 0.0, best)


def _point_box_distance(p, x0, y0, x1, y1) -> np.ndarray:
    return np.hypot(
        np.maximum(np.maximum(x0 - p[0], p[0] - x1), 0),
        np.maximum(np.maximum(y0 - p[1], p[1] - y1), 0),
    )


def _point_segment_distance(px, py, a, b) -> np.ndarray:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else np.clip(((px - a[0]) * dx + (py - a[1]) * dy) / length2, 0, 1)
    return np.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))
