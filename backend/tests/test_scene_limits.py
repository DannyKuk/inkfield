"""Bounds and contract heights of the scene generators (no Blender needed)."""

import time

import pytest
from pydantic import ValidationError

from app.scene.generators import GENERATORS
from app.scene.primitives import Prism
from app.scene.themes import THEMES

INDUSTRIAL = THEMES["industrial"]
RECT = [[2, 2], [6, 2], [6, 5], [2, 5]]
BIG = [[0, 0], [500, 0], [500, 500], [0, 500]]


def _top(shape):
    if isinstance(shape, Prism):
        return shape.z0 + shape.height
    return shape.center[2] + shape.size[2] / 2


@pytest.mark.parametrize(
    "poly", [RECT, [[0, 0], [10, 0], [0, 10]], [[2, 2], [6, 2], [6, 2.5], [2, 2.5]]]
)
def test_low_cover_is_one_metre_at_most_and_never_empty(poly):
    shapes = GENERATORS["low_cover"].run(INDUSTRIAL, {"points": poly})
    assert shapes
    # rules/sight.py: low cover does not block sight
    assert max(_top(s) for s in shapes) <= 1.0 + 1e-9


def test_thin_footprint_gives_a_block_inside_the_footprint():
    poly = [[2, 2], [6, 2], [6, 2.5], [2, 2.5]]  # 4 m x 0.5 m
    (block,) = GENERATORS["low_cover"].run(INDUSTRIAL, {"points": poly})
    assert isinstance(block, Prism)
    assert all(2 <= x <= 6 and -2.5 <= y <= -2 for x, y in block.points)


def test_crates_stay_inside_a_rectangular_footprint():
    shapes = GENERATORS["low_cover"].run(INDUSTRIAL, {"points": RECT})
    assert len(shapes) > 1
    for s in shapes:
        assert 2 <= s.center[0] - s.size[0] / 2
        assert s.center[0] + s.size[0] / 2 <= 6
        assert -5 <= s.center[1] - s.size[1] / 2
        assert s.center[1] + s.size[1] / 2 <= -2


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("low_cover", {"points": BIG}),
        ("low_cover", {"points": [[i, 0] for i in range(65)]}),
        ("full_cover", {"points": [[i % 50, i // 50] for i in range(65)]}),
        ("wall", {"a": [0, 0], "b": [1e308, 1e308]}),
        ("wall", {"a": [0, 0], "b": [100000, 0]}),
        ("wall", {"a": [0, 0], "b": [10, 0], "height": 0.1}),
        ("wall", {"a": [0, 0], "b": [10, 0], "height": 100}),
        ("full_cover", {"points": RECT, "height": 0.1}),
        ("full_cover", {"points": RECT, "height": 50}),
        ("marker", {"kind": "spawn_a", "x": -1, "y": 5}),
        ("marker", {"kind": "spawn_a", "x": float("nan"), "y": 5}),
        ("floor", {"width": 1e9, "depth": 10}),
    ],
)
def test_out_of_range_params_are_rejected_quickly(name, params):
    t0 = time.monotonic()
    with pytest.raises(ValidationError):
        GENERATORS[name].run(INDUSTRIAL, params)
    assert time.monotonic() - t0 < 0.5


def test_largest_accepted_footprint_stays_small_and_fast():
    t0 = time.monotonic()
    poly = [[0, 0], [50, 0], [50, 50], [0, 50]]
    assert len(GENERATORS["low_cover"].run(INDUSTRIAL, {"points": poly})) <= 2500
    assert time.monotonic() - t0 < 1.0
