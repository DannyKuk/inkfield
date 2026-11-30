"""The map's open edges: where walk ground runs to the map area's box with no wall between."""

import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy.ndimage import binary_dilation, label

from app.layout import Layout
from app.rules.config import Config, load_config
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule
from app.rules.map_area import MAP_MARGIN_M, _box, _reached, _wall_ends, cut_off_ground, map_area

Point = tuple[float, float]

STEP_M = 0.05  # the walk along the box's line, looking for the wall that ends an edge
ON_LINE_M = 0.05  # a wall end this close to the line already meets the fence
RING_GAP_M = 1.0  # an edge whose cells leave no larger gap along the line goes all the way round


@dataclass(frozen=True)
class Edge:
    """One open edge: the fence's line through `points` (a closed loop when `ring`)."""

    points: tuple[Point, ...]
    ring: bool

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
        for i in range(4):
            (ax, ay), (bx, by) = self.corners[i], self.corners[(i + 1) % 4]
            side = self.sides[i]
            t = 0.0 if not side else ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / side**2
            t = min(max(t, 0.0), 1.0)
            d = math.dist(p, (ax + (bx - ax) * t, ay + (by - ay) * t))
            if d < best[1]:
                best = (float(self.starts[i] + t * side), d)
        return best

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
    one doesn't hide it. A closing gap (#260's) is not one: its ground off the map is in the box."""
    config = config or load_config()
    max_gap = config["map_area"]["max_gap_m"]
    on_map = map_area(layout, Grid.from_layout(layout), config)
    alone = layout.model_copy(update={"covers": []})
    grid = Grid.from_layout(alone).with_blocked(~on_map)
    line = _line(layout)
    if layout.walls:
        outside = ~_box(layout, grid)
    else:
        outside = np.zeros(grid.shape, bool)
    beside = binary_dilation(np.pad(outside, 1, constant_values=True), np.ones((3, 3), bool))
    beside = beside[1:-1, 1:-1]
    reached = _reached(layout, grid)
    grid, reached, closings = _closings(layout, grid, reached, beside, line, max_gap, config)
    cells = reached & beside
    labels, n = label(cells, np.ones((3, 3), bool))
    edges = []
    for i in range(1, n + 1):
        rows, cols = np.nonzero(labels == i)
        centres = np.stack([(cols + 0.5) * grid.cell_m, (rows + 0.5) * grid.cell_m], axis=1)
        edge = _edge(layout, line, centres, closings)
        if edge is not None:
            edges.append(edge)
    return sorted(edges, key=lambda e: -e.length_m)


def _line(layout: Layout) -> _Line:
    """The fence's line: through the outermost wall end or marker, kept a fence inside the sheet."""
    width, depth = layout.size_m
    if layout.walls:
        m = layout.markers
        pts = [p for w in layout.walls for p in (w.a, w.b)] + [m.spawn_a, m.spawn_b, m.objective]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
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
) -> tuple[Grid, np.ndarray, list[tuple[Point, Point]]]:
    """Close each free wall end within `max_gap` of the line to it when ground at the edge is then
    reached no more: a strip behind the outline. Ground the user is asked about stays."""
    if not layout.walls:
        return grid, reached, []
    ends = _wall_ends(layout)
    asked = np.zeros(grid.shape, bool)
    for cut in cut_off_ground(layout, Grid.from_layout(layout), config):
        asked |= cut.region
    found: list[tuple[float, Point, Point]] = []
    for end in ends.ends[~ends.joined]:
        p = (float(end[0]), float(end[1]))
        s, d = line.project(p)
        if ON_LINE_M < d <= max_gap:
            found.append((d, p, line.at(s)))
    closings = []
    for _, p, foot in sorted(found):
        mark = np.zeros(grid.shape, bool)
        _mark_capsule(mark, grid.cell_m, p, foot, WALL_THICKNESS_M / 2)
        after = _reached(layout, grid.with_blocked(mark))
        lost = reached & ~after & ~mark
        if (lost & beside).any() and not (lost & asked).any():
            grid, reached = grid.with_blocked(mark), after
            closings.append((p, foot))
    return grid, reached, closings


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


def _to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2 if length2 else 0.0
    t = max(0.0, min(1.0, t))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))
