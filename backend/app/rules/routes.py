"""The main routes: how each team walks to X. Defined once here; rules 6, 7 and 8 read them.

A main route is the shortest walk from a spawn to the objective on the map grid (see `grid.py` for
the moves). Its points are cell centres, so its length is the same octile walk the other rules use.
"""

from dataclasses import dataclass
from functools import cached_property

import numpy as np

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
