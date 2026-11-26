"""Which cells are the map: the box round walls and markers, less the ground outside the outline.

Ground outside the outline is ground in the box that walls cut off from every marker once short
gaps at wall ends are closed, and that reaches the box's edge. Closing is only for this test: the
walls themselves and their gaps stay as drawn.
"""

import numpy as np
from scipy.ndimage import binary_erosion, label

from app.layout import Layout
from app.rules.config import Config, load_config
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule

MAP_MARGIN_M = 0.2  # half a wall thickness
MARKER_REACH_CELLS = 2  # ground this many cells round a marker counts as the marker's

Point = tuple[float, float]


def map_area(layout: Layout, grid: Grid, config: Config | None = None) -> np.ndarray:
    """(rows, cols) bool, True = on the map; no walls: all of it. `config`: the rules config."""
    if not layout.walls:
        return np.ones(grid.shape, bool)
    max_gap_m = (config or load_config())["map_area"]["max_gap_m"]
    box = _box(layout, grid)
    return box & ~_outside_outline(layout, grid, box, max_gap_m)


def _box(layout: Layout, grid: Grid) -> np.ndarray:
    """Cells whose centre is in the bounding box of walls and markers (plus the margin)."""
    m = layout.markers
    points = [p for w in layout.walls for p in (w.a, w.b)] + [m.spawn_a, m.spawn_b, m.objective]
    xs, ys = grid.centres[..., 0], grid.centres[..., 1]
    box = (
        (xs >= min(p[0] for p in points) - MAP_MARGIN_M)
        & (xs <= max(p[0] for p in points) + MAP_MARGIN_M)
        & (ys >= min(p[1] for p in points) - MAP_MARGIN_M)
        & (ys <= max(p[1] for p in points) + MAP_MARGIN_M)
    )
    for marker in (m.spawn_a, m.spawn_b, m.objective):
        box[grid.cell_of(marker)] = True  # a marker's own cell is always on the map
    return box


def _outside_outline(layout: Layout, grid: Grid, box: np.ndarray, max_gap_m: float) -> np.ndarray:
    """Ground in the box cut off from every marker by walls and closed gaps, at the box's edge."""
    walls = np.zeros(grid.shape, bool)
    for w in layout.walls:
        _mark_capsule(walls, grid.cell_m, w.a, w.b, WALL_THICKNESS_M / 2)
    closed = walls.copy()
    for a, b in _closings(layout, max_gap_m):
        _mark_capsule(closed, grid.cell_m, a, b, WALL_THICKNESS_M / 2)
    labels, _ = label(box & ~closed)
    rim = box & ~binary_erosion(box, border_value=0)
    windows = _marker_windows(layout, grid)
    held = set().union(*_held(labels, windows))
    candidates = [int(i) for i in np.unique(labels[rim]) if i and i not in held]
    off = np.zeros(grid.shape, bool)
    if not candidates:
        return off
    # Ground that is a marker's only way to another marker is not outside, whatever closes it.
    open_ground = box & ~walls
    before = _joined(open_ground, windows)
    every = np.isin(labels, candidates)
    if _joined(open_ground & ~every, windows) == before:
        return every
    for i in candidates:
        trial = off | (labels == i)
        if _joined(open_ground & ~trial, windows) == before:
            off = trial
    return off


def _closings(layout: Layout, max_gap_m: float) -> list[tuple[Point, Point]]:
    """A line from each free wall end to the nearest point on another wall, if within the gap."""
    a = np.array([w.a for w in layout.walls], float)
    b = np.array([w.b for w in layout.walls], float)
    ends = np.concatenate([a, b])
    owner = np.tile(np.arange(len(a)), 2)
    d = b - a
    length2 = np.maximum((d**2).sum(axis=1), 1e-12)
    t = np.clip(((ends[:, None, :] - a[None]) * d[None]).sum(axis=2) / length2, 0.0, 1.0)
    nearest = a[None] + t[..., None] * d[None]
    dist = np.hypot(*(ends[:, None, :] - nearest).transpose(2, 0, 1))
    dist[np.arange(len(ends)), owner] = np.inf
    best = dist.argmin(axis=1)
    gap = dist[np.arange(len(ends)), best]
    free = (gap > WALL_THICKNESS_M) & (gap <= max_gap_m)
    return [(tuple(ends[i]), tuple(nearest[i, best[i]])) for i in np.flatnonzero(free)]


def _marker_windows(layout: Layout, grid: Grid) -> list[tuple[tuple[int, int], np.ndarray]]:
    """For each marker, its own cell and a mask of the cells within reach of it."""
    m = layout.markers
    windows = []
    for marker in (m.spawn_a, m.spawn_b, m.objective):
        r, c = cell = grid.cell_of(marker)
        w = np.zeros(grid.shape, bool)
        k = MARKER_REACH_CELLS
        w[max(0, r - k) : r + k + 1, max(0, c - k) : c + k + 1] = True
        windows.append((cell, w))
    return windows


def _held(labels: np.ndarray, windows: list[tuple[tuple[int, int], np.ndarray]]) -> list[set[int]]:
    """The areas each marker stands in: its own cell's, or round it when that cell is a wall."""
    return [
        {int(labels[cell])} if labels[cell] else set(np.unique(labels[w]).tolist()) - {0}
        for cell, w in windows
    ]


def _joined(ground: np.ndarray, windows: list[tuple[tuple[int, int], np.ndarray]]) -> list[bool]:
    """For each pair of markers, whether some walk on `ground` joins them."""
    held = _held(label(ground)[0], windows)
    return [bool(held[i] & held[j]) for i in range(3) for j in range(i + 1, 3)]
