"""The arena bots play on: walk grid, sight, cover and the lanes each team walks.

Cells are (row, col) as in `Grid`, or a flat index `row * cols + col`; positions are metres.
"""

import copy
import math
from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.sparse.csgraph import dijkstra

from app.layout import Layout
from app.rules.grid import Grid, point_in_polygon
from app.rules.map_area import map_area
from app.rules.sight import Sight

COVER_REACH_M = 1.2  # a cell this close to a low cover (or inside it) is "next to cover"
COVER_STEP_M = 3.0  # a bot in a fight uses cover cells this far away (walking) that see its shooter
SPAWN_CLEAR_CELLS = 3  # cells cleared around spawns and the objective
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
    """Everything a round reads; build once per layout. Rounds only add to a sight cache."""

    def __init__(self, layout: Layout):
        self.layout = layout
        base = Grid.from_layout(layout)
        self.rows, self.cols = base.shape
        outside = ~map_area(layout, base)
        blocked = base.blocked | outside  # True = cannot stand there
        self.cover = _cover_mask(layout, base)  # True = next to low cover
        self.spawn = {
            "A": base.cell_of(layout.markers.spawn_a),
            "B": base.cell_of(layout.markers.spawn_b),
        }
        self.x = base.cell_of(layout.markers.objective)
        for r, c in (*self.spawn.values(), self.x):
            blocked[max(0, r - SPAWN_CLEAR_CELLS) : r + SPAWN_CLEAR_CELLS + 1,
                    max(0, c - SPAWN_CLEAR_CELLS) : c + SPAWN_CLEAR_CELLS + 1] = False  # fmt: skip
        blocked |= outside  # clearing never reopens ground off the map
        self.grid = Grid(base.size_m, base.cell_m, blocked)
        self.blocked = blocked
        self.sight = Sight.from_layout(layout, self.grid)
        self.centres = self.grid.centres.reshape(-1, 2)
        self.x_xy = self.xy(self.x)
        self._los: dict[tuple[int, int], bool] = {}
        self._cover_cells = np.flatnonzero((self.cover & ~blocked).ravel())
        self._cover_near: dict[int, tuple[int, ...]] = {}
        self._prepare()

    def swapped(self) -> Arena:
        """The same ground with the teams' spawns swapped; shares the sight cache."""
        other = copy.copy(self)
        other.spawn = {"A": self.spawn["B"], "B": self.spawn["A"]}
        other.lanes = {"A": self.lanes["B"], "B": self.lanes["A"]}
        other.static_path_m = {"A": self.static_path_m["B"], "B": self.static_path_m["A"]}
        return other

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

    def in_cover(self, cell: int, shooter: int) -> bool:
        """Next to low cover, or a short walk from a cover cell that still sees the shooter."""
        if self.cover.flat[cell]:
            return True
        return any(self.los(c, shooter) for c in self.cover_near(cell))

    def cover_near(self, cell: int) -> tuple[int, ...]:
        """Cover cells (flat) within COVER_STEP_M walking of a cell; cached."""
        near = self._cover_near.get(cell)
        if near is None:
            cells = self._cover_cells
            near = ()
            if len(cells):
                dist = dijkstra(self.grid.walk_graph, indices=cell, limit=COVER_STEP_M)
                near = tuple(int(c) for c in cells[dist[cells] <= COVER_STEP_M])
            self._cover_near[cell] = near
        return near

    # distance fields and routes
    def field(self, goal: tuple[int, int], cost: np.ndarray) -> np.ndarray:
        """Walking distance from goal to every cell; a step costs its metres times `cost` there."""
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
                        continue  # no corner cutting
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
