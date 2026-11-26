"""Which cells are the map: the box round walls and markers, less the ground outside the outline."""

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import binary_dilation, binary_erosion, distance_transform_edt, label

from app.layout import Layout
from app.rules.config import Config, load_config
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule, _mark_polygon
from app.rules.paths import components

MAP_MARGIN_M = 0.2  # half a wall thickness
JOIN_BEHIND_DEG = 30.0  # a closing may point this far behind square to the wall end
OUTLINE_REACH_M = 2.0  # a wall this close to the markers' ground can be the outline between them

Point = tuple[float, float]
Gap = tuple[Point, Point]


@dataclass(frozen=True, eq=False)
class CutOff:
    """Ground behind closed gaps that a marker walks to: it goes only if the user says so."""

    region: np.ndarray  # (rows, cols) bool
    walked_m2: float
    point: Point  # a cell centre deep inside the walked-to part, to store the answer
    gaps: tuple[Gap, ...]  # the closings that cut it off


def map_area(layout: Layout, grid: Grid, config: Config | None = None) -> np.ndarray:
    """(rows, cols) bool, True = on the map; no walls: all of it. `config`: the rules config."""
    if not layout.walls:
        return np.ones(grid.shape, bool)
    box = _box(layout, grid)
    off = np.zeros(grid.shape, bool)
    outside = [grid.cell_of(p) for p in layout.outside]
    max_gap_m = (config or load_config())["map_area"]["max_gap_m"]
    for region, walked in _regions(layout, grid, box, max_gap_m)[0]:
        if not walked.any() or any(region[cell] for cell in outside):
            off |= region
    return box & ~off


def cut_off_ground(layout: Layout, grid: Grid, config: Config | None = None) -> list[CutOff]:
    """Ground to ask the user about (not yet answered "outside"), biggest first."""
    if not layout.walls:
        return []
    cfg = (config or load_config())["map_area"]
    max_gap_m, min_ask_m2 = cfg["max_gap_m"], cfg["min_ask_m2"]
    outside = [grid.cell_of(p) for p in layout.outside]
    found = []
    regions, walls, closings = _regions(layout, grid, _box(layout, grid), max_gap_m)
    for region, walked in regions:
        walked_m2 = float(walked.sum()) * grid.cell_m**2
        if not walked.any() or walked_m2 < min_ask_m2 or any(region[c] for c in outside):
            continue
        deep = distance_transform_edt(np.pad(region, 1))[1:-1, 1:-1]
        cell = np.unravel_index(np.argmax(np.where(walked, deep, -1)), grid.shape)
        x, y = grid.centre_of((int(cell[0]), int(cell[1])))
        point = (min(x, layout.size_m[0]), min(y, layout.size_m[1]))  # a partial last cell
        found.append(CutOff(region, walked_m2, point, _gaps(grid, region, walls, closings)))
    return sorted(found, key=lambda c: -c.walked_m2)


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


def _regions(
    layout: Layout, grid: Grid, box: np.ndarray, max_gap_m: float
) -> tuple[list[tuple[np.ndarray, np.ndarray]], np.ndarray, list[Gap]]:
    """Each region outside the outline with the cells a marker walks to; the walls; the closings."""
    labels, ids, walls, closings = _outside_outline(layout, grid, box, max_gap_m)
    if not ids:
        return [], walls, closings
    in_box = grid.with_blocked(~box)
    walk, _ = components(in_box)
    m = layout.markers
    cells = [in_box.nearest_walkable(p) for p in (m.spawn_a, m.spawn_b, m.objective)]
    reached = np.isin(walk, [walk[c] for c in cells if c is not None])
    return [(labels == i, (labels == i) & reached) for i in ids], walls, closings


def _gaps(
    grid: Grid, region: np.ndarray, walls: np.ndarray, closings: list[Gap]
) -> tuple[Gap, ...]:
    """The closings whose ground cells border the region, each gap once."""
    rows, cols = np.nonzero(region)
    x0, x1 = (cols.min() - 1) * grid.cell_m, (cols.max() + 2) * grid.cell_m
    y0, y1 = (rows.min() - 1) * grid.cell_m, (rows.max() + 2) * grid.cell_m
    edge = binary_dilation(region) & ~region & ~walls
    found: list[Gap] = []
    for a, b in closings:
        if (
            max(a[0], b[0]) < x0
            or min(a[0], b[0]) > x1
            or max(a[1], b[1]) < y0
            or min(a[1], b[1]) > y1
        ):
            continue
        mark = np.zeros(grid.shape, bool)
        _mark_capsule(mark, grid.cell_m, a, b, WALL_THICKNESS_M / 2)
        if (mark & edge).any() and (b, a) not in found:  # each gap is found from both ends
            found.append((a, b))
    return tuple(found)


def _outside_outline(
    layout: Layout, grid: Grid, box: np.ndarray, max_gap_m: float
) -> tuple[np.ndarray, list[int], np.ndarray, list[Gap]]:
    """Empty ground in the box cut off from every marker by walls and closed gaps, at its edge:
    (labels, the ids that go, the walls, the closings)."""
    walls = np.zeros(grid.shape, bool)
    for w in layout.walls:
        _mark_capsule(walls, grid.cell_m, w.a, w.b, WALL_THICKNESS_M / 2)
    closed = walls.copy()
    closings = [
        ((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
        for a, b in _closings(layout, max_gap_m)
    ]
    for a, b in closings:
        _mark_capsule(closed, grid.cell_m, a, b, WALL_THICKNESS_M / 2)
    labels, _ = label(box & ~closed)
    rim = box & ~binary_erosion(box, border_value=0)
    held = set().union(*_held(layout, grid, labels, box & ~closed))
    at_rim = [int(i) for i in np.unique(labels[rim]) if i and i not in held]
    drawn = _drawn_in(layout, grid, walls, labels, np.isin(labels, list(held)))
    candidates = [i for i in at_rim if i not in drawn]
    if not candidates:
        return labels, [], walls, closings
    # Ground that is a marker's only way to another marker is not outside, whatever closes it.
    open_ground = box & ~walls
    before = _joined(layout, grid, open_ground)
    if _joined(layout, grid, open_ground & ~np.isin(labels, candidates)) == before:
        return labels, candidates, walls, closings
    ids: list[int] = []
    for i in candidates:
        if _joined(layout, grid, open_ground & ~np.isin(labels, [*ids, i])) == before:
            ids.append(i)
    return labels, ids, walls, closings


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
    # a closing runs on past the end (or a little behind square), never back along its own stroke
    outward = np.concatenate([a - b, b - a])
    outward /= np.maximum(np.hypot(*outward.T), 1e-12)[:, None]
    along = ((nearest - ends[:, None, :]) * outward[:, None, :]).sum(axis=2)
    ahead = along >= -np.sin(np.radians(JOIN_BEHIND_DEG)) * dist
    dist[np.arange(len(ends)), owner] = np.inf
    joined = dist.min(axis=1) <= WALL_THICKNESS_M
    dist = np.where(ahead, dist, np.inf)
    best = dist.argmin(axis=1)
    gap = dist[np.arange(len(ends)), best]
    free = ~joined & (gap <= max_gap_m)
    return [(tuple(ends[i]), tuple(nearest[i, best[i]])) for i in np.flatnonzero(free)]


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
