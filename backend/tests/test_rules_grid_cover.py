"""A cover blocks the cells it reaches into; float noise on a cell line or corner changes none."""

import math

import numpy as np
import pytest

from app.layout import Layout
from app.rules.grid import CELL_M, EDGE_TOLERANCE_M, Grid, _mark_polygon


def nudged(v: float, ulps: int) -> float:
    for _ in range(abs(ulps)):
        v = math.nextafter(v, math.inf if ulps > 0 else -math.inf)
    return v


def marked(points, cell_m: float = CELL_M, shape=(200, 200)) -> np.ndarray:
    blocked = np.zeros(shape, bool)
    _mark_polygon(blocked, cell_m, points)
    return blocked


@pytest.mark.parametrize("x", [11.0, 10.999999999999998, 11.000000000000002])
def test_float_noise_at_a_cover_edge_marks_the_same_cells(x: float) -> None:
    blocked = marked([(8, 5), (x, 5), (x, 8), (8, 8)])
    assert blocked.sum() == 36 and set(np.nonzero(blocked)[1]) == set(range(16, 22))


@pytest.mark.parametrize("cell_m", [CELL_M, 0.1])
@pytest.mark.parametrize("axis", [0, 1])
@pytest.mark.parametrize("side", [-1, 1])
@pytest.mark.parametrize(
    ("gap", "blocked"),
    [
        (0.0, False),
        (-4e-15, False),
        (4e-15, False),
        (-1e-12, False),
        (1e-12, False),
        (-1e-6, False),
        (1e-6, True),
    ],
)
def test_float_noise_at_a_cover_edge_follows_the_table(cell_m, axis, side, gap, blocked) -> None:
    line = 40 * cell_m  # the cell line between index 39 and 40
    # the cover reaches `gap` past the line, lying on the other side of it
    near, far = line + side * gap, line - side * 3.0
    lo, hi = sorted((near, far))
    rect = [(lo, 5.1), (hi, 5.1), (hi, 6.3), (lo, 6.3)]
    if axis == 1:
        rect = [(y, x) for x, y in rect]
    cells = marked(rect, cell_m)
    beyond = 40 if side == 1 else 39  # the cell across the line from the cover
    inside = 39 if side == 1 else 40
    lines = (
        (cells[beyond, :], cells[inside, :]) if axis == 1 else (cells[:, beyond], cells[:, inside])
    )
    assert lines[0].any() == blocked
    assert lines[1].any()


def triangle_cells(e: float, cell_m: float) -> tuple[np.ndarray, np.ndarray]:
    """A cover whose slanted edge x - y = 5 runs through cell corners, moved `e` across; and the
    cells that overlap the exact triangle (x >= 9.1, y <= 6.9, x - y <= 5) by more than a line."""
    cells = marked([(9.1, 4.1 - e), (11.9, 6.9 - e), (9.1, 6.9 - e)], cell_m)
    rows, cols = np.mgrid[0:200, 0:200]
    x0, y0, x1, y1 = cols * cell_m, rows * cell_m, (cols + 1) * cell_m, (rows + 1) * cell_m
    half = cell_m / 2  # grid lines sit a whole cell apart, so half a cell clears float noise
    want = (x1 > 9.1 + half) & (x0 < 11.9 - half) & (y1 > 4.1 + half) & (y0 < 6.9 - half)
    want &= x0 - y1 < 5 - half
    return cells, want


@pytest.mark.parametrize("cell_m", [CELL_M, 0.1])
@pytest.mark.parametrize("e", [0.0, 1e-12, -1e-12, 4e-15, -4e-15])
def test_a_slanted_cover_edge_through_cell_corners_blocks_no_cell_it_only_touches(cell_m, e):
    cells, want = triangle_cells(e, cell_m)
    assert np.array_equal(cells, want)


def cells(points) -> set[tuple[int, int]]:
    return {(int(r), int(c)) for r, c in np.argwhere(marked(points))}


def test_a_cover_narrower_than_a_cell_blocks_the_cell_it_lies_in() -> None:
    assert cells([(10.6, 5.1), (10.9, 5.1), (10.9, 5.4), (10.6, 5.4)]) == {(10, 21)}
    on_lines = [(10.5, 5.0), (11.0, 5.0), (11.0, 5.5), (10.5, 5.5)]  # exactly one cell
    assert cells(on_lines) == {(10, 21)}
    lo, hi = 10.5 - 1e-12, 11.0 + 1e-12
    assert cells([(lo, 5.0), (hi, 5.0), (hi, 5.5), (lo, 5.5)]) == {(10, 21)}
    thin = EDGE_TOLERANCE_M / 2  # thinner than the tolerance, but well inside the cell
    assert cells([(10.6, 5.1), (10.6 + thin, 5.1), (10.6 + thin, 5.4), (10.6, 5.4)]) == {(10, 21)}


@pytest.mark.parametrize("ulps", [0, -1, 1, -3, 3])
def test_a_cover_against_a_wall_blocks_the_same_cells_under_float_noise(ulps: int) -> None:
    # the wall's band ends on the 11.0 line, the cover starts there and runs on past the wall's end
    edge = nudged(11.0, ulps)
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [20.0, 15.0],
            "walls": [{"a": [10.8, 2.0], "b": [10.8, 5.0]}],
            "covers": [
                {"points": [[edge, 4.2], [12.3, 4.2], [12.3, 6.8], [edge, 6.8]], "height": "full"}
            ],
            "markers": {"spawn_a": [2.0, 7.0], "spawn_b": [18.0, 7.0], "objective": [15.0, 7.0]},
        }
    )
    blocked = Grid.from_layout(layout).blocked
    assert set(np.nonzero(blocked.any(axis=0))[0]) == {21, 22, 23, 24}
    assert set(np.nonzero(blocked[:, 21])[0]) == set(range(3, 11))  # the wall's cells only
    assert set(np.nonzero(blocked[:, 22])[0]) == set(range(8, 14))
