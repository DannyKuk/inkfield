"""Walking distances, reachability and routes on the walk grid (see `grid.py` for the move rules).

Everything is float64 metres. A distance field is a (rows, cols) array: the walking distance from
the source(s) to each cell centre, `inf` where nobody can get to. A source point that stands in a
blocked cell (a marker drawn on a wall edge) is moved to the nearest free cell within 1.5 m; if
there is none, nothing is reachable from it.
"""

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from app.rules.grid import Grid

Point = tuple[float, float]


def _source_indices(grid: Grid, points: list[Point]) -> list[int]:
    cols = grid.shape[1]
    cells = [grid.nearest_walkable(p) for p in points]
    return [cell[0] * cols + cell[1] for cell in cells if cell is not None]


def distance_field(grid: Grid, sources: Point | list[Point], limit_m: float = np.inf) -> np.ndarray:
    """Walking distance in metres from the nearest source to every cell (inf = unreachable)."""
    single = len(sources) == 2 and isinstance(sources[0], int | float)
    points = [sources] if single else list(sources)
    rows, cols = grid.shape
    indices = _source_indices(grid, points)
    if not indices:
        return np.full((rows, cols), np.inf)
    dist = dijkstra(grid.walk_graph, directed=True, indices=indices, min_only=True, limit=limit_m)
    return dist.reshape(rows, cols)


def field_at(grid: Grid, field: np.ndarray, point: Point) -> float:
    """The value of a distance field in the cell holding a point (no snapping)."""
    return float(field[grid.cell_of(point)])


def walk_distance(grid: Grid, a: Point, b: Point) -> float:
    """Walking distance in metres from a to b, inf if b can't be reached from a."""
    cell = grid.nearest_walkable(b)
    if cell is None:
        return float("inf")
    return float(distance_field(grid, a)[cell])


def reachable(grid: Grid, a: Point, b: Point) -> bool:
    return bool(np.isfinite(walk_distance(grid, a, b)))


def reachable_mask(grid: Grid, source: Point) -> np.ndarray:
    """(rows, cols) bool: cells that can be walked to from source."""
    return np.isfinite(distance_field(grid, source))


def shortest_path(
    grid: Grid, a: Point, b: Point, graph: csr_matrix | None = None
) -> np.ndarray | None:
    """The shortest route from a to b as an (n, 2) float64 array of cell centres (x, y in metres),
    first cell = where a stands, last = where b stands; None when b can't be reached. `graph`
    replaces the grid's move graph (same cells, other costs, for example to avoid a route)."""
    start, goal = grid.nearest_walkable(a), grid.nearest_walkable(b)
    if start is None or goal is None:
        return None
    cols = grid.shape[1]
    src, dst = start[0] * cols + start[1], goal[0] * cols + goal[1]
    dist, before = dijkstra(
        graph if graph is not None else grid.walk_graph,
        directed=True,
        indices=src,
        return_predecessors=True,
    )
    if not np.isfinite(dist[dst]):
        return None
    chain = [dst]
    while chain[-1] != src:
        chain.append(int(before[chain[-1]]))
    chain.reverse()
    return grid.centres.reshape(-1, 2)[chain]


def components(grid: Grid) -> tuple[np.ndarray, int]:
    """Walkable areas that are cut off from each other: (labels, count). `labels` is (rows, cols)
    int, 0..count-1 for walkable cells and -1 for blocked ones. Moves never cut corners, so every
    diagonal step has a straight detour and the areas are the same as for straight moves only."""
    count, labels = connected_components(grid.walk_graph, directed=False)
    labels = labels.reshape(grid.shape)
    # blocked cells have no edges: each is its own component, so mark them and renumber the rest
    labels = np.where(grid.blocked, -1, labels)
    used = np.unique(labels[labels >= 0])
    remap = np.full(count, -1)
    remap[used] = np.arange(used.size)
    return np.where(labels >= 0, remap[np.maximum(labels, 0)], -1), int(used.size)
