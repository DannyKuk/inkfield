"""Prop generators: schemas, limits, shapes and the same output per seed (no Blender needed)."""

import math
import re

import pytest
from pydantic import ValidationError

from app.scene.primitives import Box, Disc, Prism
from app.scene.props import PROP_REACH_M, PROPS, REACH_TEXT, prop_tool_schemas, reach_m
from app.scene.themes import THEMES

INDUSTRIAL = THEMES["industrial"]
COMMON = {"x": 10, "y": 20, "rotation_deg": 30}
EXAMPLES = {
    "crate": [{"size": 1.0, "variant": v} for v in ("plain", "banded", "stacked")],
    "barrel": [{"radius": 0.3, "height": 0.9, "variant": v} for v in ("plain", "banded", "pair")],
    "sandbag_stack": [{"length": 2.0, "layers": 2, "variant": v} for v in ("straight", "curved")],
    "lamp": [{"height": 3.5, "variant": v} for v in ("post", "arm")],
    "rock": [{"radius": 0.8, "variant": v} for v in ("boulder", "slab", "cluster")],
}
CASES = [(n, {**COMMON, **p}) for n, ps in EXAMPLES.items() for p in ps]
IDS = [f"{n}-{p['variant']}" for n, p in CASES]


def _points(shape):
    """Outline points of a shape in Blender space, rotation included."""
    if isinstance(shape, Prism):
        return shape.points
    cx, cy, _ = shape.center
    if isinstance(shape, Disc):
        angles = [math.radians(a) for a in range(0, 360, 15)]
        return [(cx + shape.radius * math.cos(a), cy + shape.radius * math.sin(a)) for a in angles]
    c, s = math.cos(shape.rot_z), math.sin(shape.rot_z)
    hx, hy = shape.size[0] / 2, shape.size[1] / 2
    return [
        (cx + sx * hx * c - sy * hy * s, cy + sx * hx * s + sy * hy * c)
        for sx in (-1, 1)
        for sy in (-1, 1)
    ]


def _bottom(shape):
    if isinstance(shape, Prism):
        return shape.z0
    return shape.center[2] - (shape.size[2] if isinstance(shape, Box) else shape.depth) / 2


def _reach(shapes, x, y):
    return max(math.dist(p, (x, -y)) for s in shapes for p in _points(s))


def test_every_prop_has_a_strict_self_describing_schema():
    assert set(EXAMPLES) == set(PROPS)
    for s in prop_tool_schemas():
        schema = s["parameters"]
        assert s["description"], s["name"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])  # nothing optional
        for key, prop in schema["properties"].items():
            assert prop["description"], (s["name"], key)
            assert prop.get("enum") or ("minimum" in prop and "maximum" in prop), (s["name"], key)
        assert "Reach" in s["description"], s["name"]


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize(("name", "params"), CASES, ids=IDS)
def test_every_prop_builds_in_every_theme_and_is_deterministic(theme, name, params):
    shapes = PROPS[name].run(THEMES[theme], params, seed=3)
    assert shapes
    assert shapes == PROPS[name].run(THEMES[theme], params, seed=3)
    assert all(s.name for s in shapes)


@pytest.mark.parametrize(("name", "params"), CASES, ids=IDS)
def test_props_stand_on_the_floor_around_the_given_point(name, params):
    shapes = PROPS[name].run(INDUSTRIAL, params)
    assert min(_bottom(s) for s in shapes) == pytest.approx(0, abs=1e-9)
    assert _reach(shapes, params["x"], params["y"]) <= reach_m(name, params)
    assert all(p[1] < 0 for s in shapes for p in _points(s))  # layout y 20 is Blender y -20


def test_rotation_turns_clockwise_on_the_map():
    flat = {"x": 10, "y": 10, "rotation_deg": 0, "size": 1.0, "variant": "plain"}
    (a,) = PROPS["crate"].run(INDUSTRIAL, flat)
    (b,) = PROPS["crate"].run(INDUSTRIAL, {**flat, "rotation_deg": 90})
    assert a.rot_z == 0
    assert b.rot_z == pytest.approx(-math.pi / 2)
    # An arm lamp's light starts to the right of the pole; turned 90 degrees it is below it.
    lamp = {"x": 10, "y": 10, "height": 3.0, "variant": "arm"}
    for deg, dx, dy in ((0, 0.6, 0), (90, 0, -0.6)):
        shapes = PROPS["lamp"].run(INDUSTRIAL, {**lamp, "rotation_deg": deg})
        light = next(s for s in shapes if s.name == "lamp_light")
        assert light.center[0] - 10 == pytest.approx(dx, abs=1e-9)
        assert light.center[1] + 10 == pytest.approx(dy, abs=1e-9)  # down the page is -y in Blender


SMALLEST = {
    "crate": {"size": 0.4},
    "barrel": {"radius": 0.2, "height": 0.6},
    "sandbag_stack": {"length": 0.8, "layers": 1},
    "lamp": {"height": 2.0},
    "rock": {"radius": 0.3},
}
BIGGEST = {
    "crate": {"size": 3.0},
    "barrel": {"radius": 0.8, "height": 2.0},
    "sandbag_stack": {"length": 6.0, "layers": 3},
    "lamp": {"height": 8.0},
    "rock": {"radius": 3.0},
}


def _middle(name):
    return {k: (SMALLEST[name][k] + BIGGEST[name][k]) / 2 for k in SMALLEST[name]}


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize("name", sorted(BIGGEST))
def test_reach_holds_at_every_size_and_turn(theme, name):
    for size in (SMALLEST[name], _middle(name), BIGGEST[name]):
        for variant in (p["variant"] for p in EXAMPLES[name]):
            for deg in range(0, 360, 45):
                for seed in range(5):
                    params = {"x": 100, "y": 100, "rotation_deg": deg, "variant": variant, **size}
                    if "layers" in params:
                        params["layers"] = int(params["layers"])
                    shapes = PROPS[name].run(THEMES[theme], params, seed=seed)
                    assert _reach(shapes, 100, 100) <= reach_m(name, params), (name, variant, deg)


def test_the_listed_reach_is_the_reach_of_the_largest_size():
    for name, size in BIGGEST.items():
        assert PROP_REACH_M[name] == pytest.approx(reach_m(name, size), abs=0.005)


def test_a_small_prop_reaches_less_than_a_big_one():
    for name in BIGGEST:
        assert reach_m(name, SMALLEST[name]) < reach_m(name, BIGGEST[name])


def test_seeds_change_the_rock_shape():
    p = {**COMMON, "radius": 1.0, "variant": "boulder"}
    assert PROPS["rock"].run(INDUSTRIAL, p, seed=1) != PROPS["rock"].run(INDUSTRIAL, p, seed=2)


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("crate", {"size": 0.1}),
        ("crate", {"size": 3.5}),
        ("crate", {"variant": "round"}),
        ("crate", {"x": -1}),
        ("crate", {"x": 501}),
        ("crate", {"rotation_deg": 361}),
        ("crate", {"rotation_deg": float("nan")}),
        ("crate", {"colour": "red"}),
        ("crate", {"size": "1.0"}),
        ("barrel", {"radius": 0.1}),
        ("barrel", {"height": 2.5}),
        ("sandbag_stack", {"layers": 4}),
        ("sandbag_stack", {"layers": 0}),
        ("sandbag_stack", {"layers": 1.5}),
        ("sandbag_stack", {"length": 7.0}),
        ("lamp", {"height": 1.0}),
        ("lamp", {"height": 9.0}),
        ("rock", {"radius": 3.5}),
        ("rock", {"variant": "pebble"}),
    ],
)
def test_params_outside_the_limits_are_rejected(name, bad):
    ok = next(p for n, p in CASES if n == name)
    PROPS[name].run(INDUSTRIAL, ok)
    with pytest.raises(ValidationError):
        PROPS[name].run(INDUSTRIAL, {**ok, **bad})


@pytest.mark.parametrize("name", sorted(PROPS))
def test_a_missing_param_is_rejected(name):
    ok = next(p for n, p in CASES if n == name)
    for key in ok:
        with pytest.raises(ValidationError):
            PROPS[name].run(INDUSTRIAL, {k: v for k, v in ok.items() if k != key})


def test_props_use_only_their_theme_materials():
    for th in THEMES.values():
        pr = th.props
        allowed = {
            *pr.crates,
            pr.crate_strap,
            *pr.barrels,
            pr.barrel_band,
            *pr.sandbags,
            pr.lamp_pole,
            pr.lamp_light,
            *pr.rocks,
        }
        for name, params in CASES:
            assert {s.material for s in PROPS[name].run(th, params)} <= allowed


def test_sandbag_rows_are_stacked_and_stay_low():
    bag_h = INDUSTRIAL.props.sandbag_size_m[2]
    for layers in (1, 2, 3):
        params = {**COMMON, "length": 2.0, "layers": layers, "variant": "straight"}
        shapes = PROPS["sandbag_stack"].run(INDUSTRIAL, params)
        assert {round(s.center[2], 3) for s in shapes} == {
            round(bag_h * (i + 0.5), 3) for i in range(layers)
        }
        assert max(s.center[2] + s.size[2] / 2 for s in shapes) < 1.0


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_at_rotation_0_every_variant_lies_along_the_x_axis(theme):
    base = {"x": 50, "y": 50, "rotation_deg": 0}
    for name, params in (
        ("barrel", {"radius": 0.3, "height": 0.9, "variant": "pair"}),
        ("sandbag_stack", {"length": 2.0, "layers": 1, "variant": "straight"}),
        ("lamp", {"height": 3.0, "variant": "arm"}),
    ):
        shapes = PROPS[name].run(THEMES[theme], {**base, **params})
        xs = [p[0] for s in shapes for p in _points(s)]
        ys = [p[1] for s in shapes for p in _points(s)]
        assert max(xs) - min(xs) > 1.5 * (max(ys) - min(ys)), name  # longer along x than y


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_a_curved_stack_opens_toward_the_top_of_the_map_at_rotation_0(theme):
    params = {"x": 50, "y": 50, "rotation_deg": 0, "length": 3.0, "layers": 1, "variant": "curved"}
    bags = sorted(PROPS["sandbag_stack"].run(THEMES[theme], params), key=lambda s: s.center[0])
    layout_y = [-b.center[1] for b in bags]  # layout y grows down the page
    middle = layout_y[len(layout_y) // 2]
    assert layout_y[0] < middle - 0.1 and layout_y[-1] < middle - 0.1  # both ends are higher up


def _from_text(text: str, params: dict) -> float:
    """Evaluate a reach formula written for the model, e.g. "0.71 x size + 0.1 m"."""
    if "height / 5" in text:  # the lamp: 1 m, or height / 5 m when over 5 m tall
        assert re.search(r"\b1 m\b", text) and re.search(r"over 5 m|taller than 5 m", text), text
        return max(1.0, params["height"] / 5)
    m = re.fullmatch(r"([\d.]+) x (\w+)(?: \+ ([\d.]+))? m?", text.strip())
    assert m, text
    factor, field, plus = float(m[1]), m[2], float(m[3] or 0)
    return factor * params[field] + plus


SIZES = {
    "crate": [{"size": s} for s in (0.4, 1.0, 2.2, 3.0)],
    "barrel": [{"radius": r} for r in (0.2, 0.45, 0.8)],
    "sandbag_stack": [{"length": n} for n in (0.8, 2.0, 4.0, 6.0)],
    "lamp": [{"height": h} for h in (2.0, 5.0, 6.5, 8.0)],
    "rock": [{"radius": r} for r in (0.3, 1.0, 3.0)],
}


@pytest.mark.parametrize("name", sorted(PROPS))
def test_the_reach_the_model_is_told_is_the_reach_the_code_uses(name):
    docstring = next(g for g in prop_tool_schemas() if g["name"] == name)["description"]
    in_docstring = re.search(r"Reach (.+)\.$", docstring)
    assert in_docstring, docstring
    for params in SIZES[name]:
        want = reach_m(name, params)
        assert _from_text(REACH_TEXT[name], params) == pytest.approx(want), REACH_TEXT[name]
        assert _from_text(in_docstring[1], params) == pytest.approx(want), docstring
