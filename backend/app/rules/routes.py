"""The main routes: the shortest walk from each spawn to X, defined once for rules 6, 7 and 8."""

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.ndimage import distance_transform_edt

from app.layout import Markers
from app.rules.grid import Grid
from app.rules.paths import shortest_path


@dataclass(frozen=True, eq=False)
class Route:
    """A walk from a spawn to X: `points` is (n, 2) x, y in metres, first = start, last = X."""

    spawn: str  # "A" or "B"
    points: np.ndarray

    @cached_property
    def cumulative(self) -> np.ndarray:
        """(n,) metres walked from the start to each point."""
        steps = np.hypot(*np.diff(self.points, axis=0).T)
        return np.concatenate([[0.0], np.cumsum(steps)])

    @property
    def length_m(self) -> float:
        return float(self.cumulative[-1])


def main_routes(grid: Grid, markers: Markers) -> dict[str, Route | None]:
    """The shortest walk from each spawn to X, keyed "A" and "B"; None when X can't be reached."""
    routes: dict[str, Route | None] = {}
    for name, spawn in (("A", markers.spawn_a), ("B", markers.spawn_b)):
        path = shortest_path(grid, spawn, markers.objective)
        routes[name] = None if path is None else Route(name, path)
    return routes


def shared_ground(grid: Grid, route: Route, corridor_m: float, meet_m: float) -> np.ndarray:
    """Cells within `corridor_m` of the route, except those within `meet_m` of either end."""
    on_route = np.zeros(grid.shape, bool)
    for p in route.points:
        on_route[grid.cell_of((p[0], p[1]))] = True
    near = distance_transform_edt(~on_route, sampling=grid.cell_m) <= corridor_m
    centres = grid.centres
    for end in (route.points[0], route.points[-1]):
        near &= np.hypot(centres[..., 0] - end[0], centres[..., 1] - end[1]) > meet_m
    return near


def alternative_route(
    grid: Grid, route: Route, avoid: np.ndarray, cost: float | None
) -> Route | None:
    """Shortest walk between the same ends; `avoid` cells cost `cost` times more (None: closed)."""
    start, goal = tuple(route.points[0]), tuple(route.points[-1])
    if cost is None:
        path = shortest_path(grid.with_blocked(avoid), start, goal)
    else:
        graph = grid.walk_graph.copy()
        graph.data = graph.data * np.where(avoid.ravel()[graph.indices], cost, 1.0)
        path = shortest_path(grid, start, goal, graph)
    return None if path is None else Route(route.spawn, path)


def length_inside(grid: Grid, route: Route, mask: np.ndarray) -> tuple[float, int, int]:
    """(metres, first, last point index) of the route's walk inside `mask`."""
    inside = np.array([mask[grid.cell_of((p[0], p[1]))] for p in route.points])
    steps = np.diff(route.cumulative)
    walked = inside[:-1] & inside[1:]
    if not walked.any():
        return 0.0, 0, 0
    idx = np.nonzero(walked)[0]
    return float(steps[walked].sum()), int(idx[0]), int(idx[-1] + 1)
