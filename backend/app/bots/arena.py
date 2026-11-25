"""The arena bots play on: walk grid, sight, cover, the lanes each team walks.

Port of the spike's `Map` (docs/spikes/2026-11-sketch3d/bots.py) onto the metre layout. Reused from
`app.rules`: the 0.5 m walk grid and its move graph (`Grid`) and exact line of sight (`Sight`).
Added here, because the rules layer does not offer it: sealing the map at the convex hull of its
walls, a low-cover mask, cost-weighted distance fields and the lanes.

Cells are (row, col) as in `Grid`; a cell is also a flat index `row * cols + col`. Positions are
metres (x, y), origin top-left, y down. All distances are float64 metres.
"""

import math
from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.sparse.csgraph import dijkstra

from app.layout import Layout
from app.rules.grid import Grid, point_in_polygon
from app.rules.sight import Sight

HULL_MARGIN_M = 0.5  # the hull's own border counts as inside
COVER_REACH_M = 1.2  # a cell this close to a low cover (or inside it) is "next to cover"
SPAWN_CLEAR_CELLS = 3  # the spike cleared 3 cells around spawns and the objective
HOLD_RANGE_M = (5.0, 15.0)  # an anchor holds a spot this far from the objective
HOLD_CANDIDATES = 400
HOLD_LANE_SAMPLES = 25
HOLD_SIGHT_RANGE_M = 45.0  # hold spots are scored by what they see within this range

Point = tuple[float, float]


@dataclass(frozen=True)
class Lane:
    """A route as cells: flat indices, cell-centre points and metres walked up to each cell."""

    cells: tuple[int, ...]
    xy: tuple[Point, ...]
    along_m: tuple[float, ...]

    @property
    def length_m(self) -> float:
        return self.along_m[-1]


class Arena:
    """Everything a round reads. Build it once per layout; it is read-only during rounds except
    for a line-of-sight cache."""

    def __init__(self, layout: Layout):
        self.layout = layout
        base = Grid.from_layout(layout)
        self.rows, self.cols = base.shape
        blocked = base.blocked | ~_hull_mask(layout, base)  # True = cannot stand there
        self.cover = _cover_mask(layout, base)  # True = next to low cover
        self.spawn = {
            "A": base.cell_of(layout.markers.spawn_a),
            "B": base.cell_of(layout.markers.spawn_b),
        }
        self.x = base.cell_of(layout.markers.objective)
        for r, c in (*self.spawn.values(), self.x):
            blocked[max(0, r - SPAWN_CLEAR_CELLS) : r + SPAWN_CLEAR_CELLS + 1,
                    max(0, c - SPAWN_CLEAR_CELLS) : c + SPAWN_CLEAR_CELLS + 1] = False  # fmt: skip
        self.grid = Grid(base.size_m, base.cell_m, blocked)
        self.blocked = blocked
        self.sight = Sight.from_layout(layout, self.grid)
        self.centres = self.grid.centres.reshape(-1, 2)
        self.x_xy = self.xy(self.x)
        self._los: dict[tuple[int, int], bool] = {}
        self._prepare()

    # cells and points
    def index(self, cell: tuple[int, int]) -> int:
        return cell[0] * self.cols + cell[1]

    def xy(self, cell: tuple[int, int] | int) -> Point:
        i = cell if isinstance(cell, int) else self.index(cell)
        return float(self.centres[i, 0]), float(self.centres[i, 1])

    def los(self, a: int, b: int) -> bool:
        """Can the cell centres a and b (flat indices) see each other? Cached, symmetric."""
        key = (a, b) if a <= b else (b, a)
        seen = self._los.get(key)
        if seen is None:
            seen = self._los[key] = self.sight.visible(self.xy(a), self.xy(b))
        return seen

    # distance fields and routes
    def field(self, goal: tuple[int, int], cost: np.ndarray) -> np.ndarray:
        """Cost-weighted walking distance from goal to every cell, (rows, cols) float64. Entering a
        cell costs its step length in metres times `cost` there, so `cost == 1` is plain metres."""
        graph = self.grid.walk_graph.copy()
        graph.data = graph.data * cost.ravel()[graph.indices]
        return dijkstra(graph, directed=True, indices=self.index(goal)).reshape(
            self.rows, self.cols
        )

    def descend(self, field: np.ndarray, start: tuple[int, int]) -> Lane:
        """Walk downhill on a field from start to its goal (or as far as it goes)."""
        cells, cell = [start], start
        for _ in range(self.rows * self.cols):
            if field[cell] == 0:
                break
            best = min(self._neighbours(cell), key=lambda n: field[n], default=cell)
            if not field[best] < field[cell]:
                break
            cells.append(best)
            cell = best
        return self._lane(cells)

    def _neighbours(self, cell: tuple[int, int]):
        r, c = cell
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                n = (r + dr, c + dc)
                if (dr or dc) and 0 <= n[0] < self.rows and 0 <= n[1] < self.cols:
                    if dr and dc and (self.blocked[r, c + dc] or self.blocked[r + dr, c]):
                        continue  # no corner cutting, same rule as the walk grid
                    yield n

    def _lane(self, cells: list[tuple[int, int]]) -> Lane:
        xy = tuple(self.xy(c) for c in cells)
        along = [0.0]
        for p, q in zip(xy, xy[1:], strict=False):
            along.append(along[-1] + math.dist(p, q))
        return Lane(tuple(self.index(c) for c in cells), xy, tuple(along))

    # lanes
    @cached_property
    def open(self) -> np.ndarray:
        """Share of a symmetric probe pattern each cell can see (0 = hidden, 1 = wide open)."""
        R, C = self.rows - 1, self.cols - 1
        base = [
            (round(R * fy), round(C * fx)) for fy in (0.15, 0.35) for fx in (0.08, 0.2, 0.32, 0.44)
        ]
        probes = {
            (y, x) for y, x in base for y, x in ((y, x), (y, C - x), (R - y, x), (R - y, C - x))
        }
        probes = sorted(p for p in probes if not self.blocked[p])
        vis = np.zeros((self.rows, self.cols))
        for p in probes:
            vis += self.sight.visible_cells(self.xy(p))
        return vis / max(1, len(probes))

    def _prepare(self) -> None:
        base = np.ones((self.rows, self.cols))
        careful = base + 2.0 * self.open
        f0 = self.field(self.x, base)
        f1 = self.field(self.x, careful)
        self.lanes: dict[str, dict] = {}
        self.static_path_m: dict[str, float] = {}
        for team in "AB":
            p0 = self.descend(f0, self.spawn[team])
            p1 = self.descend(f1, self.spawn[team])
            near0 = np.zeros(self.blocked.shape, bool)
            for i in p0.cells:
                y, x = divmod(i, self.cols)
                near0[max(0, y - 8) : y + 9, max(0, x - 8) : x + 9] = True
            flank_cost = base + 4.0 * near0 + 1.0 * self.open
            p2 = self.descend(self.field(self.x, flank_cost), self.spawn[team])
            hold = self._hold_spot(team, p0, f0)
            ph = self.descend(self.field(hold, careful), self.spawn[team])
            ph_to_x = self.descend(f1, hold)
            self.lanes[team] = {0: p0, 1: p1, 2: p2, "hold": ph, "hold_to_x": ph_to_x}
            self.static_path_m[team] = round(float(f0[self.spawn[team]]), 1)

    def _hold_spot(self, team: str, own_lane: Lane, f0: np.ndarray) -> tuple[int, int]:
        enemy = "B" if team == "A" else "A"
        enemy_lane = self.descend(f0, self.spawn[enemy])
        mine, theirs, goal = (
            np.array(self.xy(c)) for c in (self.spawn[team], self.spawn[enemy], self.x)
        )
        free = np.argwhere(~self.blocked)
        pts = self.centres[free[:, 0] * self.cols + free[:, 1]]
        near_x = np.hypot(*(pts - goal).T)
        keep = (near_x >= HOLD_RANGE_M[0]) & (near_x <= HOLD_RANGE_M[1])
        keep &= np.hypot(*(pts - mine).T) < np.hypot(*(pts - theirs).T)
        cand = [(int(r), int(c)) for r, c in free[keep]]
        if not cand:
            return divmod(own_lane.cells[len(own_lane.cells) * 2 // 3], self.cols)
        cand = cand[:: max(1, len(cand) // HOLD_CANDIDATES)]  # deterministic thinning
        step = max(1, len(enemy_lane.cells) // HOLD_LANE_SAMPLES)
        sample = np.array(enemy_lane.xy[::step])

        def score(c: tuple[int, int]) -> float:
            p = np.array(self.xy(c))
            near = np.hypot(*(sample - p).T) < HOLD_SIGHT_RANGE_M
            view = int(self.sight.visible_from(self.xy(c), sample[near]).sum())  # one call per spot
            return view + 3 * self.cover[c] - 4 * self.open[c]

        return max(cand, key=score)


def _hull_mask(layout: Layout, grid: Grid) -> np.ndarray:
    """Cells inside the convex hull of the wall ends: the map is sealed there, so a gap in the
    drawn outline does not let bots walk out (the spike did the same)."""
    pts = sorted({p for w in layout.walls for p in (w.a, w.b)})
    if len(pts) < 3:
        return np.ones(grid.shape, bool)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[Point] = []
    upper: list[Point] = []
    for q in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
            lower.pop()
        lower.append(q)
    for q in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
            upper.pop()
        upper.append(q)
    hull = lower[:-1] + upper[:-1]
    xs, ys = grid.centres[..., 0], grid.centres[..., 1]
    inside = point_in_polygon(xs, ys, hull)
    for i, a in enumerate(hull):
        inside |= _segment_distance(xs, ys, a, hull[i - 1]) <= HULL_MARGIN_M
    return inside


def _cover_mask(layout: Layout, grid: Grid) -> np.ndarray:
    xs, ys = grid.centres[..., 0], grid.centres[..., 1]
    out = np.zeros(grid.shape, bool)
    for cover in layout.covers:
        if cover.height != "low":
            continue
        out |= point_in_polygon(xs, ys, cover.points)
        for i, a in enumerate(cover.points):
            out |= _segment_distance(xs, ys, a, cover.points[i - 1]) <= COVER_REACH_M
    return out


def _segment_distance(px, py, a: Point, b: Point) -> np.ndarray:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = np.clip(((px - a[0]) * dx + (py - a[1]) * dy) / length2, 0, 1) if length2 else 0.0
    return np.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))
