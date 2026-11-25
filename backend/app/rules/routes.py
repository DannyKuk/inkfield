"""The main routes: how each team walks to X. Defined once here; rules 6, 7 and 8 read them.

A main route is the shortest walk from a spawn to the objective on the map grid (see `grid.py` for
the moves). Its points are cell centres, so its length is the same octile walk the other rules use.
"""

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


AVOID_COST = 4.0  # walking on the first route costs this many times more when looking for another


def corridor(grid: Grid, route: Route, width_m: float) -> np.ndarray:
    """(rows, cols) bool: cells within `width_m` of the route."""
    on_route = np.zeros(grid.shape, bool)
    for p in route.points:
        on_route[grid.cell_of((p[0], p[1]))] = True
    return distance_transform_edt(~on_route, sampling=grid.cell_m) <= width_m


def alternative_route(grid: Grid, route: Route, avoid: np.ndarray) -> Route | None:
    """The shortest walk between the same ends when cells in the `avoid` mask cost extra, so it
    leaves the first route wherever a detour is cheap enough; None if the end can't be reached."""
    graph = grid.walk_graph.copy()
    graph.data = graph.data * np.where(avoid.ravel()[graph.indices], AVOID_COST, 1.0)
    path = shortest_path(grid, tuple(route.points[0]), tuple(route.points[-1]), graph)
    return None if path is None else Route(route.spawn, path)


def shared_share(grid: Grid, route: Route, mask: np.ndarray, end_zone_m: float) -> float:
    """Share (0 to 1) of the route's length that runs inside `mask` (a corridor around another
    route). Ground within `end_zone_m` of the start or X (straight line) is left out: every route
    shares the spawn and X. No ground left means nothing shared."""
    pts = route.points[:-1]
    step = np.diff(route.cumulative)
    zone = min(end_zone_m, np.hypot(*(route.points[-1] - route.points[0])) / 4)
    middle = (np.hypot(*(pts - route.points[0]).T) > zone) & (
        np.hypot(*(pts - route.points[-1]).T) > zone
    )
    inside = np.array([mask[grid.cell_of((p[0], p[1]))] for p in pts], bool)
    total = step[middle].sum()
    return float(step[middle & inside].sum() / total) if total > 0 else 0.0
