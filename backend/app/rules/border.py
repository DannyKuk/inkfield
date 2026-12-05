"""The map's open edges: where walk ground runs to the map area's box with no wall between."""

import dataclasses
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise

import numpy as np
from scipy.ndimage import binary_dilation, label

from app.layout import Layout
from app.rules.config import Config, load_config
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule
from app.rules.map_area import (
    MAP_MARGIN_M,
    _box,
    _reached,
    _wall_ends,
    box_line,
    cut_off_ground,
    map_area,
    open_gaps,
)
from app.rules.snap import snapped

Point = tuple[float, float]

STEP_M = 0.05  # the walk along the box's line, looking for the wall that ends an edge
ON_LINE_M = 0.05  # a wall end this close to the line already meets the fence
RING_GAP_M = 1.0  # an edge whose cells leave no larger gap along the line goes all the way round
TIE_M = 1e-6  # a wall end this much nearer one side is as far from both: it closes to each
TIE_FEET_M = 0.01  # two feet nearer than this are one closing (an end past a corner of the line)


@dataclass(frozen=True)
class Edge:
    """One open edge: the fence's line through `points` (a closed loop when `ring`)."""

    points: tuple[Point, ...]
    ring: bool
    cells: tuple[tuple[int, int], ...] = field(default=(), compare=False)  # its walk cells

    @property
    def length_m(self) -> float:
        pts = [*self.points, self.points[0]] if self.ring else list(self.points)
        return sum(math.dist(p, q) for p, q in pairwise(pts))

    @property
    def segments(self) -> list[tuple[Point, Point]]:
        pts = [*self.points, self.points[0]] if self.ring else list(self.points)
        return list(pairwise(pts))


class _Line:
    """The box's centre line as a loop: top, right, bottom, left; `s` runs along it."""

    def __init__(self, x0: float, y0: float, x1: float, y1: float):
        self.corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        self.sides = [x1 - x0, y1 - y0, x1 - x0, y1 - y0]
        self.starts = np.cumsum([0.0, *self.sides[:-1]])
        self.length = float(sum(self.sides))

    def at(self, s: float) -> Point:
        s %= self.length
        i = min(int(np.searchsorted(self.starts, s, side="right")) - 1, 3)
        (ax, ay), (bx, by) = self.corners[i], self.corners[(i + 1) % 4]
        t = (s - self.starts[i]) / self.sides[i] if self.sides[i] else 0.0
        return (round(float(ax + (bx - ax) * t), 3), round(float(ay + (by - ay) * t), 3))

    def project(self, p: Point) -> tuple[float, float]:
        """(s of the nearest point on the line, metres to it)."""
        best = (0.0, math.inf)
        for s, d in self._sides(p):
            if d < best[1]:
                best = (s, d)
        return best

    def _sides(self, p: Point) -> list[tuple[float, float]]:
        """(s, metres) of the nearest point on each side, top first."""
        out = []
        for i in range(4):
            (ax, ay), (bx, by) = self.corners[i], self.corners[(i + 1) % 4]
            side = self.sides[i]
            t = 0.0 if not side else ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / side**2
            t = min(max(t, 0.0), 1.0)
            d = math.dist(p, (ax + (bx - ax) * t, ay + (by - ay) * t))
            out.append((float(self.starts[i] + t * side), d))
        return out

    def feet(self, p: Point) -> tuple[float, list[Point]]:
        """(metres to the line, the foot on each side that near within `TIE_M`)."""
        s, d = self.project(p)
        feet = [self.at(s)]
        for t, e in self._sides(p):
            foot = self.at(t)
            if e - d <= TIE_M and all(math.dist(foot, f) > TIE_FEET_M for f in feet):
                feet.append(foot)
        return d, feet

    def corners_between(self, s0: float, s1: float) -> list[Point]:
        """The corners passed going forward from s0 to s1 (s1 may be past one lap's end)."""
        out = []
        for k in range(-4, 12):
            c = self.starts[k % 4] + self.length * (k // 4)
            if s0 < c < s1:
                out.append(self.corners[k % 4])
        return out


def open_edges(layout: Layout, config: Config | None = None) -> list[Edge]:
    """Every open edge on the box, longest first; found with the walls alone, so a fence along
    one doesn't hide it. A closed gap is not one, nor ground its closing already shuts off."""
    config = config or load_config()
    key = snapped(layout).model_dump_json()
    return list(_open_edges(key, json.dumps(config, sort_keys=True)))


@lru_cache(maxsize=16)
def _open_edges(layout_json: str, config_json: str) -> tuple[Edge, ...]:
    """Cached per layout: the Openings step, the scene and the props each ask for the same map."""
    config = json.loads(config_json)
    max_gap = config["map_area"]["max_gap_m"]
    alone = Layout.model_validate_json(layout_json).model_copy(update={"covers": []})
    base = Grid.from_layout(alone)
    on_map = map_area(alone, base, config)
    grid = base.with_blocked(~on_map)
    if alone.walls:  # a hole a gap's closing shuts is the gap's: one hole, one card, one barrier
        shut = np.zeros(grid.shape, bool)
        for a, b in open_gaps(alone, base, ~on_map, max_gap):
            _mark_capsule(shut, grid.cell_m, a, b, WALL_THICKNESS_M / 2)
        grid = grid.with_blocked(shut)
    line = _line(alone)
    outside = ~_box(alone, grid) if alone.walls else np.zeros(grid.shape, bool)
    beside = binary_dilation(np.pad(outside, 1, constant_values=True), np.ones((3, 3), bool))
    beside = beside[1:-1, 1:-1]
    reached = _reach(alone, grid)
    grid, reached, closings, strips = _closings(alone, grid, reached, beside, line, max_gap, config)
    labels, n = label(reached & beside, np.ones((3, 3), bool))
    edges = []
    for i in range(1, n + 1):
        rows, cols = np.nonzero(labels == i)
        centres = np.stack([(cols + 0.5) * grid.cell_m, (rows + 0.5) * grid.cell_m], axis=1)
        edge = _edge(alone, line, centres, closings)
        if edge is not None:
            cells = tuple(zip(rows.tolist(), cols.tolist(), strict=True))
            edges.append(dataclasses.replace(edge, cells=cells))
    used = {p for e in edges for p in e.points}
    for (end, foot), lost in zip(closings, strips, strict=True):
        if end not in used:  # it alone shuts its strip: an edge of its own
            rows, cols = np.nonzero(lost)
            cells = tuple(zip(rows.tolist(), cols.tolist(), strict=True))
            edges.append(Edge((end, foot), ring=False, cells=cells))
    return tuple(sorted(edges, key=lambda e: -e.length_m))


def barrier_lines(
    layout: Layout, grid: Grid, on_map: np.ndarray, config: Config
) -> list[tuple[Point, Point]]:
    """Where the scene's invisible barrier stands: each closed gap's closing, then every open
    edge's segments. `grid` and `on_map`: the layout's walk grid and map area."""
    layout = snapped(layout)
    lines = [*one_per_hole(open_gaps(layout, grid, ~on_map, config["map_area"]["max_gap_m"]))]
    return lines + [seg for e in open_edges(layout, config) for seg in e.segments]


def at_the_box(layout: Layout) -> np.ndarray:
    """(rows, cols) bool: cells the markers walk to (covers count) beside ground off the box."""
    grid = Grid.from_layout(layout)
    walk = _reached(layout, grid.with_blocked(~map_area(layout, grid)))
    outside = ~_box(layout, grid) if layout.walls else np.zeros(grid.shape, bool)
    beside = binary_dilation(np.pad(outside, 1, constant_values=True), np.ones((3, 3), bool))
    return walk & beside[1:-1, 1:-1]


def box_corners(layout: Layout) -> list[Point]:
    """The corners of the fence's line, from the layout as it is."""
    return list(_line(layout).corners)


def _line(layout: Layout) -> _Line:
    """The fence's line: through the outermost wall end or marker, kept a fence inside the sheet."""
    width, depth = layout.size_m
    if layout.walls:
        x0, y0, x1, y1 = box_line(layout)
    else:
        x0, y0, x1, y1 = 0.0, 0.0, width, depth
    lo = MAP_MARGIN_M
    return _Line(max(x0, lo), max(y0, lo), min(x1, width - lo), min(y1, depth - lo))


def _closings(
    layout: Layout,
    grid: Grid,
    reached: np.ndarray,
    beside: np.ndarray,
    line: _Line,
    max_gap: float,
    config: Config,
) -> tuple[Grid, np.ndarray, list[tuple[Point, Point]], list[np.ndarray]]:
    """Close each free wall end within `max_gap` of the line to it, nearest first, when ground at
    the edge is then reached no more: a strip behind the outline. Ground the user is asked about
    stays. A closing over ground nobody reaches can't cut anything off, so it isn't walked.
    An end as far from two sides closes to each, the foot with the smaller coordinates first."""
    if not layout.walls:
        return grid, reached, [], []
    ends = _wall_ends(layout)
    found: list[tuple[float, Point, Point]] = []
    for end in ends.ends[~ends.joined]:
        p = (float(end[0]), float(end[1]))
        d, feet = line.feet(p)
        if ON_LINE_M < d <= max_gap:
            found += [(d, p, foot) for foot in feet]
    asked: np.ndarray | None = None
    closings: list[tuple[Point, Point]] = []
    strips: list[np.ndarray] = []
    for _, p, foot in sorted(found):
        mark = np.zeros(grid.shape, bool)
        _mark_capsule(mark, grid.cell_m, p, foot, WALL_THICKNESS_M / 2)
        if not (mark & reached).any():
            continue
        after = _reach(layout, grid.with_blocked(mark))
        lost = reached & ~after & ~mark
        if not (lost & beside).any():
            continue
        if asked is None:
            asked = np.zeros(grid.shape, bool)
            for cut in cut_off_ground(layout, Grid.from_layout(layout), config):
                asked |= cut.region
        if not (lost & asked).any():
            grid, reached = grid.with_blocked(mark), after
            closings.append((p, foot))
            strips.append(lost & beside)
    return grid, reached, closings, strips


def _reach(layout: Layout, grid: Grid) -> np.ndarray:
    """`_reached` by labelling: walks never cut corners, so its areas are 4-connected ones."""
    pieces, _ = label(~grid.blocked)
    m = layout.markers
    cells = [grid.nearest_walkable(q) for q in (m.spawn_a, m.spawn_b, m.objective)]
    return np.isin(pieces, [pieces[c] for c in cells if c is not None])


def _edge(
    layout: Layout, line: _Line, centres: np.ndarray, closings: list[tuple[Point, Point]]
) -> Edge | None:
    """The fence's line for one stretch of edge cells, run on to the wall at each end."""
    s = np.sort([line.project((float(x), float(y)))[0] for x, y in centres])
    gaps = np.diff(np.concatenate([s, [s[0] + line.length]]))
    k = int(np.argmax(gaps))
    if gaps[k] <= RING_GAP_M:
        return Edge(tuple(line.corners), ring=True)
    start, end = float(s[(k + 1) % len(s)]), float(s[k])
    if end < start:
        end += line.length
    walls = [(w.a, w.b) for w in layout.walls]
    s0, before = _run_on(line, start, -1, walls, closings)
    s1, after = _run_on(line, end, 1, walls, closings)
    if s1 <= s0:
        return None
    pts = [*before, line.at(s0), *line.corners_between(s0, s1), line.at(s1), *after]
    tidy = [p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > STEP_M]
    return Edge(tuple(tidy), ring=False) if len(tidy) > 1 else None


def _run_on(
    line: _Line,
    s: float,
    way: int,
    walls: list[tuple[Point, Point]],
    closings: list[tuple[Point, Point]],
) -> tuple[float, list[Point]]:
    """From an edge's last cell along the line until it meets a wall or a closing's foot (then on
    to the wall end); at most a closing's length. Returns s there and the points past it."""
    limit = 4.0 / STEP_M
    for k in range(int(limit) + 1):
        t = s + way * k * STEP_M
        p = line.at(t)
        for end, foot in closings:
            if math.dist(p, foot) <= STEP_M:
                return t, [end]
        if any(_to_segment(p, a, b) <= WALL_THICKNESS_M / 2 for a, b in walls):
            return t, []
    return s + way * (MAP_MARGIN_M + 0.05), []


def one_per_hole(gaps: Sequence[tuple[Point, Point]]) -> list[tuple[Point, Point]]:
    """The gaps widest first, each opening once: both its free ends can close it, the ends
    swapped. Two closings are one hole only when both ends match, not when they just meet."""
    kept: list[tuple[Point, Point]] = []
    for a, b in sorted(gaps, key=lambda g: -math.dist(*g)):
        if not any(
            (math.dist(a, c) <= ON_LINE_M and math.dist(b, d) <= ON_LINE_M)
            or (math.dist(a, d) <= ON_LINE_M and math.dist(b, c) <= ON_LINE_M)
            for c, d in kept
        ):
            kept.append((a, b))
    return kept


def _to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2 if length2 else 0.0
    t = max(0.0, min(1.0, t))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))
