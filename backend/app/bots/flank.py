"""Flankers' second route: the cheapest way to X on the other side of a wall, full cover or hole."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from scipy.ndimage import find_objects, label
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial.distance import directed_hausdorff

if TYPE_CHECKING:
    from app.bots.arena import Arena, Lane

T = 0.07  # how fast the second route's share falls with its extra cost
SEPARATION_M = 6.0  # two routes this far apart somewhere are two ways, not one
MIN_ISLAND_M = 4.0  # an island's longer side; a pillar between two routes doesn't split them
MAX_DELTA = 0.5  # a second route over 1.5x today's flank cost would play under 0.1 % of rounds
_SLACK = 1 + 1e-9  # a lower bound compared with a cost has this much room for float noise


@dataclass(frozen=True)
class Island:
    """Cells a bot can neither walk nor see through, 8-connected, off the sheet's edge."""

    id: int  # label in scan order: ties between islands go to the lower id
    top: int  # row of its top cell; the cut runs up from there
    col: int  # leftmost column of its top row; the cut runs between this column and the next
    bottom: int
    bottom_col: int  # leftmost column of its bottom row; the lower cut runs down from there
    size_m: float  # the longer side of its box


@dataclass(frozen=True)
class Candidate:
    """The cheapest route on the other side of one island from today's flank lane."""

    island: int
    alt: Lane
    best_cost: float  # cheapest on today's side, under the flank cost
    alt_cost: float
    sep_m: float  # Hausdorff distance between today's lane and the alternative

    @property
    def delta(self) -> float:
        return (self.alt_cost - self.best_cost) / self.best_cost


@dataclass(frozen=True)
class FlankMix:
    """A team's second flank route and the share of rounds its flankers take it."""

    alt: Lane
    delta: float
    share: float
    island: int


def share(delta: float, t: float = T) -> float:
    """Half at a tie, falling with the extra cost."""
    return 1.0 / (1.0 + math.exp(min(delta / t, 50.0)))


def sight_blockers(blocked: np.ndarray, off_map: np.ndarray, walls_full: np.ndarray) -> np.ndarray:
    """Cells the arena blocks that are a wall or full cover, or off the map; low cover isn't."""
    return blocked & (walls_full | off_map)


def islands(blockers: np.ndarray, cell_m: float) -> list[Island]:
    """The 8-connected groups of `blockers` not touching the sheet's edge, in label order."""
    lab, _ = label(blockers, structure=np.ones((3, 3), int))
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]).tolist()))
    out = []
    for k, box in enumerate(find_objects(lab), start=1):
        if box is None or k in edge:
            continue
        mine = lab[box] == k
        rows = np.flatnonzero(mine.any(axis=1))
        first, last = int(rows[0]), int(rows[-1])
        top_col = int(np.flatnonzero(mine[first])[0])
        bottom_col = int(np.flatnonzero(mine[last])[0])
        r0, c0 = box[0].start, box[1].start
        size = max(mine.shape) * cell_m
        out.append(Island(k, r0 + first, c0 + top_col, r0 + last, c0 + bottom_col, size))
    return out


class Search:
    """One team's second-route search on an arena: the flank graph and both sides of each island."""

    def __init__(self, arena: Arena, team: str, cost: np.ndarray, from_x: np.ndarray):
        self.arena, self.team = arena, team
        self.today = arena.lanes[team][2]
        self.spawn = arena.index(arena.spawn[team])
        self.from_x = from_x.ravel()
        g = arena.grid.walk_graph
        self.n = g.shape[0]
        self.indptr, self.indices = g.indptr, g.indices
        src = np.repeat(np.arange(self.n), np.diff(g.indptr))
        self.src = src
        self.data = g.data * cost.ravel()[g.indices]  # as `Arena.field`: cost where a step lands
        cols = arena.cols
        self.ru, self.cu = np.divmod(src, cols)
        self.rv, self.cv = np.divmod(g.indices, cols)
        self.today_cost = lane_cost(self.today, self.data, self.indptr, self.indices)
        self.limit = self.today_cost * (1 + MAX_DELTA)
        self._to_spawn: np.ndarray | None = None

    def crossing(self, isl: Island) -> np.ndarray:
        """(edges,) bool: does each step of the walk graph cross the island's cut?"""
        return _crosses(self.ru, self.cu, self.rv, self.cv, isl)

    def parity(self, lane: Lane, isl: Island, down: bool = False) -> int:
        """Which side of the island a lane passes: its crossings of the cut (or the one running
        down from its bottom), mod 2."""
        c = np.asarray(lane.cells)
        ru, cu = np.divmod(c[:-1], self.arena.cols)
        rv, cv = np.divmod(c[1:], self.arena.cols)
        return int(_crosses(ru, cu, rv, cv, isl, down).sum() % 2)

    def field(self, isl: Island, limit: float) -> np.ndarray:
        """(2, cells): the flank field from X split by side of the island, up to `limit`."""
        x = self.crossing(isl)
        n = self.n
        nnz = len(self.indices)
        graph = csr_matrix(
            (
                np.concatenate([self.data, self.data]),
                np.concatenate([self.indices + n * x, self.indices + n * ~x]),
                np.concatenate([self.indptr, self.indptr[1:] + nnz]),
            ),
            shape=(2 * n, 2 * n),
        )
        d = dijkstra(graph, directed=True, indices=self.arena.x_index, limit=limit)
        return d.reshape(2, n)

    def candidate(self, isl: Island, limit: float | None = None) -> Candidate | None:
        """The cheapest route on the other side of the island, or None past the limit.

        A limit under `today_cost` could lose today's side, so it never goes below."""
        limit = self.limit if limit is None else max(limit, self.today_cost * _SLACK)
        f2 = self.field(isl, limit)
        side = self.parity(self.today, isl)
        alt_cost = float(f2[1 - side][self.spawn])
        if not math.isfinite(alt_cost):
            return None
        alt = self.descend(f2, 1 - side, isl)
        sep = separation(self.today, alt)
        return Candidate(isl.id, alt, float(f2[side][self.spawn]), alt_cost, sep)

    def descend(self, f2: np.ndarray, side: int, isl: Island) -> Lane:
        """`Arena.descend` on the two-layer field: downhill from the spawn on `side` to X."""
        a = self.arena
        cols = a.cols
        cell, p = a.spawn[self.team], side
        cells = [cell]
        for _ in range(2 * self.n):
            here = cell[0] * cols + cell[1]
            if f2[p][here] == 0:
                break
            best, bp, best_d = cell, p, f2[p][here]
            for nb in a._neighbours(cell):
                q = p ^ _crosses_one(cell, nb, isl)
                d = f2[q][nb[0] * cols + nb[1]]
                if d < best_d:
                    best, bp, best_d = nb, q, d
            if best == cell and bp == p:
                break
            cells.append(best)
            cell, p = best, bp
        return a._lane(cells)

    def lower_bounds(self, found: list[Island]) -> list[float]:
        """Per island, a cost no route on its other side beats: the cheapest route through a cell
        on a cut today's lane doesn't cross (any route on the other side must cross it)."""
        through = self.from_x + self.to_spawn()
        grid = through.reshape(self.arena.rows, self.arena.cols)
        out = []
        for isl in found:
            bound = 0.0
            if self.parity(self.today, isl) == 0:
                bound = max(bound, float(grid[: isl.top, isl.col].min(initial=np.inf)))
            if self.parity(self.today, isl, down=True) == 0:
                col = grid[isl.bottom + 1 :, isl.bottom_col]
                bound = max(bound, float(col.min(initial=np.inf)))
            out.append(bound)
        return out

    def to_spawn(self) -> np.ndarray:
        """(cells,) the cheapest cost from each cell on to the spawn, counted as from X."""
        if self._to_spawn is None:
            back = csr_matrix(
                (self.data, (self.indices, self.src)), shape=(self.n, self.n)
            )  # the graph reversed: a step from v to u costs what u to v costs from X
            self._to_spawn = dijkstra(back, directed=True, indices=self.spawn, limit=self.limit)
        return self._to_spawn


def _crosses(ru, cu, rv, cv, isl: Island, down: bool = False) -> np.ndarray:
    """Do the steps (ru, cu) -> (rv, cv) cross the cut up from the island's top (or down from its
    bottom), between its leftmost cell there and the next column?"""
    k = isl.bottom_col if down else isl.col
    side = ((cu == k) & (cv == k + 1)) | ((cu == k + 1) & (cv == k))
    return side & (ru + rv > 2 * isl.bottom if down else ru + rv < 2 * isl.top)


def _crosses_one(a: tuple[int, int], b: tuple[int, int], isl: Island) -> int:
    if {a[1], b[1]} != {isl.col, isl.col + 1}:
        return 0
    return int(a[0] + b[0] < 2 * isl.top)


def lane_cost(lane: Lane, data: np.ndarray, indptr: np.ndarray, indices: np.ndarray) -> float:
    """A lane's cost as the field from X counts it: a step costs where it lands."""
    total = 0.0
    cells = lane.cells
    for i in range(len(cells) - 1):
        u, v = cells[i + 1], cells[i]  # from X's side
        row = slice(indptr[u], indptr[u + 1])
        total += float(data[row][indices[row] == v][0])
    return total


def separation(p: Lane, q: Lane) -> float:
    """The largest distance from a point of one lane to the nearest point of the other."""
    a, b = np.asarray(p.xy), np.asarray(q.xy)
    return float(max(directed_hausdorff(a, b)[0], directed_hausdorff(b, a)[0]))


def candidates(search: Search, found: list[Island]) -> list[Candidate]:
    """Every island's other-side route within the limit, unpruned (for checks)."""
    out = []
    for isl in found:
        if isl.size_m >= MIN_ISLAND_M and (c := search.candidate(isl)) is not None:
            out.append(c)
    return out


def second_route(search: Search, found: list[Island], prune: bool = True) -> Candidate | None:
    """The cheapest distinct alternative to today's flank lane, or None (flank as today).

    Islands are tried cheapest bound first and the search stops at the first bound above the
    best distinct alternative so far: pruning never changes the pick."""
    big = [isl for isl in found if isl.size_m >= MIN_ISLAND_M]
    if not big or not math.isfinite(search.from_x[search.spawn]):
        return None
    bounds = search.lower_bounds(big) if prune else [0.0] * len(big)
    best: Candidate | None = None
    for bound, isl in sorted(zip(bounds, big, strict=True), key=lambda b: (b[0], b[1].id)):
        if bound > search.limit * _SLACK:
            break
        if best is not None and bound > best.alt_cost * _SLACK:
            break
        c = search.candidate(isl, best.alt_cost * _SLACK if best and prune else None)
        if c is None or c.sep_m < SEPARATION_M:
            continue
        if best is None or (c.alt_cost, c.island) < (best.alt_cost, best.island):
            best = c
    return best


def flank_mix(search: Search, found: list[Island]) -> FlankMix | None:
    """A team's second route and its share of rounds, or None."""
    c = second_route(search, found)
    if c is None:
        return None
    return FlankMix(c.alt, c.delta, share(c.delta), c.island)


def distinct(search: Search, found: list[Island], p: Lane, q: Lane) -> bool:
    """Two lanes are two ways to X: an island passed on different sides, and 6 m apart somewhere."""
    if separation(p, q) < SEPARATION_M:
        return False
    return any(
        search.parity(p, isl) != search.parity(q, isl)
        for isl in found
        if isl.size_m >= MIN_ISLAND_M
    )
