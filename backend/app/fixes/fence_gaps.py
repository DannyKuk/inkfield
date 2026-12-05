"""Open gaps and barrier lines that skip a closing an approved fence made."""

import math

import numpy as np

from app.layout import Layout
from app.rules.border import barrier_lines, one_per_hole
from app.rules.config import Config
from app.rules.grid import TIE_M, Grid
from app.rules.map_area import Gap, map_area, open_gaps
from app.rules.snap import snapped

Line = tuple[tuple[float, float], tuple[float, float]]


def standing(gaps: list[Gap], layout: Layout, config: Config) -> list[Gap]:
    """The `gaps` of `layout` that are open gaps with its approved fences taken out too: a border
    fence can seal a pocket and so make a closing beside it that nothing needs."""
    if not gaps or not any(c.fence for c in layout.covers):
        return gaps
    base = layout.model_copy(update={"covers": [c for c in layout.covers if not c.fence]})
    grid = Grid.from_layout(base)
    free = open_gaps(base, grid, ~map_area(base, grid, config), config["map_area"]["max_gap_m"])
    return [g for g in gaps if any(_same(g, f) for f in free)]


def scene_barriers(layout: Layout, grid: Grid, on_map: np.ndarray, config: Config) -> list[Line]:
    """`barrier_lines` without the closing of a gap that only an approved fence made."""
    lines = barrier_lines(layout, grid, on_map, config)
    if not any(c.fence for c in layout.covers):
        return lines
    read = snapped(layout)  # the gap lines come first, as `barrier_lines` reads them
    gaps = one_per_hole(open_gaps(read, grid, ~on_map, config["map_area"]["max_gap_m"]))
    return standing(lines[: len(gaps)], read, config) + lines[len(gaps) :]


def _same(a: Gap, b: Gap) -> bool:
    return any(math.dist(a[0], p) <= TIE_M and math.dist(a[1], q) <= TIE_M for p, q in (b, b[::-1]))
