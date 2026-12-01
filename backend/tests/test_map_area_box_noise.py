"""The map area's box keeps a cell whose centre lies on its edge, give or take float noise."""

import math

import numpy as np
import pytest

from app.layout import Layout
from app.rules.grid import Grid
from app.rules.map_area import _box, _Pen, map_area


def nudged(v: float, ulps: int) -> float:
    for _ in range(abs(ulps)):
        v = math.nextafter(v, math.inf if ulps > 0 else -math.inf)
    return v


def corner(x: float, y: float) -> Layout:
    """An L of walls whose ends set the box's left and bottom sides."""
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [40.0, 30.0],
            "walls": [{"a": [x, 5.0], "b": [x, y]}, {"a": [x, y], "b": [30.0, y]}],
            "covers": [],
            "markers": {
                "spawn_a": [15.0, 10.0],
                "spawn_b": [25.0, 10.0],
                "objective": [20.0, 15.0],
            },
        }
    )


@pytest.mark.parametrize("ulps", [-3, -1, 1, 3])
@pytest.mark.parametrize(("x", "y"), [(10.45, 20.0), (10.95, 20.0), (10.3, 20.05), (10.3, 20.55)])
def test_float_noise_at_the_box_edge_keeps_the_same_cells(x: float, y: float, ulps: int) -> None:
    # one side, with the 0.2 m margin, lands on a cell centre (.25 or .75)
    exact, noisy = corner(x, y), corner(nudged(x, ulps), nudged(y, ulps))
    grid = Grid.from_layout(exact)
    box = _box(exact, grid)
    assert np.array_equal(_box(noisy, grid), box)
    assert np.array_equal(map_area(noisy, grid), map_area(exact, grid))


def test_a_centre_on_the_box_edge_is_in_the_box() -> None:
    layout = corner(nudged(10.45, 1), 20.0)
    box = _box(layout, Grid.from_layout(layout))
    assert np.nonzero(box.any(axis=0))[0].min() == 20  # the column centred on 10.25


@pytest.mark.parametrize("ulps", [-1, 1])
def test_the_pen_reads_the_same_box_under_float_noise(ulps: int) -> None:
    layout = corner(10.45, 20.0)
    grid = Grid.from_layout(layout)
    m = layout.markers
    pen = _Pen(grid, (tuple(m.spawn_a), tuple(m.spawn_b), tuple(m.objective)))
    line = np.array([10.45, 5.0, 30.0, 20.0])
    noisy = np.array([nudged(v, ulps) for v in line])
    assert pen._labels(noisy)[2] == pen._labels(line)[2]
