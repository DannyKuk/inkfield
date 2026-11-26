"""Which cells are the map: the box round walls and markers, less the ground outside the outline."""

import numpy as np
from scipy.ndimage import binary_dilation, binary_erosion, distance_transform_edt, label

from app.layout import Layout
from app.rules.config import Config, load_config
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule, _mark_polygon

MAP_MARGIN_M = 0.2  # half a wall thickness
OUTLINE_REACH_M = 2.0  # a wall this close to the markers' ground can be the outline between them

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
    """Empty ground in the box cut off from every marker by walls and closed gaps, at its edge."""
    walls = np.zeros(grid.shape, bool)
    for w in layout.walls:
        _mark_capsule(walls, grid.cell_m, w.a, w.b, WALL_THICKNESS_M / 2)
    closed = walls.copy()
    for a, b in _closings(layout, max_gap_m):
        _mark_capsule(closed, grid.cell_m, a, b, WALL_THICKNESS_M / 2)
    labels, _ = label(box & ~closed)
    rim = box & ~binary_erosion(box, border_value=0)
    held = set().union(*_held(layout, grid, labels, box & ~closed))
    at_rim = [int(i) for i in np.unique(labels[rim]) if i and i not in held]
    drawn = _drawn_in(layout, grid, walls, labels, _inside(grid, labels, held, at_rim))
    candidates = [i for i in at_rim if i not in drawn]
    off = np.zeros(grid.shape, bool)
    if not candidates:
        return off
    # Ground that is a marker's only way to another marker is not outside, whatever closes it.
    open_ground = box & ~walls
    before = _joined(layout, grid, open_ground)
    every = np.isin(labels, candidates)
    if _joined(layout, grid, open_ground & ~every) == before:
        return every
    for i in candidates:
        trial = off | (labels == i)
        if _joined(layout, grid, open_ground & ~trial) == before:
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
    joined = dist.min(axis=1) <= WALL_THICKNESS_M
    # a closing runs on past the end, never back along the end's own stroke
    outward = np.concatenate([a - b, b - a])
    ahead = ((nearest - ends[:, None, :]) * outward[:, None, :]).sum(axis=2) >= 0
    dist = np.where(ahead, dist, np.inf)
    best = dist.argmin(axis=1)
    gap = dist[np.arange(len(ends)), best]
    free = ~joined & (gap <= max_gap_m)
    return [(tuple(ends[i]), tuple(nearest[i, best[i]])) for i in np.flatnonzero(free)]


def _inside(grid: Grid, labels: np.ndarray, held: set[int], at_rim: list[int]) -> np.ndarray:
    """The markers' ground plus the rooms and alcoves next to it, through a wall or a door."""
    inside = np.isin(labels, list(held))
    rooms = (labels > 0) & ~inside & ~np.isin(labels, at_rim)
    while rooms.any():
        near = distance_transform_edt(~inside) * grid.cell_m <= OUTLINE_REACH_M
        found = rooms & np.isin(labels, np.unique(labels[rooms & near]))
        if not found.any():
            break
        inside |= found
        rooms &= ~found
    return inside


def _drawn_in(
    layout: Layout, grid: Grid, walls: np.ndarray, labels: np.ndarray, held: np.ndarray
) -> set[int]:
    """Areas the user drew in: a cover, or a wall that is not an outline facing the markers."""
    ink = np.zeros(grid.shape, bool)
    for cover in layout.covers:
        _mark_polygon(ink, grid.cell_m, cover.points)
    near_held = distance_transform_edt(~held) * grid.cell_m <= OUTLINE_REACH_M
    ink |= binary_dilation(walls) & ~near_held
    return {int(i) for i in np.unique(labels[ink]) if i}


def _held(layout: Layout, grid: Grid, labels: np.ndarray, ground: np.ndarray) -> list[set[int]]:
    """The area each marker stands in, snapped to the nearest free cell as the rules do."""
    standing = Grid(grid.size_m, grid.cell_m, grid.blocked | ~ground)
    m = layout.markers
    cells = [standing.nearest_walkable(p) for p in (m.spawn_a, m.spawn_b, m.objective)]
    return [set() if cell is None else {int(labels[cell])} for cell in cells]


def _joined(layout: Layout, grid: Grid, ground: np.ndarray) -> list[bool]:
    """For each pair of markers, whether some walk on `ground` joins them."""
    held = _held(layout, grid, label(ground)[0], ground)
    return [bool(held[i] & held[j]) for i in range(3) for j in range(i + 1, 3)]
