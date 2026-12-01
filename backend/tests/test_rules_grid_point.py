"""A point on a cell line, give or take float noise, is in the cell past it."""

import math

import numpy as np
import pytest

from app.rules.grid import Grid, end_cell, first_cell


def nudged(v: float, ulps: int) -> float:
    for _ in range(abs(ulps)):
        v = math.nextafter(v, math.inf if ulps > 0 else -math.inf)
    return v


def open_grid(cell_m: float) -> Grid:
    shape = (round(20 / cell_m), round(30 / cell_m))
    return Grid((30.0, 20.0), cell_m, np.zeros(shape, bool))


@pytest.mark.parametrize("cell_m", [0.5, 0.1])
@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_point_on_a_cell_line_is_in_the_cell_past_it(cell_m: float, ulps: int) -> None:
    grid = open_grid(cell_m)
    x, y = nudged(10.3, ulps), nudged(5.0, ulps)  # both on cell lines of the 0.1 m grid
    row, col = round(5.0 / cell_m), math.floor(round(10.3 / cell_m, 6))
    assert grid.cell_of((x, y)) == (row, col)
    points, _ = grid.standing_points(np.array([[x, y]]))
    assert grid.cell_of(tuple(points[0])) == (row, col)


@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_buried_point_on_a_cell_line_stands_in_the_same_free_cell(ulps: int) -> None:
    grid = open_grid(0.5)
    grid.blocked[10, 20] = grid.blocked[9, 20] = True  # both cells either side of y 5.0
    # (10.25, 5.0) is as far from the free centres above and below: the first one wins
    point = (10.25, nudged(5.0, ulps))
    assert grid.nearest_walkable(point) == (9, 19)


@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_window_edge_on_a_cell_line_takes_the_same_cells(ulps: int) -> None:
    assert first_cell(nudged(5.0, ulps), 0.5) == 10 and end_cell(nudged(5.0, ulps), 0.5) == 10
    assert first_cell(nudged(0.3, ulps), 0.1) == 3 and end_cell(nudged(0.3, ulps), 0.1) == 3


@pytest.mark.parametrize("ulps", [-1, 0, 1])
def test_a_free_cell_at_the_reach_limit_is_found_under_float_noise(ulps: int) -> None:
    grid = Grid((20.0, 20.0), 0.5, np.ones((40, 40), bool))
    grid.blocked[23, 23] = False  # centre (11.75, 11.75): 0.9 across and 1.2 down, 1.5 m away
    point = (nudged(10.85, ulps), 10.55)  # 1.4999999999999996 or 1.5000000000000007 away
    assert grid.nearest_walkable(point) == (23, 23)
    assert grid.standing_points(np.array([point]))[1].all()
