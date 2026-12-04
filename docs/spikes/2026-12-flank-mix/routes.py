"""Prototype, not the app's bots: a team's cheapest flank route and its cheapest distinct alternative.

Distinct: the two routes pass an island (a wall, full cover or hole in the map not joined to the
map's edge, at least MIN_ISLAND_M long; low cover doesn't count) on different sides, and somewhere lie
at least SEPARATION_M apart. Each island gets a cut from its top cell
straight up to the sheet's edge; a route's side of the island is the parity of its crossings of the
cut. A two-layer field (cell, parity) gives the cheapest route on each side under the flank cost."""

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import label
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from app.bots.arena import Arena, Lane
from app.rules.grid import Grid

SEPARATION_M = 6.0
MIN_ISLAND_M = 4.0  # an island's longest side; a pillar between two routes that split elsewhere doesn't count
COUNT_LOW = False  # count low cover as islands too (for the comparison only)


def flank_cost(a: Arena, team: str) -> np.ndarray:
    """The bots' flank cost: ground within 4 m of the team's rush lane costs 5x, open ground more."""
    near0 = np.zeros(a.blocked.shape, bool)
    for i in a.lanes[team][0].cells:
        y, x = divmod(i, a.cols)
        near0[max(0, y - 8) : y + 9, max(0, x - 8) : x + 9] = True
    return 1.0 + 4.0 * near0 + 1.0 * a.open


@dataclass
class Island:
    id: int
    cells: int
    top: int  # row of its top cell
    col: int  # column of the leftmost top cell; the cut runs between this column and the next
    xy: np.ndarray  # (n, 2) its cell centres

    @property
    def size_m(self) -> float:
        """The longer side of the box round its cells."""
        return float(np.max(self.xy.max(axis=0) - self.xy.min(axis=0))) + 0.5


def sight_blockers(a: Arena) -> np.ndarray:
    """(rows, cols) bool: blocked cells under a wall or full cover, or off the map."""
    if COUNT_LOW:
        return a.blocked
    drawn = Grid.from_layout(a.layout).blocked
    full = [c for c in a.layout.covers if c.height == "full"]
    walls_full = Grid.from_layout(a.layout.model_copy(update={"covers": full})).blocked
    return a.blocked & (walls_full | ~drawn)


def label_islands(a: Arena) -> tuple[np.ndarray, int]:
    # 8-connected: two cells touching at a corner can't be walked between
    return label(sight_blockers(a), structure=np.ones((3, 3), int))


def islands(a: Arena) -> list[Island]:
    """Groups of sight-blocking cells not joined to the sheet's edge."""
    lab, n = label_islands(a)
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    out = []
    for k in range(1, n + 1):
        if k in edge:
            continue
        rr, cc = np.nonzero(lab == k)
        top = int(rr.min())
        xy = a.centres[rr * a.cols + cc]
        out.append(Island(k, len(rr), top, int(cc[rr == top].min()), xy))
    return out


def _crossing(u: np.ndarray, v: np.ndarray, cols: int, isl: Island) -> np.ndarray:
    """Does the step u -> v (flat cells) cross the island's cut?"""
    ru, cu = np.divmod(u, cols)
    rv, cv = np.divmod(v, cols)
    side = ((cu == isl.col) & (cv == isl.col + 1)) | ((cu == isl.col + 1) & (cv == isl.col))
    return side & (ru + rv < 2 * isl.top)


def layered_field(a: Arena, cost: np.ndarray, isl: Island) -> np.ndarray:
    """(2, rows, cols): the flank field from X split by side of the island (crossing parity)."""
    g = a.grid.walk_graph.tocoo()
    n = a.rows * a.cols
    w = g.data * cost.ravel()[g.col]
    x = _crossing(g.row, g.col, a.cols, isl).astype(int)
    rows = np.concatenate([g.row, g.row + n])
    cols = np.concatenate([g.col + n * x, g.col + n * (1 - x)])
    graph = csr_matrix((np.concatenate([w, w]), (rows, cols)), shape=(2 * n, 2 * n))
    d = dijkstra(graph, directed=True, indices=a.index(a.x))
    return d.reshape(2, a.rows, a.cols)


def parity(lane: Lane, cols: int, isl: Island) -> int:
    c = np.array(lane.cells)
    return int(_crossing(c[:-1], c[1:], cols, isl).sum() % 2)


def descend(a: Arena, f2: np.ndarray, start: tuple[int, int], side: int, isl: Island) -> Lane:
    """`Arena.descend` on the two-layer field: downhill from (start, side) to X on layer 0."""
    cells, cell, p = [start], start, side
    for _ in range(2 * a.rows * a.cols):
        if f2[p][cell] == 0:
            break
        best, bp = cell, p
        for nb in a._neighbours(cell):
            q = p ^ int(_crossing(np.array([a.index(cell)]), np.array([a.index(nb)]), a.cols, isl)[0])
            if f2[q][nb] < f2[bp][best]:
                best, bp = nb, q
        if best == cell and bp == p:
            break
        cells.append(best)
        cell, p = best, bp
    return a._lane(cells)


def separation(p: Lane, q: Lane) -> float:
    """The largest distance from a point of one lane to the nearest point of the other (Hausdorff)."""
    a, b = np.array(p.xy), np.array(q.xy)
    d = np.hypot(a[:, None, 0] - b[None, :, 0], a[:, None, 1] - b[None, :, 1])
    return float(max(d.min(axis=1).max(), d.min(axis=0).max()))


def apart_at(p: Lane, q: Lane, isl: Island) -> float:
    """Distance between the two lanes' points nearest the island: how far apart they pass it."""

    def nearest(lane: Lane) -> np.ndarray:
        xy = np.array(lane.xy)
        d = np.hypot(xy[:, None, 0] - isl.xy[None, :, 0], xy[:, None, 1] - isl.xy[None, :, 1])
        return xy[int(d.min(axis=1).argmin())]

    return float(np.hypot(*(nearest(p) - nearest(q))))


@dataclass
class Pair:
    """A team's two flank routes: the cheapest and its cheapest distinct alternative."""

    best: Lane
    alt: Lane
    best_cost: float
    alt_cost: float
    island: int
    sep_m: float
    same_as_today: bool  # the best lane is the bots' own flank lane
    at_island_m: float = 0.0

    @property
    def delta(self) -> float:
        return (self.alt_cost - self.best_cost) / self.best_cost


def candidates(a: Arena, team: str, min_island_m: float = MIN_ISLAND_M) -> list[Pair]:
    """For every island: the cheapest route on the other side of it from today's lane."""
    cost = flank_cost(a, team)
    today = a.lanes[team][2]
    spawn = a.spawn[team]
    out = []
    for isl in islands(a):
        if isl.size_m < min_island_m:
            continue
        f2 = layered_field(a, cost, isl)
        side = parity(today, a.cols, isl)
        if not np.isfinite(f2[1 - side][spawn]):
            continue
        # both sides walked the same way, so a side keeps its lane when the two swap
        best = descend(a, f2, spawn, side, isl)
        alt = descend(a, f2, spawn, 1 - side, isl)
        out.append(
            Pair(
                best,
                alt,
                float(f2[side][spawn]),
                float(f2[1 - side][spawn]),
                isl.id,
                separation(best, alt),
                best.cells == today.cells,
                apart_at(best, alt, isl),
            )
        )
    return out


def second_route(
    a: Arena, team: str, sep_m: float = SEPARATION_M, min_island_m: float = MIN_ISLAND_M
) -> Pair | None:
    """The cheapest distinct alternative, or None (flank as today)."""
    ok = [p for p in candidates(a, team, min_island_m) if p.sep_m >= sep_m]
    return min(ok, key=lambda p: (p.alt_cost, p.island)) if ok else None


def share(delta: float, t: float) -> float:
    """The alternative's share of rounds: half at a tie, falling with its extra cost."""
    return 1.0 / (1.0 + np.exp(min(delta / t, 50.0)))
