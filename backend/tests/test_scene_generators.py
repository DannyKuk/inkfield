import hashlib
import json
import math
import random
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
    "fence": {"points": [[2, 2], [6, 2], [6, 2.4], [2, 2.4]]},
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
    assert {s.name for s in shapes["fence"]} == {"fence", "fence_post", "fence_rail"}
    assert max(th.fence.post_bevel_m, th.fence.rail_bevel_m) <= 0.04
    container, roof = shapes["full_cover"]
    assert container.height >= 2.5
    assert th.full_cover_roof_inset_m > 0  # the roof stays inside the drawn footprint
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


def _cross(a, b, c, d):
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _edges(poly):
    return list(zip(poly, poly[1:] + poly[:1], strict=True))


def _self_crossing(poly):
    edges = _edges(poly)
    return any(
        _cross(*a, *b) for i, a in enumerate(edges) for b in edges[i + 2 : len(edges) - (i == 0)]
    )


def _assert_roof_is_clean(roof, poly):
    assert all(_inside(p, poly) for p in roof)
    assert not any(_cross(*a, *b) for a in _edges(roof) for b in _edges(poly))
    assert not _self_crossing(roof)


def test_roof_inset_stays_inside_a_jagged_outline():
    from app.scene.generators import inset_polygon

    # A reflex corner (-2.1, 3.0) next to a thin strip: a plain mitre put the roof 20 cm outside.
    poly = [(7.2, 9.0), (-4.5, 9.3), (-2.1, 3.0), (-7.2, 4.8), (-3.9, 1.8)]
    roof = inset_polygon(poly, 0.1)
    _assert_roof_is_clean(roof, poly)
    assert roof != poly


def test_a_reflex_corner_near_a_strip_is_held_back_and_the_other_corners_are_not():
    from app.scene.generators import inset_polygon

    # A 0.3 m strip along the top, above a slot: the slot's reflex corners are 0.3 m from the top.
    poly = [(0, 0), (20, 0), (20, 20), (12, 20), (12, 0.3), (8, 0.3), (8, 20), (0, 20)]
    roof = inset_polygon(poly, 0.1)
    moved = [math.dist(a, b) for a, b in zip(roof, poly, strict=True)]
    full = 0.1 * math.sqrt(2)  # a right-angle corner moves d / cos(45 deg)
    assert moved[4] == pytest.approx(0.4 * 0.3)  # held to its share of the room
    assert moved[5] == pytest.approx(0.4 * 0.3)
    for i in (0, 1, 2, 3, 6, 7):
        assert moved[i] == pytest.approx(full)  # the roof is not shrunk all over
    _assert_roof_is_clean(roof, poly)


def test_roof_inset_stays_inside_random_star_shaped_outlines():
    from app.scene.generators import inset_polygon

    rng = random.Random(126)
    checked = 0
    for _ in range(500):
        angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(rng.randint(5, 14)))
        radii = [rng.uniform(0.3, 4.0) for _ in angles]
        poly = [(math.cos(a) * r, math.sin(a) * r) for a, r in zip(angles, radii, strict=True)]
        if not _self_crossing(
            poly
        ):  # a wedge wider than half a turn can fold the outline over itself
            _assert_roof_is_clean(inset_polygon(poly, 0.1), poly)
            checked += 1
    assert checked > 400


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize("height", [2.5, 3.0, 6.0])
def test_a_requested_wall_height_is_exact_in_every_theme(theme, height):
    shapes = GENERATORS["wall"].run(THEMES[theme], {**EXAMPLES["wall"], "height": height})
    assert {s.size[2] for s in shapes if s.name == "wall"} == {height}


def _geometry_digest(spec, theme):
    """Hash of every shape without its colours, plus which of the theme's materials each picked."""
    pool = [*theme.wall_panels, *theme.low_cover_items, *theme.full_cover_items]
    shapes = []
    for p in (p for p in spec.primitives if p.name != "barrier"):  # added to pinned scenes
        pick = pool.index(p.material) if p.material in pool else -1
        shapes.append({**p.model_dump(mode="json", exclude={"material"}), "pick": pick})
    blob = json.dumps({"shapes": shapes, "size_m": spec.size_m}).encode()
    return hashlib.sha256(blob).hexdigest()


# Walls, cover and markers with their random material picks; colours and lighting may change.
INDUSTRIAL_GEOMETRY_HASHES = {
    ("paper-sketch", 1): "6d6cca0e6a76ee2cd921c394d5df9d773b4d07061433267b3c11ae192ab83b46",
    ("paper-sketch", 7): "8285ba3755823af4ac9417b4c485707308dd0c3596a29bf0f6b33fe3aaa6202a",
    ("digital-sketch", 1): "81cd59e8ebce39e42d05bc2bfc65ace8f69725d5703dd5703bd6e6448aa25939",
    ("digital-sketch", 7): "6d16bdfccc8363822bedace9975c6db9ce7993e15c541098c4c0f93c2975af00",
}


@pytest.mark.parametrize(("sample", "seed"), sorted(INDUSTRIAL_GEOMETRY_HASHES))
def test_industrial_geometry_is_pinned(sample, seed):
    path = Path(__file__).parent / "fixtures" / f"{sample}.layout.json"
    spec = scene_spec(Layout.model_validate_json(path.read_text()), "industrial", seed)
    digest = _geometry_digest(spec, INDUSTRIAL)
    assert digest == INDUSTRIAL_GEOMETRY_HASHES[(sample, seed)]


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_lighting_is_theme_data_and_reaches_the_spec(theme):
    th = THEMES[theme]
    light = th.lighting
    assert 0 < light.sun_elevation_deg < 90 and light.sun_energy > 0 and light.ambient > 0
    assert all(0 <= c <= 1 for c in light.sun_color)
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [40, 30],
            "walls": [],
            "covers": [],
            "markers": {"spawn_a": [3, 25], "spawn_b": [37, 25], "objective": [20, 20]},
        }
    )
    assert scene_spec(layout, theme).lighting == light


def test_themes_light_the_scene_differently():
    ind, des = THEMES["industrial"].lighting, THEMES["desert"].lighting
    assert ind != des
    assert des.sun_elevation_deg < ind.sun_elevation_deg  # a low sun throws longer shadows
    assert des.sun_color[2] < ind.sun_color[2]  # warmer light
