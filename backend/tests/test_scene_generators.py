import json
import math
from pathlib import Path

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


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_theme_builds_the_same_parts_from_data_alone(theme):
    th = THEMES[theme]
    assert th.name == theme
    shapes = {n: GENERATORS[n].run(th, EXAMPLES[n]) for n in EXAMPLES}
    assert {s.name for s in shapes["wall"]} == {"wall", "trim", "rail"}
    assert {s.name for s in shapes["full_cover"]} == {"container", "roof"}
    panels = [s for s in shapes["wall"] if s.name == "wall"]
    assert min(s.size[2] for s in panels) >= 2.5  # blocks sight even with weathered tops
    (low,) = shapes["low_cover"]
    assert low.height == 1.0
    container, roof = shapes["full_cover"]
    assert container.height >= 2.5
    assert 0 < th.full_cover_roof_scale <= 1  # the roof never sticks out of the drawn footprint
    assert max(th.low_cover_bevel_m, th.full_cover_bevel_m, th.wall_panel_bevel_m) <= 0.04
    assert roof.z0 == container.height


def test_desert_differs_from_industrial_in_data():
    ind, des = THEMES["industrial"], THEMES["desert"]
    assert ind.floor.rgb != des.floor.rgb and ind.sky != des.sky
    assert set(ind.wall_panels).isdisjoint(des.wall_panels)
    assert des.wall_panel_m < ind.wall_panel_m  # smaller blocks
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [40, 30],
            "walls": [{"a": [0, 0], "b": [40, 0]}],
            "covers": [{"points": [[20, 10], [25, 10], [25, 14], [20, 14]], "height": "full"}],
            "markers": {"spawn_a": [3, 25], "spawn_b": [37, 25], "objective": [20, 20]},
        }
    )
    a, b = scene_spec(layout, "industrial"), scene_spec(layout, "desert")
    assert a.sky != b.sky
    assert len(a.primitives) < len(b.primitives)  # more, smaller wall blocks


def test_unknown_theme_names_the_choices():
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [40, 30],
            "walls": [],
            "covers": [],
            "markers": {"spawn_a": [3, 25], "spawn_b": [37, 25], "objective": [20, 20]},
        }
    )
    with pytest.raises(ValueError, match="desert"):
        scene_spec(layout, "moon")


def test_no_code_branches_on_a_theme_name():
    scene = Path(__file__).parents[1] / "app" / "scene"
    for name in ("generators.py", "blender_build.py", "primitives.py"):
        text = (scene / name).read_text()
        assert "desert" not in text and "industrial" not in text, name
