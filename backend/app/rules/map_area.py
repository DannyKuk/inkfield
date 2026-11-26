"""Which cells are the map: the bounding box of the walls and markers."""

import numpy as np

from app.layout import Layout
from app.rules.grid import Grid

MAP_MARGIN_M = 0.2  # half a wall thickness


def map_area(layout: Layout, grid: Grid) -> np.ndarray:
    """(rows, cols) bool, True = the cell centre is on the map; no walls: all of it."""
    if not layout.walls:
        return np.ones(grid.shape, bool)
    m = layout.markers
    points = [p for w in layout.walls for p in (w.a, w.b)] + [m.spawn_a, m.spawn_b, m.objective]
    xs, ys = grid.centres[..., 0], grid.centres[..., 1]
    inside = (
        (xs >= min(p[0] for p in points) - MAP_MARGIN_M)
        & (xs <= max(p[0] for p in points) + MAP_MARGIN_M)
        & (ys >= min(p[1] for p in points) - MAP_MARGIN_M)
        & (ys <= max(p[1] for p in points) + MAP_MARGIN_M)
    )
    for marker in (m.spawn_a, m.spawn_b, m.objective):
        inside[grid.cell_of(marker)] = True  # a marker's own cell is always on the map
    return inside
