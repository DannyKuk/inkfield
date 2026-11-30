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
    hit = _segment_box_distance(a, b, x0, y0, x1, y1) < radius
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
