"""Cover contract and limits of the scene generators (no Blender needed)."""

import json
import math
import time

import pytest
from pydantic import ValidationError

from app.layout import MAX_COVER_POINTS, Layout
from app.scene.build import build_in_blender, scene_spec
from app.scene.generators import GENERATORS
from app.scene.primitives import Prism
from app.scene.runner import BlenderNotFound, find_blender
from app.scene.themes import THEMES

INDUSTRIAL = THEMES["industrial"]
RECT = [[2, 2], [6, 2], [6, 5], [2, 5]]
BIG = [[0, 0], [500, 0], [500, 500], [0, 500]]
STRIP = [[5, 5], [6, 5], [56, 55], [55, 55]]  # diagonal, ~1 m wide
L_SHAPE = [[0, 0], [4, 0], [4, 4], [10, 4], [10, 4.6], [0, 4.6]]  # 4x4 block + thin 6x0.6 arm
THIN = [[2, 2], [12, 2], [12, 2.96], [2, 2.96]]  # 10 m x 0.96 m


def _area(points):
    pts = [tuple(p) for p in points]
    return (
        abs(
            sum(
                x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True)
            )
        )
        / 2
    )


def _layout(**over):
    data = {
        "version": 1,
        "size_m": [40, 30],
        "walls": [],
        "covers": [],
        "markers": {"spawn_a": [3, 25], "spawn_b": [37, 25], "objective": [20, 20]},
    }
    data.update(over)
    return Layout.model_validate(data)


@pytest.mark.parametrize("poly", [RECT, STRIP, L_SHAPE, THIN, [[0, 0], [10, 0], [0, 10]]])
def test_low_cover_is_one_block_of_the_exact_shape_one_metre_high(poly):
    (block,) = GENERATORS["low_cover"].run(INDUSTRIAL, {"points": poly})
    assert isinstance(block, Prism)
    assert block.height == 1.0
    assert block.z0 == 0
    assert block.points == [(x, -y) for x, y in poly]  # nothing dropped, only y flipped
    assert _area(block.points) == pytest.approx(_area(poly))


def test_scene_covers_the_whole_drawn_polygon_for_thin_and_l_shapes():
    layout = _layout(
        size_m=[60, 60],
        covers=[{"points": p, "height": "low"} for p in (STRIP, L_SHAPE, THIN)],
    )
    prisms = [s for s in scene_spec(layout).primitives if s.name == "low_cover"]
    assert [_area(s.points) for s in prisms] == pytest.approx(
        [_area(p) for p in (STRIP, L_SHAPE, THIN)]
    )


def _round(n):
    return [
        [20 + 5 * math.cos(2 * math.pi * i / n), 15 + 5 * math.sin(2 * math.pi * i / n)]
        for i in range(n)
    ]


def test_a_round_full_cover_at_the_corner_cap_builds():
    pts = _round(MAX_COVER_POINTS)
    spec = scene_spec(_layout(covers=[{"points": pts, "height": "full"}]))
    assert any(isinstance(s, Prism) and len(s.points) == MAX_COVER_POINTS for s in spec.primitives)


def test_a_cover_past_the_corner_cap_never_reaches_the_scene():
    with pytest.raises(ValidationError, match=f"at most {MAX_COVER_POINTS} points in a cover"):
        _layout(covers=[{"points": _round(MAX_COVER_POINTS + 1), "height": "full"}])


def test_a_big_valid_layout_builds_even_past_the_tool_call_limits():
    layout = _layout(
        size_m=[250, 200],
        walls=[{"a": [0, 0], "b": [240, 190]}],
        covers=[{"points": [[10, 10], [240, 10], [240, 190], [10, 190]], "height": "low"}],
    )
    spec = scene_spec(layout)
    assert any(s.name == "low_cover" for s in spec.primitives)
    assert sum(s.name == "wall" for s in spec.primitives) > 100


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("low_cover", {"points": [[i, 0] for i in range(65)]}),
        ("low_cover", {"points": [[0, 0], [501, 0], [0, 5]]}),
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
@pytest.mark.serial
def test_tool_calls_out_of_range_are_rejected_quickly(name, params):
    t0 = time.monotonic()
    with pytest.raises(ValidationError):
        GENERATORS[name].run(INDUSTRIAL, params)
    assert time.monotonic() - t0 < 0.5


@pytest.mark.blender
def test_real_blender_builds_thin_and_l_shaped_low_cover():
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")
    layout = _layout(
        size_m=[60, 60],
        covers=[{"points": p, "height": "low"} for p in (STRIP, L_SHAPE, THIN)],
    )
    spec = scene_spec(layout)
    result = build_in_blender(spec)
    line = next(x for x in result.stdout.splitlines() if x.startswith('{"objects"'))
    assert json.loads(line)["objects"] == len(spec.primitives)
