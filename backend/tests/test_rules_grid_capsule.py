"""A wall marked over its own band of cells gives the grid the whole bounding box would."""

import json
import math
import random
import time
from pathlib import Path

import numpy as np
import pytest

from app.layout import Layout
from app.rules.grid import (
    CELL_M,
    EDGE_TOLERANCE_M,
    WALL_THICKNESS_M,
    Grid,
    _mark_capsule,
    _mark_polygon,
    _segment_box_distance,
    _window,
)

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = ["paper-sketch", "digital-sketch", "planted-no-cover-a", "planted-x-near-b"]


def whole_box(blocked: np.ndarray, cell_m: float, a, b, radius: float) -> None:
    """The straightforward version: every cell of the bounding box, tested for its distance."""
    window = _window(
        blocked,
        cell_m,
        (min(a[0], b[0]) - radius, min(a[1], b[1]) - radius),
        (max(a[0], b[0]) + radius, max(a[1], b[1]) + radius),
    )
    if window is None:
        return
    row0, col0, x0, y0, x1, y1 = window
    hit = _segment_box_distance(a, b, x0, y0, x1, y1) < radius - EDGE_TOLERANCE_M
    blocked[row0 : row0 + hit.shape[0], col0 : col0 + hit.shape[1]] |= hit


def both(shape, cell_m, a, b, radius) -> tuple[np.ndarray, np.ndarray]:
    new, old = np.zeros(shape, bool), np.zeros(shape, bool)
    _mark_capsule(new, cell_m, a, b, radius)
    whole_box(old, cell_m, a, b, radius)
    return new, old


def random_segment(rnd: random.Random, w: float, d: float, cell_m: float):
    """Mixed shapes: long diagonals, axis-aligned, grid-aligned, tiny and off the grid."""
    kind = rnd.choice(["any", "long", "flat", "tall", "snapped", "tiny", "zero", "outside"])
    x, y = rnd.uniform(-2, w + 2), rnd.uniform(-2, d + 2)
    if kind == "long":
        turn, length = rnd.uniform(0, math.tau), rnd.uniform(w / 2, w * 1.5)
        return (x, y), (x + length * math.cos(turn), y + length * math.sin(turn))
    if kind == "flat":
        return (x, y), (x + rnd.uniform(-w, w), y + rnd.choice([0.0, 1e-9, -1e-9, 1e-3]))
    if kind == "tall":
        return (x, y), (x + rnd.choice([0.0, 1e-9, -1e-9, 1e-3]), y + rnd.uniform(-d, d))
    if kind == "snapped":  # ends and walls on cell lines, where a cell only just touches
        q = lambda v: round(v / cell_m) * cell_m  # noqa: E731
        return (q(x), q(y)), (q(x + rnd.uniform(-w, w)), q(y + rnd.uniform(-d, d)))
    if kind == "tiny":
        return (x, y), (x + rnd.uniform(-0.3, 0.3), y + rnd.uniform(-0.3, 0.3))
    if kind == "zero":
        return (x, y), (x, y)
    if kind == "outside":
        return (-5.0, y), (-1.0 + rnd.uniform(0, 1), y + 3)
    return (x, y), (rnd.uniform(-2, w + 2), rnd.uniform(-2, d + 2))


@pytest.mark.parametrize("cell_m", [0.5, 0.1])
def test_a_wall_marks_the_same_cells_as_testing_the_whole_box(cell_m: float) -> None:
    rnd = random.Random(7)
    w, d = 24.3, 17.8
    shape = (math.ceil(d / cell_m), math.ceil(w / cell_m))
    for _ in range(400):
        a, b = random_segment(rnd, w, d, cell_m)
        radius = rnd.choice([0.05, WALL_THICKNESS_M / 2, 0.2, 0.5, 1.3])
        new, old = both(shape, cell_m, a, b, radius)
        assert np.array_equal(new, old), (a, b, radius)


def test_edge_cases_match() -> None:
    shape = (20, 30)
    edge = [
        ((0.0, 0.0), (0.0, 0.0)),  # no length, in a corner
        ((7.25, 5.0), (7.25, 5.0)),  # no length, on a cell corner
        ((0.0, 0.0), (15.0, 10.0)),  # corner to corner
        ((15.0, 10.0), (0.0, 0.0)),  # the other way round
        ((0.0, 5.0), (15.0, 5.0)),  # flat on a cell line
        ((3.0, 0.0), (3.0, 10.0)),  # tall on a cell line, along the edge of the map
        ((-3.0, -3.0), (18.0, 13.0)),  # reaches past both sides
        ((20.0, 20.0), (22.0, 22.0)),  # wholly off the map
        ((0.0, 0.0), (1e-12, 1e-12)),  # almost no length
        ((2.0, 2.0), (2.0 + 1e-9, 9.0)),  # almost straight up
    ]
    for a, b in edge:
        for radius in (0.05, 0.2, 0.5):
            new, old = both(shape, CELL_M, a, b, radius)
            assert np.array_equal(new, old), (a, b, radius)


def nudged(v: float, ulps: int) -> float:
    for _ in range(abs(ulps)):
        v = math.nextafter(v, math.inf if ulps > 0 else -math.inf)
    return v


@pytest.mark.parametrize("cell_m", [0.5, 0.1])
def test_walls_on_a_band_edge_nudged_by_ulps_match(cell_m: float) -> None:
    rnd = random.Random(11)
    shape = (math.ceil(15 / cell_m), math.ceil(20 / cell_m))
    for _ in range(600):
        radius = rnd.choice([0.05, 0.15, 0.2, 0.3])
        row = rnd.randrange(shape[0])
        y = nudged(
            rnd.choice([row * cell_m - radius, (row + 1) * cell_m + radius]), rnd.randint(-3, 3)
        )
        x = rnd.uniform(0, 20)
        kind = rnd.choice(["sloped", "steep", "ulp_flat", "flat"])
        if kind == "sloped":
            turn, length = rnd.uniform(0.05, 1.5) * rnd.choice([-1, 1]), rnd.uniform(1, 20)
            b = (x + length * math.cos(turn), y + length * math.sin(turn))
        elif kind == "steep":
            b = (x + rnd.uniform(-0.5, 0.5), y + rnd.choice([-1, 1]) * rnd.uniform(1, 10))
        elif kind == "ulp_flat":
            b = (x + rnd.uniform(-20, 20), nudged(y, rnd.choice([-3, -2, -1, 1, 2, 3])))
        else:
            b = (x + rnd.uniform(-20, 20), y)
        a = (x, y)
        if rnd.random() < 0.5:
            a, b = b, a
        new, old = both(shape, cell_m, a, b, radius)
        assert np.array_equal(new, old), (a, b, radius)


def test_a_nearly_flat_wall_on_a_band_edge_loses_no_cell() -> None:
    a, b = (5.0, 8.299999999999997), (30.0, 8.300000000000002)
    new, old = both((60, 80), CELL_M, a, b, 0.2)
    assert old.sum() == 52  # touching the 8.5 line within float noise doesn't block row 17
    assert np.array_equal(new, old)
    new, old = both((60, 80), CELL_M, a, b, 0.2 + 1e-7)
    assert old.sum() == 104  # reaching past it does, along the whole wall
    assert np.array_equal(new, old)


@pytest.mark.parametrize("name", SAMPLES)
def test_the_samples_give_the_same_grid(name: str) -> None:
    layout = Layout.model_validate(json.loads((FIXTURES / f"{name}.layout.json").read_text()))
    expect = np.zeros(Grid.from_layout(layout).shape, bool)
    for wall in layout.walls:
        whole_box(expect, CELL_M, wall.a, wall.b, WALL_THICKNESS_M / 2)
    for cover in layout.covers:
        _mark_polygon(expect, CELL_M, cover.points)
    assert np.array_equal(Grid.from_layout(layout).blocked, expect)


def test_long_diagonals_are_not_priced_by_their_box() -> None:
    blocked = np.zeros((500, 500), bool)

    def cpu(mark) -> float:
        best = float("inf")
        for _ in range(3):
            start = time.process_time()
            mark(blocked, CELL_M, (0.0, 0.0), (249.0, 249.0), 0.2)
            best = min(best, time.process_time() - start)
        return best

    assert cpu(_mark_capsule) * 5 < cpu(whole_box)  # about 40 times in practice


@pytest.mark.parametrize("foot", [24.7, 24.699999999999996])
def test_float_noise_at_a_cell_edge_marks_the_same_cells(foot: float) -> None:
    grid = np.zeros((80, 80), bool)
    _mark_capsule(grid, CELL_M, (10.25, foot), (12.25, foot), 0.2)
    assert grid.sum() == 5 and set(np.nonzero(grid)[0]) == {49}


@pytest.mark.parametrize("cell_m", [CELL_M, 0.1])
@pytest.mark.parametrize("axis", [0, 1])
@pytest.mark.parametrize("side", [-1, 1])
@pytest.mark.parametrize(
    ("gap", "blocked"),
    [(0.0, False), (-4e-15, False), (4e-15, False), (-1e-6, True), (1e-6, False)],
)
def test_float_noise_at_a_cell_edge_follows_the_table(cell_m, axis, side, gap, blocked) -> None:
    radius, line = 0.2, 40 * cell_m  # the cell line between index 39 and 40
    # the wall's end sits `radius + gap` from the line, the wall running away from it
    end = line - side * (radius + gap)
    far = end - side * 3.0
    a, b = (end, 5.25), (far, 5.25)
    if axis == 1:
        a, b = (5.25, end), (5.25, far)
    grid = np.zeros((200, 200), bool)
    _mark_capsule(grid, cell_m, a, b, radius)
    beyond = 40 if side == 1 else 39  # the cell across the line from the wall
    cells = grid[beyond, :] if axis == 1 else grid[:, beyond]
    assert cells.any() == blocked
