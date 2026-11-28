"""Glowing materials: which ones glow in the theme data, and that the glow reaches the .glb."""

import json
import struct

import pytest

from app.layout import Layout
from app.scene.build import build_in_blender, scene_spec
from app.scene.props import PROPS
from app.scene.runner import BlenderNotFound, find_blender
from app.scene.themes import THEMES, Material, Theme


def _materials(th: Theme) -> list[Material]:
    out: list[Material] = [
        th.floor,
        *th.wall_panels,
        th.wall_trim,
        th.wall_rail,
        *th.low_cover_items,
        *th.full_cover_items,
        th.full_cover_roof,
    ]
    pr = th.props
    out += [*pr.crates, pr.crate_strap, *pr.barrels, pr.barrel_band, *pr.sandbags]
    out += [pr.lamp_pole, *pr.rocks]
    return out


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_only_the_lamp_light_glows(theme):
    th = THEMES[theme]
    assert th.props.lamp_light.emit > 0
    assert all(m.emit == 0 for m in _materials(th))


@pytest.mark.blender
@pytest.mark.parametrize("theme", sorted(THEMES))
def test_a_lamp_light_glows_in_the_glb_and_nothing_else_does(tmp_path, theme):
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [20, 10],
            "walls": [{"a": [0, 0], "b": [20, 0]}],
            "covers": [{"points": [[8, 4], [12, 4], [12, 7], [8, 7]], "height": "low"}],
            "markers": {"spawn_a": [2, 8], "spawn_b": [18, 8], "objective": [10, 9]},
        }
    )
    spec = scene_spec(layout, theme)
    params = {"x": 5, "y": 5, "rotation_deg": 0, "height": 3.0, "variant": "arm"}
    lamp = PROPS["lamp"].run(THEMES[theme], params)
    spec = spec.model_copy(update={"primitives": [*spec.primitives, *lamp]})
    glb = tmp_path / "lamp.glb"
    build_in_blender(spec, glb)
    data = glb.read_bytes()
    gltf = json.loads(data[20 : 20 + struct.unpack("<I", data[12:16])[0]])
    glowing = [m for m in gltf["materials"] if any(m.get("emissiveFactor", [0, 0, 0]))]
    assert len(gltf["materials"]) > 1
    assert len(glowing) == 1
    strength = glowing[0]["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"]
    assert strength > 1
