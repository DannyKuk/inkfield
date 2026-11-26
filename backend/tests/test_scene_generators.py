import json
import math

import pytest
from pydantic import ValidationError

from app.layout import Layout
from app.scene.build import build_in_blender, scene_spec
from app.scene.generators import GENERATORS, tool_schemas
from app.scene.primitives import Box, Disc, Prism
from app.scene.runner import BlenderNotFound, find_blender
from app.scene.themes import THEMES

INDUSTRIAL = THEMES["industrial"]

EXAMPLES = {
    "wall": {"a": [0, 0], "b": [10, 0]},
    "low_cover": {"points": [[2, 2], [6, 2], [6, 5], [2, 5]]},
    "full_cover": {"points": [[2, 2], [6, 2], [6, 5], [2, 5]]},
    "marker": {"kind": "objective", "x": 5, "y": 5},
    "floor": {"width": 40, "depth": 30},
}


def test_every_generator_has_a_schema_and_an_example():
    assert set(EXAMPLES) == set(GENERATORS)
    schemas = {s["name"]: s for s in tool_schemas()}
    assert set(schemas) == set(GENERATORS)
    for name, s in schemas.items():
        assert s["description"], name
        assert s["parameters"]["type"] == "object"
        assert s["parameters"]["properties"], name
        assert s["parameters"]["additionalProperties"] is False


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_generator_builds_shapes_from_json_params(name):
    shapes = GENERATORS[name].run(INDUSTRIAL, EXAMPLES[name])
    assert shapes
    # Same seed, same shapes; shapes survive a JSON round trip.
    assert shapes == GENERATORS[name].run(INDUSTRIAL, EXAMPLES[name])
    json.dumps([s.model_dump(mode="json") for s in shapes])


def test_bad_params_are_rejected():
    with pytest.raises(ValidationError):
        GENERATORS["wall"].run(INDUSTRIAL, {"a": [0, 0]})
    with pytest.raises(ValidationError):
        GENERATORS["marker"].run(INDUSTRIAL, {"kind": "flag", "x": 1, "y": 1})
    with pytest.raises(ValidationError):
        GENERATORS["wall"].run(INDUSTRIAL, {"a": [0, 0], "b": [1, 1], "extra": 1})


def test_axis_mapping_layout_y_down_becomes_blender_y_up():
    (disc,) = GENERATORS["marker"].run(INDUSTRIAL, {"kind": "spawn_a", "x": 4, "y": 7})
    assert isinstance(disc, Disc)
    assert disc.center[:2] == (4, -7)
    (slab,) = GENERATORS["floor"].run(INDUSTRIAL, {"width": 40, "depth": 30})
    assert slab.center[:2] == (20, -15)
    shapes = GENERATORS["wall"].run(INDUSTRIAL, {"a": [0, 10], "b": [0, 0]})  # going up the page
    first = next(s for s in shapes if isinstance(s, Box) and s.name == "wall")
    assert first.center[1] < 0  # layout y 0..10 is Blender y 0..-10
    assert math.cos(first.rot_z) == pytest.approx(0, abs=1e-9)  # runs along y
    assert math.sin(first.rot_z) == pytest.approx(1)  # +y in Blender = up the page


def test_heights_come_from_the_theme_and_can_be_overridden():
    wall = GENERATORS["wall"].run(INDUSTRIAL, EXAMPLES["wall"])
    assert max(s.center[2] + s.size[2] / 2 for s in wall) == pytest.approx(
        INDUSTRIAL.wall_height_m + 0.1
    )
    tall = GENERATORS["wall"].run(INDUSTRIAL, {**EXAMPLES["wall"], "height": 5})
    assert max(s.center[2] for s in tall) > 5
    block = GENERATORS["full_cover"].run(INDUSTRIAL, EXAMPLES["full_cover"])
    assert isinstance(block[0], Prism)
    assert block[0].height == INDUSTRIAL.full_cover_height_m


def test_scene_spec_from_a_layout():
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [40, 30],
            "walls": [{"a": [0, 0], "b": [40, 0]}],
            "covers": [
                {"points": [[5, 5], [9, 5], [9, 8]], "height": "low"},
                {"points": [[20, 10], [25, 10], [25, 14], [20, 14]], "height": "full"},
            ],
            "markers": {"spawn_a": [3, 25], "spawn_b": [37, 25], "objective": [20, 20]},
        }
    )
    spec = scene_spec(layout)
    kinds = {s.name for s in spec.primitives}
    assert {"floor", "wall", "low_cover", "container", "spawn_a", "spawn_b", "objective"} <= kinds
    assert scene_spec(layout) == spec  # deterministic


@pytest.mark.blender
def test_real_blender_builds_a_spec():
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [40, 30],
            "walls": [{"a": [0, 0], "b": [40, 0]}],
            "covers": [
                {"points": [[5, 5], [9, 5], [9, 8]], "height": "low"},
                {"points": [[20, 10], [25, 10], [25, 14], [20, 14]], "height": "full"},
            ],
            "markers": {"spawn_a": [3, 25], "spawn_b": [37, 25], "objective": [20, 20]},
        }
    )
    spec = scene_spec(layout)
    result = build_in_blender(spec)
    line = next(x for x in result.stdout.splitlines() if x.startswith('{"objects"'))
    last = json.loads(line)
    assert last["objects"] == len(spec.primitives)


def _inside(pt, poly):
    x, y, c = pt[0], pt[1], False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


@pytest.mark.parametrize(
    "poly",
    [
        [(0, 0), (10, 0), (10, 3), (3, 3), (3, 12), (0, 12)],  # L, both turn directions
        [(0, 0), (0, 12), (3, 12), (3, 3), (10, 3), (10, 0)],
        [(0, 0), (12, 0), (0, 3)],  # sharp
        [(0, 0), (10, 0), (10, 0.06), (0, 0.06)],  # thinner than the inset
    ],
)
def test_roof_inset_stays_inside_the_outline(poly):
    from app.scene.generators import inset_polygon

    roof = inset_polygon(poly, 0.1)
    assert len(roof) == len(poly)
    assert all(_inside(p, poly) for p in roof)
    assert roof != poly
