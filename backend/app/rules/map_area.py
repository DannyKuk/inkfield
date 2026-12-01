"""Which cells are the map: the box round walls and markers, less the ground outside the outline."""

from dataclasses import dataclass
from functools import cached_property, lru_cache
from math import ceil

import numpy as np
from scipy.ndimage import binary_dilation, binary_erosion, distance_transform_edt, label
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

from app.fixes.config import load_config as load_fix_config
from app.layout import Layout, Wall
from app.rules.config import Config, load_config
from app.rules.grid import (
    CELL_M,
    EDGE_TOLERANCE_M,
    WALL_THICKNESS_M,
    Grid,
    _mark_capsule,
    _mark_polygon,
)
from app.rules.paths import components

MAP_MARGIN_M = 0.2  # half a wall thickness
# a cell centre on the box's edge, give or take float noise, is in the box
_BOX_MARGIN_M = MAP_MARGIN_M + EDGE_TOLERANCE_M
WAY_OUT_M = 2.0  # a box side moved to free a marker goes this much further: rule 9's narrowest way
# a side a marker faces over open ground keeps it this far away: the keep-out plus half a fence
GROW_M = load_fix_config()["validation"]["keep_out_m"] + MAP_MARGIN_M
CLEAR_M = WAY_OUT_M + 2 * MAP_MARGIN_M  # a grown side past the outermost wall: 2 m to the fence
JOIN_BEHIND_DEG = 30.0  # a closing may point this far behind square to the wall end
OUTLINE_REACH_M = 2.0  # a wall this close to the markers' ground can be the outline between them
DOUBLE_M = 3.0  # a stroke this close alongside an outline wall is that outline drawn twice
PARALLEL_DEG = 15.0
OVERSHOOT_M = 3.0  # a wall running on this far past a corner is the corner drawn past
STRAIGHT_DEG = 20.0  # pieces end to end that turn less than this are one straight run
SAME_TURN_DEG = 5.0  # tied joint ends: pieces this close to the least turn count as straight
TIE_M = 1e-6  # joint ends this close in distance or reach tie: rounding
STEP_M = 0.25
BESIDE_M = 0.75  # the cell this far from a wall's centre line is right beside it, clear of the wall
MIN_OUTLINE_M = 1.0  # the outline must run on beside a room at least this far; a safety margin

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
    cfg = (config or load_config())["map_area"]
    box = _box(layout, grid, cfg["max_gap_m"])
    off, shown = np.zeros(grid.shape, bool), np.zeros(grid.shape, bool)
    outside = [grid.cell_of(p) for p in layout.outside]
    for region, walked, shared in _regions(layout, grid, box, cfg)[0]:
        if not walked.any() or any(region[cell] for cell in outside):
            off |= region
            shown |= shared
    if shown.any():  # shared ground goes once no marker reaches it any more
        off |= shown & ~_reached(layout, grid.with_blocked(~box | off))
    return box & ~off


def lost_ground(layout: Layout, grid: Grid, config: Config | None = None) -> np.ndarray:
    """(rows, cols) bool: cells some marker walks to in the box but not on the map."""
    if not layout.walls:
        return np.zeros(grid.shape, bool)
    on_map = _reached(layout, grid.with_blocked(~map_area(layout, grid, config)))
    box = _box(layout, grid, (config or load_config())["map_area"]["max_gap_m"])
    return _reached(layout, grid.with_blocked(~box)) & ~on_map


def cut_off_ground(layout: Layout, grid: Grid, config: Config | None = None) -> list[CutOff]:
    """Ground to ask the user about (not yet answered "outside"), biggest first."""
    if not layout.walls:
        return []
    cfg = (config or load_config())["map_area"]
    outside = [grid.cell_of(p) for p in layout.outside]
    found = []
    box = _box(layout, grid, cfg["max_gap_m"])
    regions, walls, closings = _regions(layout, grid, box, cfg)
    for region, walked, shared in regions:
        own_m2 = float(walked.sum()) * grid.cell_m**2
        if not walked.any() or own_m2 < cfg["min_ask_m2"] or any(region[c] for c in outside):
            continue
        walked_m2 = own_m2 + float(shared.sum()) * grid.cell_m**2
        deep = distance_transform_edt(np.pad(region, 1))[1:-1, 1:-1]
        cell = np.unravel_index(np.argmax(np.where(walked, deep, -1)), grid.shape)
        x, y = grid.centre_of((int(cell[0]), int(cell[1])))
        point = (min(x, layout.size_m[0]), min(y, layout.size_m[1]))  # a partial last cell
        tint = region | shared
        gaps = open_gaps(layout, grid, tint, cfg["max_gap_m"], (walls, closings))
        found.append(CutOff(tint, walked_m2, point, gaps))
    return sorted(found, key=lambda c: -c.walked_m2)


def open_gaps(
    layout: Layout,
    grid: Grid,
    region: np.ndarray,
    max_gap_m: float,
    setup: tuple[np.ndarray, list[Gap]] | None = None,
) -> tuple[Gap, ...]:
    """The closings with ground of `region` beside them, each once (`setup`: `_walls_closings`)."""
    if not region.any():
        return ()
    walls, closings = setup or _walls_closings(layout, grid, max_gap_m)
    return _gaps(grid, region, walls, closings)


def _walls_closings(
    layout: Layout, grid: Grid, max_gap_m: float, ends: _Ends | None = None
) -> tuple[np.ndarray, list[Gap]]:
    """The wall cells and the closings of the layout, as the map area reads them."""
    walls = np.zeros(grid.shape, bool)
    for w in layout.walls:
        _mark_capsule(walls, grid.cell_m, w.a, w.b, WALL_THICKNESS_M / 2)
    closings = [
        ((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
        for a, b in _closings(layout, max_gap_m, ends)
    ]
    return walls, closings


def _box(layout: Layout, grid: Grid, max_gap_m: float | None = None) -> np.ndarray:
    """Cells whose centre is in the box round walls and markers (plus the margin)."""
    m = layout.markers
    markers = (m.spawn_a, m.spawn_b, m.objective)
    lo_x, lo_y, hi_x, hi_y = box_line(layout, grid.cell_m, max_gap_m)
    bounds = (
        lo_x - _BOX_MARGIN_M,
        lo_y - _BOX_MARGIN_M,
        hi_x + _BOX_MARGIN_M,
        hi_y + _BOX_MARGIN_M,
    )
    return _box_cells(grid, bounds, markers)


def box_line(
    layout: Layout, cell_m: float = CELL_M, max_gap_m: float | None = None
) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1): the bounding box of walls and markers, grown round markers on open
    ground and moved out where it pens one in. `max_gap_m`: the rules config's by default."""
    m = layout.markers
    walls = tuple((tuple(w.a), tuple(w.b)) for w in layout.walls)
    markers = (tuple(m.spawn_a), tuple(m.spawn_b), tuple(m.objective))
    if max_gap_m is None:
        max_gap_m = load_config()["map_area"]["max_gap_m"]
    return _box_line(walls, markers, tuple(layout.size_m), cell_m, max_gap_m)


def _box_cells(
    grid: Grid, bounds: tuple[float, float, float, float], markers: tuple[Point, ...]
) -> np.ndarray:
    x0, y0, x1, y1 = bounds
    xs, ys = grid.centres[..., 0], grid.centres[..., 1]
    box = (xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1)
    for marker in markers:
        box[grid.cell_of(marker)] = True  # a marker's own cell is always on the map
    return box


@lru_cache(maxsize=64)
def _box_line(
    walls: tuple[Gap, ...],
    markers: tuple[Point, ...],
    size_m: Point,
    cell_m: float,
    max_gap_m: float,
) -> tuple[float, float, float, float]:
    """The box grown round the markers (`_grown`). Then markers joined on the sheet (walls only)
    but not in the box: of the sides the smallest such marker's ground runs against, the one that
    frees it adding the least ground moves out a cell at a time, then `WAY_OUT_M` on, so the way
    out is no slit. If none frees it alone, they all move out past the walls and the sides it then
    runs against are read again. A side stops at the sheet's edge."""
    points = np.array([p for w in walls for p in w] + list(markers), float)
    line = np.concatenate([points.min(axis=0), points.max(axis=0)])
    line = _grown(line, walls, markers, size_m, max_gap_m)
    blocked = np.zeros((max(1, ceil(size_m[1] / cell_m)), max(1, ceil(size_m[0] / cell_m))), bool)
    for a, b in walls:
        _mark_capsule(blocked, cell_m, a, b, WALL_THICKNESS_M / 2)
    pen = _Pen(Grid(size_m, cell_m, blocked), markers)
    start = line
    while (sides := pen.sides(line)) is not None and sides.any():
        tries = [pen.free(line, one) for one in np.eye(4, dtype=bool) if (one & sides).any()]
        tries = [t for t in tries if t is not None]
        if tries:
            line = min(tries, key=lambda t: t[1])[0]
        else:  # past the walls the new strips are open ground: the sides it touches change
            line = pen.moved(line, sides, _PAST_WALLS)
    moved = line != start
    return tuple(float(v) for v in np.where(moved, line + _OUT * WAY_OUT_M, line))


_OUT = np.array([-1.0, -1.0, 1.0, 1.0])  # the way each of x0, y0, x1, y1 moves out
_PAST_WALLS = 3  # cells moved past the box line: a wall's cells reach at most one in


def _grown(
    line: np.ndarray,
    walls: tuple[Gap, ...],
    markers: tuple[Point, ...],
    size_m: Point,
    max_gap_m: float,
) -> np.ndarray:
    """Each side a marker is less than `GROW_M` from, with no wall or closing across the straight
    line square to it, moved out to `GROW_M` from it and at least `CLEAR_M` past the walls. If
    the sheet stops any side short of the fence's line, none moves: no fence fits there."""
    if not walls:
        return line
    # distances are signed outward, so further out is always larger
    want = _OUT * (np.array(markers, float)[:, [0, 1, 0, 1]] + _OUT * GROW_M)
    near = want > _OUT * line + EDGE_TOLERANCE_M
    if not near.any():
        return line
    plain = Layout.model_construct(walls=[Wall.model_construct(a=a, b=b) for a, b in walls])
    ends = _wall_ends(plain)
    # an end within a wall's thickness of a wall is joined to it: the bit between is wall too
    k, w = np.nonzero(ends.touch[:, : len(walls)])
    joins = [(ends.ends[i], ends.nearest[i, j]) for i, j in zip(k, w, strict=True)]
    stops = [*walls, *joins, *_closings(plain, max_gap_m, ends)]
    a, b = np.array([s[0] for s in stops], float), np.array([s[1] for s in stops], float)
    out = _OUT * line
    for (x, y), wants, faces in zip(markers, want, near, strict=True):
        feet = ((line[0], y), (x, line[1]), (line[2], y), (x, line[3]))
        for side in np.flatnonzero(faces):
            if not _crossing((x, y), feet[side], a, b).any():
                out[side] = max(out[side], wants[side])
    moved = out != _OUT * line
    if not moved.any():
        return line
    points = np.array([p for w in walls for p in w], float)
    walls_out = _OUT * np.concatenate([points.min(axis=0), points.max(axis=0)])
    out = np.where(moved, np.maximum(out, walls_out + CLEAR_M), out)
    # the fence's line keeps half a fence inside the sheet
    room = _OUT * np.array([0.0, 0.0, *size_m]) - MAP_MARGIN_M
    if (moved & (out > room + EDGE_TOLERANCE_M)).any():
        return line
    return _OUT * out


def _crossing(p: Point, q: Point, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Per segment a-b, whether segment p-q meets it (touching and lying along it count)."""
    p_, q_ = np.asarray(p, float), np.asarray(q, float)

    def turn(u: np.ndarray, v: np.ndarray, w: np.ndarray) -> np.ndarray:
        return (v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (
            w[..., 0] - u[..., 0]
        )

    d1, d2 = turn(a, b, p_), turn(a, b, q_)
    d3, d4 = turn(p_, q_, a), turn(p_, q_, b)
    meet = (d1 * d2 <= 0) & (d3 * d4 <= 0)
    in_line = (d1 == 0) & (d2 == 0) & (d3 == 0) & (d4 == 0)
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    overlap = (np.maximum(lo, np.minimum(p_, q_)) <= np.minimum(hi, np.maximum(p_, q_))).all(axis=1)
    return meet & (~in_line | overlap)


class _Pen:
    """The markers' joins on the sheet (walls only) and in a box `line`, plus the margin."""

    def __init__(self, sheet: Grid, markers: tuple[Point, ...]):
        self.sheet, self.markers = sheet, markers
        self.cells = [sheet.nearest_walkable(p) for p in markers]
        self.want = self._joins(label(sheet.walkable)[0])
        self.room = np.array([0.0, 0.0, *sheet.size_m])
        rows, cols = sheet.shape
        self.xs, self.ys = (
            (np.arange(cols) + 0.5) * sheet.cell_m,
            (np.arange(rows) + 0.5) * sheet.cell_m,
        )

    def _joins(self, labels: np.ndarray) -> list[bool]:
        ids = [int(labels[c]) if c is not None else 0 for c in self.cells]
        return [bool(ids[i]) and ids[i] == ids[j] for i in range(3) for j in range(i + 1, 3)]

    def _labels(self, line: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
        """The box's walk ground labelled, labelled only in its window: (labels, extent as
        row0, row1, col0, col1, its cells)."""
        x0, y0, x1, y1 = line + _OUT * _BOX_MARGIN_M
        c0, c1 = np.searchsorted(self.xs, x0, "left"), np.searchsorted(self.xs, x1, "right")
        r0, r1 = np.searchsorted(self.ys, y0, "left"), np.searchsorted(self.ys, y1, "right")
        own = [self.sheet.cell_of(p) for p in self.markers]
        top, left = min(r0, *(r for r, _ in own)), min(c0, *(c for _, c in own))
        bottom, right = max(r1, *(r + 1 for r, _ in own)), max(c1, *(c + 1 for _, c in own))
        box = np.zeros((bottom - top, right - left), bool)
        box[r0 - top : r1 - top, c0 - left : c1 - left] = True
        for r, c in own:
            box[r - top, c - left] = True  # a marker's own cell is always on the map
        labels = np.zeros(self.sheet.shape, np.int32)
        walk = box & self.sheet.walkable[top:bottom, left:right]
        labels[top:bottom, left:right] = label(walk)[0]
        rows, cols = np.nonzero(box)
        extent = np.array(
            [rows.min() + top, rows.max() + top, cols.min() + left, cols.max() + left]
        )
        return labels, extent, int(box.sum())

    def _room(self, line: np.ndarray) -> np.ndarray:
        return np.where(_OUT < 0, line > self.room, line < self.room)

    def sides(self, line: np.ndarray) -> np.ndarray | None:
        """None when the box pens nobody; else the sides with room that the smallest penned
        marker's ground runs against (x0, y0, x1, y1)."""
        labels, (r0, r1, c0, c1), _ = self._labels(line)
        joins = self._joins(labels)
        if joins == self.want:
            return None
        ids = [int(labels[c]) if c is not None else 0 for c in self.cells]
        pairs = [(i, j) for i in range(3) for j in range(i + 1, 3)]
        short = {
            ids[k]
            for (i, j), w, now in zip(pairs, self.want, joins, strict=True)
            if w and not now
            for k in (i, j)
            if ids[k]
        }
        if not short:
            return self._room(line)
        rows, cols = np.nonzero(labels == min(short, key=lambda i: ((labels == i).sum(), i)))
        touched = [cols.min() == c0, rows.min() == r0, cols.max() == c1, rows.max() == r1]
        return np.array(touched) & self._room(line)

    def moved(self, line: np.ndarray, sides: np.ndarray, cells: int) -> np.ndarray:
        """These sides moved out `cells` cells, each stopping at the sheet's edge."""
        for _ in range(cells):
            line = np.where(sides & self._room(line), line + _OUT * self.sheet.cell_m, line)
        return line

    def free(self, line: np.ndarray, sides: np.ndarray) -> tuple[np.ndarray, int] | None:
        """These sides moved out a cell at a time until two more markers join: the line and the
        box's cells then; None if they don't within `_PAST_WALLS` cells, where the strip is open
        ground, or the sheet's edge."""
        before = self._joins(self._labels(line)[0])
        for _ in range(_PAST_WALLS):
            if not (sides & self._room(line)).any():
                return None
            line = self.moved(line, sides, 1)
            labels, _, size = self._labels(line)
            if self._joins(labels) != before:
                return line, size
        return None


def _regions(
    layout: Layout, grid: Grid, box: np.ndarray, cfg: dict
) -> tuple[list[tuple[np.ndarray, np.ndarray, np.ndarray]], np.ndarray, list[Gap]]:
    """Each region outside the outline with the cells a marker walks to and the shared ground it
    shows; the walls; the closings. A region takes along the ground that markers reach only
    through it, so the question shows all that its answer cuts off."""
    labels, ids, walls, closings = _outside_outline(layout, grid, box, cfg["max_gap_m"])
    if not ids:
        return [], walls, closings
    in_box = grid.with_blocked(~box)
    reached = _reached(layout, in_box)
    regions = []
    for i in ids:
        region = labels == i
        if (region & reached).any():
            region |= reached & ~_reached(layout, in_box.with_blocked(region))
        regions.append((region, region & reached))
    # ground markers reach only through a bigger region is part of its question, not its own
    regions = [
        (r, w)
        for k, (r, w) in enumerate(regions)
        if not w.any()
        or not any(
            (w & ~r2).sum() == 0
            for j, (r2, _) in enumerate(regions)
            if j != k and r2.sum() > r.sum()
        )
    ]
    asked = [w.sum() * grid.cell_m**2 >= cfg["min_ask_m2"] for _, w in regions]
    shared = _shared(layout, in_box, reached, regions, asked)
    return [(r, w, s) for (r, w), s in zip(regions, shared, strict=True)], walls, closings


def _shared(
    layout: Layout,
    in_box: Grid,
    reached: np.ndarray,
    regions: list[tuple[np.ndarray, np.ndarray]],
    asked: list[bool],
) -> list[np.ndarray]:
    """Per asked region, ground markers reach through it or another asked region but not once all
    of them go. Each such cell is shown with the biggest region that alone keeps it reachable."""
    shared = [np.zeros(reached.shape, bool) for _ in regions]
    asked = [k for k, a in enumerate(asked) if a]  # a sliver is never answered, so it never goes
    if len(asked) < 2:
        return shared
    union = np.logical_or.reduce([regions[k][0] for k in asked])
    left = reached & ~union & ~_reached(layout, in_box.with_blocked(union))
    for k in sorted(asked, key=lambda k: -regions[k][0].sum()):
        if not left.any():
            break
        others = np.logical_or.reduce([regions[j][0] for j in asked if j != k])
        shared[k] = left & _reached(layout, in_box.with_blocked(others))
        left &= ~shared[k]
    return shared


def _reached(layout: Layout, grid: Grid) -> np.ndarray:
    """The cells some marker walks to."""
    walk, _ = components(grid)
    m = layout.markers
    cells = [grid.nearest_walkable(p) for p in (m.spawn_a, m.spawn_b, m.objective)]
    return np.isin(walk, [walk[c] for c in cells if c is not None])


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
    ends = _wall_ends(layout)
    walls, closings = _walls_closings(layout, grid, max_gap_m, ends)
    closed = walls.copy()
    for a, b in closings:
        _mark_capsule(closed, grid.cell_m, a, b, WALL_THICKNESS_M / 2)
    labels, _ = label(box & ~closed)
    rim = box & ~binary_erosion(box, border_value=0)
    held = set().union(*_held(layout, grid, labels, box & ~closed))
    at_rim = [int(i) for i in np.unique(labels[rim]) if i and i not in held]
    walked = set(np.unique(labels[_reached(layout, grid.with_blocked(~box))]).tolist())
    held_mask = np.isin(labels, list(held))
    drawn = _drawn_in(layout, grid, walls, labels, held_mask, at_rim, walked, ends.joined)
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


@dataclass(frozen=True)
class _Ends:
    """Each wall end (a ends, then b ends) against each wall, then each gap at a joint: where it
    sits and what it touches."""

    ends: np.ndarray  # (ends, 2)
    owner: np.ndarray  # (ends,) its wall
    raw: np.ndarray  # (ends, targets) the foot along the wall or gap, unclipped, 0 to 1 on it
    nearest: np.ndarray  # (ends, targets, 2) the nearest point on it
    dist: np.ndarray  # (ends, targets) metres to it; its own wall inf, a gap inf but within it
    ahead: np.ndarray  # (ends, targets) it lies ahead of the end, or a little behind square
    touch: np.ndarray  # (ends, targets) the end sits on that wall: joined there; never a gap
    runs: np.ndarray  # (targets,) a label per straight wall, a gap its pieces'

    @property
    def joined(self) -> np.ndarray:
        return self.touch.any(axis=1)


def _wall_ends(layout: Layout) -> _Ends:
    """Where each wall end sits; an end touching only its own straight wall behind it is free."""
    a = np.array([w.a for w in layout.walls], float)
    b = np.array([w.b for w in layout.walls], float)
    n = len(a)
    ends = np.concatenate([a, b])
    owner = np.tile(np.arange(n), 2)
    # a closing runs on past the end (or a little behind square), never back along its own stroke
    outward = np.concatenate([a - b, b - a])
    outward /= np.maximum(np.hypot(*outward.T), 1e-12)[:, None]
    raw, nearest, dist, along = _feet(ends, outward, a, b - a)
    behind_square = -np.sin(np.radians(JOIN_BEHIND_DEG))
    square = behind_square * dist
    dist[np.arange(len(ends)), owner] = np.inf
    touch = dist <= WALL_THICKNESS_M  # (ends, walls): the wall end sits on that wall
    runs, joints = _straight_runs(ends, outward, owner, touch)
    # a short last piece lies on its own straight wall behind it: its own stroke, not a join
    behind = along < square - 1e-9  # pieces meeting exactly sit a rounding error apart
    touch &= ~behind | (runs[owner][:, None] != runs[None])
    # the gap at a joint is that straight wall too, as drawn whole: a foot within it counts
    k, f = joints.T
    g_raw, g_nearest, g_dist, g_along = _feet(ends, outward, ends[k], ends[f] - ends[k])
    ahead = np.concatenate([along >= square, g_along >= behind_square * g_dist], axis=1)
    tie = np.hypot(*(ends[f] - ends[k]).T) <= TIE_M  # pieces meeting a rounding error apart
    g_dist[(g_raw <= 0.0) | (g_raw >= 1.0) | tie[None]] = np.inf
    return _Ends(
        ends,
        owner,
        np.concatenate([raw, g_raw], axis=1),
        np.concatenate([nearest, g_nearest], axis=1),
        np.concatenate([dist, g_dist], axis=1),
        ahead,
        np.concatenate([touch, np.zeros(g_dist.shape, bool)], axis=1),
        np.concatenate([runs, runs[owner[k]]]),
    )


def _feet(
    ends: np.ndarray, outward: np.ndarray, a: np.ndarray, d: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Per end and segment a + t d: the foot's t unclipped, the nearest point, metres to it, and
    metres it lies on along the end's outward direction."""
    length2 = np.maximum((d**2).sum(axis=1), 1e-12)
    raw = ((ends[:, None, :] - a[None]) * d[None]).sum(axis=2) / length2
    nearest = a[None] + np.clip(raw, 0.0, 1.0)[..., None] * d[None]
    dist = np.hypot(*(ends[:, None, :] - nearest).transpose(2, 0, 1))
    along = ((nearest - ends[:, None, :]) * outward[:, None, :]).sum(axis=2)
    return raw, nearest, dist, along


def _closings(
    layout: Layout, max_gap_m: float, ends: _Ends | None = None
) -> list[tuple[Point, Point]]:
    """A line from each free wall end to the nearest point on another wall, if within the gap."""
    e = ends if ends is not None else _wall_ends(layout)
    joined = e.joined
    to = np.where(e.ahead, e.dist, np.inf)
    _skip_joints(to, e.dist, e.raw, e.touch, e.runs, e.owner, np.flatnonzero(~joined), max_gap_m)
    best = to.argmin(axis=1)
    free = ~joined & (to[np.arange(len(e.ends)), best] <= max_gap_m)
    return [(tuple(e.ends[i]), tuple(e.nearest[i, best[i]])) for i in np.flatnonzero(free)]


def _skip_joints(
    to: np.ndarray,
    dist: np.ndarray,
    raw: np.ndarray,
    touch: np.ndarray,
    runs: np.ndarray,
    owner: np.ndarray,
    rows: np.ndarray,
    max_gap_m: float,
) -> None:
    """Rule out, in `to`, each free end's nearest wall while that nearest point is the wall's end
    on a straight wall (all its pieces and gaps) that comes nearer. The joint is a point of the
    nearer wall too, so a wall in pieces closes as the same wall drawn whole."""
    n = len(owner) // 2
    order = np.argsort(runs, kind="stable")
    starts = np.flatnonzero(np.diff(np.concatenate([[-1], runs[order]])))
    while rows.size:
        best = to[rows].argmin(axis=1)
        side = raw[rows, best]
        past = (to[rows, best] <= max_gap_m) & ((side < 0.0) | (side > 1.0))
        rows, best, side = rows[past], best[past], side[past]
        if not rows.size:
            return
        to_run = np.minimum.reduceat(dist[rows][:, order], starts, axis=1)[:, runs]
        to_run[runs[None] == runs[owner[rows]][:, None]] = np.inf  # as its own wall drawn whole
        joint = np.where(side < 0.0, best, best + n)
        nearer = (touch[joint] & (to_run < dist[rows, best][:, None] - 1e-6)).any(axis=1)
        rows, best = rows[nearer], best[nearer]
        to[rows, best] = np.inf


def _straight_runs(
    ends: np.ndarray, outward: np.ndarray, owner: np.ndarray, touch: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """A label per wall: pieces end to end that run straight on share one; and each such joint's
    two ends, (joints, 2)."""
    n = touch.shape[1]
    joint, other = np.nonzero(touch)
    meet = other[:, None] + [0, n]
    onward = (
        np.hypot(*(ends[joint, None] - ends[meet]).transpose(2, 0, 1)) <= WALL_THICKNESS_M
    ) & (-(outward[joint, None] * outward[meet]).sum(axis=2) >= np.cos(np.radians(STRAIGHT_DEG)))
    # each runs on past the other's end: a tiny piece lying back alongside a wall's end doesn't
    far, own_far = (meet + n) % (2 * n), (joint + n) % (2 * n)
    onward &= ((ends[far] - ends[joint, None]) * outward[joint, None]).sum(axis=2) > 0
    onward &= ((ends[own_far, None] - ends[meet]) * outward[meet]).sum(axis=2) > 0
    pairs = onward.any(axis=1)
    graph = csr_matrix((np.ones(pairs.sum()), (owner[joint[pairs]], other[pairs])), shape=(n, n))
    row, col = np.nonzero(onward)
    joints = np.unique(np.sort(np.stack([joint[row], meet[row, col]], axis=1), axis=1), axis=0)
    return connected_components(graph)[1], joints.reshape(-1, 2)


def _drawn_in(
    layout: Layout,
    grid: Grid,
    walls: np.ndarray,
    labels: np.ndarray,
    held: np.ndarray,
    ids: list[int],
    walked: set[int],
    joined: np.ndarray,
) -> set[int]:
    """Of `ids`, the areas the user drew in: a cover, or a wall that is not an outline facing the
    markers. Loose strokes are forgiven only in `walked` areas, which the user is asked about.
    `joined`: per wall end (a then b ends), whether it sits on another wall."""
    ink = np.zeros(grid.shape, bool)
    for cover in layout.covers:
        _mark_polygon(ink, grid.cell_m, cover.points)
    drawn = {int(i) for i in np.unique(labels[ink]) if i in ids}
    to_held = distance_transform_edt(~held) * grid.cell_m
    # Loose strokes only take ink away, so only the whole walls' ink in an area is looked at again.
    ink = binary_dilation(walls) & (to_held > OUTLINE_REACH_M)
    ink &= np.isin(labels, [i for i in ids if i not in drawn])
    drawn |= {int(i) for i in np.unique(labels[ink]) if i not in walked}
    ink &= np.isin(labels, list(walked))
    if not ink.any():
        return drawn
    rooms = (labels > 0) & ~held & ~np.isin(labels, ids)  # cut off, not at the box's edge
    to_room, to_ink = (distance_transform_edt(~mask) * grid.cell_m for mask in (rooms, ink))
    # a wall cell reads as the ground next to it, so the cell behind a wall is never just wall
    apart, (rows, cols) = distance_transform_edt(labels == 0, return_indices=True)
    outside = np.where(apart <= 1.5, labels[rows, cols], 0)
    outside[~np.isin(outside, ids)] = 0
    pieces = _drawing(layout, grid, to_held, to_room, to_ink, outside, joined)
    if pieces is not None:
        drawing = np.zeros(grid.shape, bool)
        for a, b in pieces:
            _mark_capsule(drawing, grid.cell_m, a, b, WALL_THICKNESS_M / 2)
        ink &= binary_dilation(drawing)
    return drawn | {int(i) for i in np.unique(labels[ink])}


def _at(grid: Grid, field: np.ndarray, points: np.ndarray) -> np.ndarray:
    """The field's value in the cell under each point."""
    rows = np.clip((points[:, 1] / grid.cell_m).astype(int), 0, grid.shape[0] - 1)
    cols = np.clip((points[:, 0] / grid.cell_m).astype(int), 0, grid.shape[1] - 1)
    return field[rows, cols]


class _Walls:
    """The walls as arrays, each sampled every `STEP_M` or less along its straight wall."""

    def __init__(self, layout: Layout):
        self.a = np.array([w.a for w in layout.walls], float)
        self.b = np.array([w.b for w in layout.walls], float)
        self.d = self.b - self.a
        self.length = np.hypot(*self.d.T)
        self.unit = self.d / np.maximum(self.length, 1e-12)[:, None]
        self.t = [np.linspace(0.0, 1.0, _steps(n) + 1) for n in self.length]
        # (walls, walls): the sine of the angle between two walls, either way round
        self.sin = np.abs(np.outer(self.unit[:, 0], self.unit[:, 1]) - np.outer(*self.unit.T[::-1]))
        # per straight wall in pieces: its own samples' metres along it, and per piece each
        # sample's metres along it and which own sample it is (-1: the piece's end)
        self.pieced: list[tuple[np.ndarray, list[tuple[int, np.ndarray, np.ndarray]]]] = []
        done: set[int] = set()
        for i in range(len(self.a)):  # pieces of a straight wall take that wall's samples, and ends
            if i not in done and len(run := self.run(i)) > 1:
                done.update(j for j, _ in run)
                corners, arc, along = self._lattice(run)
                pieces = []
                for k, (j, ahead) in enumerate(run):
                    lo, hi = arc[2 * k], arc[2 * k + 1]
                    inside = np.flatnonzero((along > lo) & (along < hi))
                    t = np.concatenate([[0.0], (along[inside] - lo) / max(hi - lo, 1e-12), [1.0]])
                    near = np.abs(along[:, None] - [lo, hi])
                    ends = np.where(near.min(axis=0) <= 1e-9, near.argmin(axis=0), -1)
                    which = np.concatenate([ends[:1], inside, ends[1:]])
                    at = np.concatenate([[lo], along[inside], [hi]])
                    self.t[j] = t if ahead else 1.0 - t[::-1]
                    pieces.append((j, at if ahead else at[::-1], which if ahead else which[::-1]))
                self.pieced.append((along, pieces))

    def as_whole(self, loose: list[np.ndarray]) -> None:
        """Mark in `loose` each piece end whose straight wall's own samples either side of it
        (the nearest, on a piece) are marked either one: drawn whole, the wall is cut there. An
        end next to a sample in a gap at a joint is left as it is."""
        for along, pieces in self.pieced:
            seen, marked = np.zeros(len(along), bool), np.zeros(len(along), bool)
            for j, _, which in pieces:
                own = which >= 0
                seen[which[own]] = True
                np.logical_or.at(marked, which[own], loose[j][own])
            for j, at, which in pieces:
                for k in np.flatnonzero(which < 0):
                    before = max(int(np.searchsorted(along, at[k], side="right")) - 1, 0)
                    after = min(int(np.searchsorted(along, at[k], side="left")), len(along) - 1)
                    if seen[before] and seen[after]:
                        loose[j][k] |= marked[before] | marked[after]

    @cached_property
    def apart(self) -> np.ndarray:
        """(ends, ends), a ends then b ends: metres between two wall ends."""
        ends = np.concatenate([self.a, self.b])
        return np.hypot(*(ends[:, None, :] - ends[None]).transpose(2, 0, 1))

    @cached_property
    def onward(self) -> np.ndarray:
        """(ends, ends): two walls that meet end to end and run straight on."""
        owner = np.tile(np.arange(len(self.a)), 2)
        outward = np.concatenate([-self.unit, self.unit])
        straight = -(outward @ outward.T) >= np.cos(np.radians(STRAIGHT_DEG))
        return straight & (self.apart <= WALL_THICKNESS_M) & (owner[:, None] != owner[None])

    @cached_property
    def joints(self) -> tuple[np.ndarray, np.ndarray]:
        """Each pair of ends that meet and run straight on, once: (ends, the ends they meet)."""
        k, f = np.nonzero(np.triu(self.onward))
        return k, f

    @cached_property
    def segments(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The pieces, then the gap at each joint, which is wall too as drawn whole: (starts,
        vectors, the piece each belongs to)."""
        n = len(self.a)
        ends = np.concatenate([self.a, self.b])
        k, f = self.joints
        a, d = np.concatenate([self.a, ends[k]]), np.concatenate([self.d, ends[f] - ends[k]])
        return a, d, np.concatenate([np.arange(n), k % n])

    @cached_property
    def runs(self) -> np.ndarray:
        """A label per wall: pieces end to end that run straight on share one."""
        n = len(self.a)
        joint, other = np.nonzero(self.onward)
        pairs = csr_matrix((np.ones(len(joint)), (joint % n, other % n)), shape=(n, n))
        return connected_components(pairs)[1]

    def after(self, end: int, seen: set[int]) -> int | None:
        """The end where the run goes on from this end: the nearest, so no short piece is missed."""
        n = len(self.a)
        nxt = [k for k in np.flatnonzero(self.onward[end]) if k % n not in seen]
        return int(min(nxt, key=lambda k: self.apart[end, k])) if nxt else None

    def beyond(self, end: int, seen: set[int], upto: float = WALL_THICKNESS_M) -> float:
        """Metres the run goes on from this end, gaps at joints too, until past `upto`."""
        n, seen, gone = len(self.a), set(seen), 0.0
        while gone <= upto and (nxt := self.after(end, seen)) is not None:
            seen.add(nxt % n)
            gone += self.apart[end, nxt] + self.length[nxt % n]
            end = (nxt + n) % (2 * n)
        return gone

    @cached_property
    def linked(self) -> dict[int, int]:
        """End to end: two ends that run straight on and are each other's first choice; ends left
        over choose again among themselves. Every piece lies in one run whatever the order."""
        pairs: dict[int, int] = {}
        ends = np.flatnonzero(self.onward.any(axis=1))
        while True:
            free = np.ones(len(self.apart), bool)
            free[list(pairs)] = False
            near = {int(e): self._choice(e, free) for e in ends if free[e]}
            new = {e: k for e, k in near.items() if k is not None and near.get(k) == e}
            if not new:
                return pairs
            pairs.update(new)

    def _choice(self, end: int, free: np.ndarray) -> int | None:
        """The free end this end would link to: the nearest; of a tie, a piece turning least (up
        to `SAME_TURN_DEG`), then the one carrying the wall farthest on, then by coordinates."""
        row = np.where(self.onward[end] & free, self.apart[end], np.inf)
        ks = np.flatnonzero(np.isfinite(row))
        if not ks.size:
            return None
        n = len(self.a)
        ks = ks[row[ks] <= row[ks].min() + TIE_M]
        turn = np.degrees(np.arcsin(np.clip(self.sin[end % n, ks % n], 0.0, 1.0)))
        ks = ks[turn <= turn.min() + SAME_TURN_DEG]
        far = np.concatenate([self.b, self.a])  # the other end of each end's piece
        at = np.concatenate([self.a, self.b])[end]
        outward = -self.unit[end] if end < n else self.unit[end - n]
        reach = (far[ks] - at) @ outward
        ks = ks[reach >= reach.max() - TIE_M]
        return int(min(ks, key=lambda k: tuple(far[k])))

    def run(self, i: int) -> list[tuple[int, bool]]:
        """The straight run through wall i, end to end: (wall, whether the run goes a to b). The
        same run, the same way round, from any of its pieces."""
        n = len(self.a)
        run, seen, loop = [(i, True)], {i}, False
        for end, ahead in ((i + n, True), (i, False)):
            while not loop and (nxt := self.linked.get(end)) is not None:
                j, at_a = nxt % n, nxt < n
                if j in seen:
                    loop = j == i
                    break
                seen.add(j)
                if ahead:
                    run.append((j, at_a))
                else:
                    run.insert(0, (j, not at_a))
                end = j + n if at_a else j
        if loop:  # a closed run starts at its lowest piece, that piece drawn a to b
            first = min(range(len(run)), key=lambda k: tuple(self.a[run[k][0]]))
            run = run[first:] + run[:first]
            return run if run[0][1] else [(run[0][0], True), *((j, not a) for j, a in run[:0:-1])]
        start = (self.a if run[0][1] else self.b)[run[0][0]]
        stop = (self.b if run[-1][1] else self.a)[run[-1][0]]
        return run if tuple(start) <= tuple(stop) else [(j, not a) for j, a in run[::-1]]

    def sampled(self, run: list[tuple[int, bool]]) -> tuple[np.ndarray, np.ndarray]:
        """Points every `STEP_M` or less along a straight run as one wall, gaps at joints too, and
        the index in `run` of the piece each lies on or just past."""
        if len(run) == 1:  # a wall drawn whole keeps its own samples exactly
            i, t = run[0][0], self.t[run[0][0]]
            return self.a[i] + t[:, None] * self.d[i], np.zeros(len(t), int)
        corners, arc, along = self._lattice(run)
        seg = np.clip(np.searchsorted(arc, along, side="right") - 1, 0, len(corners) - 2)
        size = np.maximum(arc[seg + 1] - arc[seg], 1e-12)
        t = np.clip((along - arc[seg]) / size, 0.0, 1.0)[:, None]
        points = corners[seg] + t * (corners[seg + 1] - corners[seg])
        return points, seg // 2

    def _lattice(self, run: list[tuple[int, bool]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The run's piece ends in order, metres along it to each, and its samples' metres along."""
        ends = np.array([(self.a[j], self.b[j])[:: 1 if ahead else -1] for j, ahead in run])
        corners = ends.reshape(-1, 2)
        arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(corners, axis=0).T))])
        along = np.linspace(0.0, arc[-1], _steps(arc[-1]) + 1)
        return corners, arc, along


def _steps(length: float) -> int:
    """Steps of at most `STEP_M` along a length; a rounding error over a whole step is none."""
    return max(1, int(np.ceil(round(length / STEP_M, 6))))


def _drawing(
    layout: Layout,
    grid: Grid,
    to_held: np.ndarray,
    to_room: np.ndarray,
    to_ink: np.ndarray,
    outside: np.ndarray,
    joined: np.ndarray,
) -> list[tuple[Point, Point]] | None:
    """The walls near the ink less the strokes that are the outline after all: doubled lines,
    overshooting corners, the outline behind a room. None: nothing to take away. `to_*`: metres;
    `outside`: the label of the ground at the box's edge, else 0."""
    near_held = to_held <= OUTLINE_REACH_M
    walls = _Walls(layout)
    reach = WALL_THICKNESS_M + 2 * grid.cell_m
    points = np.concatenate([walls.a[i] + t[:, None] * walls.d[i] for i, t in enumerate(walls.t)])
    starts = np.cumsum([0] + [len(t) for t in walls.t[:-1]])
    chosen = np.flatnonzero(np.logical_or.reduceat(_at(grid, to_ink, points) <= reach, starts))
    loose = [np.zeros(len(t), bool) for t in walls.t]
    _doubled(walls, grid, near_held, loose, chosen)
    ends = np.concatenate([walls.a, walls.b])
    near = _at(grid, to_ink, ends) <= reach + OVERSHOOT_M
    _overshoots(walls, grid, near_held, loose, near & ~joined)
    bridged = _behind_rooms(walls, grid, to_held, to_room, outside, to_ink <= reach, chosen)
    if len(bridged):  # that outline, and a room's side walls standing on it, are not drawing
        for i in chosen:
            points = walls.a[i] + walls.t[i][:, None] * walls.d[i]
            apart = np.hypot(*(points[:, None, :] - bridged[None]).transpose(2, 0, 1))
            loose[i] |= apart.min(axis=1) <= BESIDE_M
    walls.as_whole(loose)
    if not any(loose[i].any() for i in chosen):
        return None
    pieces: list[tuple[Point, Point]] = []
    for i in chosen:
        t, off = walls.t[i], loose[i]
        edges = np.diff(np.concatenate([[True], off, [True]]).astype(np.int8))
        for start, stop in zip(
            np.flatnonzero(edges == -1), np.flatnonzero(edges == 1), strict=True
        ):
            a, b = walls.a[i] + t[start] * walls.d[i], walls.a[i] + t[stop - 1] * walls.d[i]
            pieces.append(((float(a[0]), float(a[1])), (float(b[0]), float(b[1]))))
    # the drawing runs on across the gap at a joint when it reaches both piece ends, as drawn whole
    n, ends = len(walls.a), np.concatenate([walls.a, walls.b])
    kept = np.concatenate(
        [[not loose[i][0] for i in range(n)], [not loose[i][-1] for i in range(n)]]
    )
    kept &= np.isin(np.tile(np.arange(n), 2), chosen)
    for k, f in zip(*walls.joints, strict=True):
        if kept[k] and kept[f] and np.hypot(*(ends[f] - ends[k])) > TIE_M:
            pieces.append(
                ((float(ends[k][0]), float(ends[k][1])), (float(ends[f][0]), float(ends[f][1])))
            )
    return pieces


def _doubled(
    walls: _Walls, grid: Grid, near_held: np.ndarray, loose: list[np.ndarray], which: np.ndarray
) -> None:
    """Mark the stretches of these walls that run alongside an outline wall: it drawn twice. The
    gap at a joint is that wall too."""
    a, d, of = walls.segments
    size = np.hypot(*d.T)
    unit = d / np.maximum(size, 1e-12)[:, None]
    lo, hi = np.minimum(a, a + d), np.maximum(a, a + d)
    for i in which:
        near = (lo <= hi[i] + DOUBLE_M).all(axis=1) & (hi >= lo[i] - DOUBLE_M).all(axis=1)
        sin = np.abs(walls.unit[i, 0] * unit[:, 1] - walls.unit[i, 1] * unit[:, 0])
        near &= (sin <= np.sin(np.radians(PARALLEL_DEG))) & (of != i)
        near[len(walls.a) :] &= size[len(walls.a) :] > TIE_M  # a rounding error is no gap
        points = walls.a[i] + walls.t[i][:, None] * walls.d[i]
        for j in np.flatnonzero(near):
            rel = points - a[j]
            t = rel @ d[j] / max(size[j] ** 2, 1e-12)
            apart = np.abs(rel[:, 0] * unit[j, 1] - rel[:, 1] * unit[j, 0])
            beside = (t >= 0) & (t <= 1) & (apart > WALL_THICKNESS_M) & (apart <= DOUBLE_M)
            if not beside.any():
                continue
            foot = a[j] + t[beside, None] * d[j]
            loose[i][np.flatnonzero(beside)[_at(grid, near_held, foot)]] = True


def _behind_rooms(
    walls: _Walls,
    grid: Grid,
    to_held: np.ndarray,
    to_room: np.ndarray,
    outside: np.ndarray,
    inked: np.ndarray,
    which: np.ndarray,
) -> np.ndarray:
    """The points on the inked stretches of these walls with a room right beside them and outside
    ground behind, where their straight run is the outline beside the room on at least one side."""
    done: set[int] = set()
    found = [np.zeros((0, 2))]
    for i in which:
        if i in done:
            continue
        run = walls.run(int(i))
        done.update(j for j, _ in run)
        points, piece = walls.sampled(run)
        owner = np.array([j for j, _ in run])[piece]
        ahead = np.array([a for _, a in run])[piece]
        # one side of the whole run, whichever way each piece was drawn
        normal = walls.unit[owner][:, ::-1] * [-1.0, 1.0] * np.where(ahead, 1.0, -1.0)[:, None]
        along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
        ink = _at(grid, inked, points)
        bridged = np.zeros(len(points), bool)
        for side in (1.0, -1.0):  # the same test on both sides: the stroke's direction can't matter
            beside = points + side * BESIDE_M * normal
            behind = _at(grid, outside, points - side * BESIDE_M * normal)
            held = _at(grid, to_held, beside) == 0
            room = ink & (_at(grid, to_room, beside) <= grid.cell_m)  # past a side wall's cells
            for region in np.unique(behind[room & (behind > 0)]):
                flank = _long(held & (behind == region), along)  # the outline: same ground behind
                before = np.logical_or.accumulate(flank)
                after = np.logical_or.accumulate(flank[::-1])[::-1]
                bridged |= room & (behind == region) & (before | after)
        found.append(points[bridged])
    return np.concatenate(found)


def _long(mask: np.ndarray, along: np.ndarray) -> np.ndarray:
    """The stretches of `mask` that run at least `MIN_OUTLINE_M` along the run."""
    edges = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    out = np.zeros_like(mask)
    for start, stop in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True):
        if along[stop - 1] - along[start] >= MIN_OUTLINE_M:
            out[start:stop] = True
    return out


def _overshoots(
    walls: _Walls, grid: Grid, near_held: np.ndarray, loose: list[np.ndarray], free: np.ndarray
) -> None:
    """Mark each of the `free` wall ends (a then b ends) that runs on at most `OVERSHOOT_M` past
    a junction, over pieces end to end."""
    if not free.any():
        return
    n = len(walls.a)
    ends = np.concatenate([walls.a, walls.b])
    owner = np.tile(np.arange(n), 2)
    k, f = walls.joints
    a, d, of = walls.segments
    size = np.hypot(*d.T)
    rel = ends[:, None, :] - a[None]
    raw = (rel * d[None]).sum(axis=2) / np.maximum(size**2, 1e-12)
    t = np.clip(raw, 0.0, 1.0)
    dist = np.hypot(*(rel - t[..., None] * d[None]).transpose(2, 0, 1))
    skew = (walls.sin[:, of] > np.sin(np.radians(STRAIGHT_DEG))) & (size > 1e-9)  # (walls, segs)
    # junctions: another wall, not straight on, ends on the segment (t) or crosses it. A joint is
    # no wall's end, and on a gap only a foot within it counts: its ends are the pieces'.
    off = (raw < 0.0) | (raw > 1.0)
    near = (dist <= WALL_THICKNESS_M) & skew[owner] & ~walls.onward.any(axis=1)[:, None]
    near[:, n:] &= ~off[:, n:]
    near[np.arange(2 * n), owner] = False
    t = np.where(near, t, np.nan)
    _feet_past_joints(walls, t, off, of)
    crossed = _crossings(a, d, a, d, skew[of])
    at = np.concatenate([t.T, crossed], axis=1)  # (segments, junctions) where along, 0 to 1
    # only a corner of the outline counts: a crossing out in the open is drawing (a + cover)
    row, col = np.nonzero(np.isfinite(at))
    spot = a[row] + at[row, col][:, None] * d[row]
    out = ~_at(grid, near_held, spot)
    at[row[out], col[out]] = np.nan
    with np.errstate(invalid="ignore"):
        lo, hi = np.nanmin(at, axis=1, initial=np.inf), np.nanmax(at, axis=1, initial=-np.inf)
    # metres from each end to the nearest junction on its piece, or in the gap past its far end
    first = np.concatenate([lo[:n], 1.0 - hi[:n]]) * np.tile(walls.length, 2)
    found = np.isfinite(lo[n:])
    k, f, lo, hi, size = k[found], f[found], lo[n:][found], hi[n:][found], size[n:][found]
    np.minimum.at(first, (k + n) % (2 * n), walls.length[owner[k]] + lo * size)
    np.minimum.at(first, (f + n) % (2 * n), walls.length[owner[f]] + (1.0 - hi) * size)
    for start in np.flatnonzero(free):
        path, walked, end, seen = [], 0.0, start, set()
        while walked <= OVERSHOOT_M:
            i, at_a = owner[end], end < n
            other = end + n if at_a else end - n
            seen.add(i)
            # the run must go on past the junction: a short spur ending on a corner is drawing
            # metres the piece runs on past the junction; below 0 for a junction in the gap past it
            left = walls.length[i] - first[end]
            if walked + first[end] <= OVERSHOOT_M + 1e-6 and (
                left + walls.beyond(other, seen, WALL_THICKNESS_M - left) > WALL_THICKNESS_M
            ):
                for j, from_a, upto in [*path, (i, at_a, first[end])]:
                    along = (walls.t[j] if from_a else 1.0 - walls.t[j]) * walls.length[j]
                    loose[j] |= along <= upto + 1e-9
                break
            path.append((i, at_a, walls.length[i]))
            if (nxt := walls.after(other, seen)) is None:
                break
            walked += walls.length[i] + walls.apart[other, nxt]
            end = nxt


def _feet_past_joints(walls: _Walls, t: np.ndarray, off: np.ndarray, of: np.ndarray) -> None:
    """Rule out, in `t` (ends, segments), each foot clipped to a piece's end that lies within
    another piece or gap of the same straight wall: as drawn whole, the junction is there."""
    n = len(walls.a)
    run = walls.runs[of]
    within = csr_matrix(np.isfinite(t) & ~off)
    by_run = csr_matrix((np.ones(len(run)), (np.arange(len(run)), run)))
    elsewhere = (within @ by_run).toarray() > 0  # (ends, runs)
    e, i = np.nonzero(np.isfinite(t[:, :n]) & off[:, :n])
    drop = elsewhere[e, run[i]]
    t[e[drop], i[drop]] = np.nan


def _crossings(
    a: np.ndarray, d: np.ndarray, p: np.ndarray, e: np.ndarray, skew: np.ndarray
) -> np.ndarray:
    """(segments a by d, segments p by e): where along the first the second crosses it, 0 to 1,
    else nan; only where `skew`."""
    rel = p[None] - a[:, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        denom = np.outer(d[:, 0], e[:, 1]) - np.outer(d[:, 1], e[:, 0])
        s = (rel[..., 0] * e[None, :, 1] - rel[..., 1] * e[None, :, 0]) / denom
        u = (rel[..., 0] * d[:, None, 1] - rel[..., 1] * d[:, None, 0]) / denom
    tol = 1e-6 / np.maximum(np.hypot(*e.T), 1e-12)  # pieces meeting right on a wall cross it
    return np.where(skew & (s >= 0) & (s <= 1) & (u >= -tol) & (u <= 1 + tol), s, np.nan)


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
