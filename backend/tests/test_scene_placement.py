"""Where props may stand: every example case, by its row id."""

import math
from functools import cache

import numpy as np
import pytest
from pydantic import ValidationError

from app.layout import Layout
from app.scene.placement import (
    ALLOWED,
    REASONS,
    Placement,
    _to_boxes,
    check_placement,
    prop_top_m,
)
from app.scene.props import PROPS, reach_m
from app.scene.themes import THEMES
from tests.test_scene_props import _points

OUTLINE = [
    ((5.0, 5.0), (45.0, 5.0)),
    ((45.0, 5.0), (45.0, 36.0)),
    ((45.0, 36.0), (8.0, 33.0)),
]
LEFT = ((6.0, 30.5), (5.0, 5.0))
WIDE_LEFT = ((5.5, 28.5), (5.0, 5.0))


def square(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def ring(x0, y0, x1, y1):
    pts = square(x0, y0, x1, y1)
    return [(pts[i], pts[(i + 1) % 4]) for i in range(4)]


POCKET = ring(20.0, 10.0, 24.0, 14.0)
SLIT_POCKET = [
    ((30.0, 10.0), (34.0, 10.0)),
    ((30.0, 14.0), (34.0, 14.0)),
    *[((x, 10.0), (x, 11.55)) for x in (30.0, 34.0)],
    *[((x, 12.45), (x, 14.0)) for x in (30.0, 34.0)],
]
FILLED = ring(25.0, 24.0, 35.0, 31.0)
COVERS = [
    (square(30.0, 20.0, 32.0, 21.0), "low"),
    (square(14.0, 24.0, 18.0, 28.0), "full"),
    (square(25.0, 24.0, 35.0, 31.0), "full"),  # the walled area answered "solid block"
]


def layout(walls, covers=COVERS, outside=((6.25, 34.25),), a=(10.0, 20.0)) -> Layout:
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [50.0, 40.0],
            "walls": [{"a": list(p), "b": list(q)} for p, q in walls],
            "covers": [{"points": [list(p) for p in pts], "height": h} for pts, h in covers],
            "markers": {"spawn_a": list(a), "spawn_b": [40.0, 10.0], "objective": [25.0, 20.0]},
            "outside": [list(p) for p in outside],
        }
    )


INSIDE = [*POCKET, *SLIT_POCKET, *FILLED]
MAPS = {
    "DOC": lambda: layout([*OUTLINE, LEFT, *INSIDE]),
    "BESIDE": lambda: layout([*OUTLINE, LEFT, *INSIDE], a=(22.0, 14.9)),
    "WIDE": lambda: layout([*OUTLINE, WIDE_LEFT, *INSIDE], outside=()),
    "NOOUT": lambda: layout([], covers=[], outside=()),
}


@cache
def placement(name: str) -> Placement:
    return Placement(MAPS[name]())


def crate(x, y, size=1.0, variant="plain", turn=0.0):
    return "crate", {"x": x, "y": y, "rotation_deg": turn, "size": size, "variant": variant}


def barrel(x, y):
    p = {"x": x, "y": y, "rotation_deg": 0.0, "radius": 0.45, "height": 0.9, "variant": "plain"}
    return "barrel", p


def lamp(x, y, height=3.0):
    return "lamp", {"x": x, "y": y, "rotation_deg": 0.0, "height": height, "variant": "post"}


def sandbags(x, y):
    return "sandbag_stack", {
        "x": x, "y": y, "rotation_deg": 0.0, "length": 2.0, "layers": 3, "variant": "straight",
    }  # fmt: skip


CASES = {
    "W1": ("DOC", crate(20.0, 30.0), "walk_ground"),
    "W2": ("DOC", barrel(7.5, 7.5), "walk_ground"),
    "W3": ("DOC", lamp(38.0, 20.0, height=4.0), "walk_ground"),
    "F1": ("DOC", crate(46.1, 20.0, turn=45.0), "near_wall"),
    "F2": ("DOC", lamp(46.6, 20.0), None),
    "F3": ("DOC", barrel(4.95, 31.59), "near_wall"),
    "F4": ("DOC", crate(32.8, 21.0), "near_cover"),
    "F5": ("DOC", crate(16.0, 26.0), "near_cover"),
    "O1": ("DOC", lamp(14.0, 37.5), None),
    "O2": ("DOC", sandbags(25.0, 38.5), None),
    "O3": ("DOC", crate(20.0, 41.5), None),
    "O4": ("DOC", crate(20.0, 43.3), "off_floor"),
    "E1": ("WIDE", lamp(12.0, 38.5), "tall_near_opening"),
    "E2": ("WIDE", lamp(12.0, 40.5), None),
    "E3": ("WIDE", crate(12.0, 37.4), None),
    "E4": ("WIDE", crate(12.0, 36.7), "walk_ground"),
    "N1": ("NOOUT", lamp(51.5, 20.0), "tall_near_opening"),
    "N2": ("NOOUT", lamp(53.5, 20.0), "off_floor"),
    "N3": ("NOOUT", crate(52.0, 20.0), None),
    "G1": ("DOC", barrel(5.28, 33.12), None),
    "G2": ("DOC", lamp(5.28, 33.12), "tall_near_opening"),
    "G3": ("DOC", lamp(2.86, 35.06), None),
    "G4": ("DOC", barrel(6.22, 32.37), "near_gap"),
    "S1": ("DOC", crate(22.0, 12.0, size=1.0, variant="stacked"), None),
    "S2": ("BESIDE", crate(22.0, 12.0), "walk_ground"),
    "S3": ("DOC", crate(30.0, 27.5), "near_cover"),
    "S4": ("DOC", crate(32.0, 12.0, size=1.0, variant="stacked"), "blocks_sight"),
    "S5": ("DOC", crate(32.0, 12.0, size=0.9), None),
}


@pytest.mark.parametrize("row", list(CASES))
def test_each_example_case_gets_its_verdict_and_reason(row):
    map_name, (prop, params), reason = CASES[row]
    verdict = placement(map_name).check(prop, params)
    assert verdict.reason == reason
    assert verdict.allowed == (reason is None)
    assert verdict.text == (REASONS[reason] if reason else ALLOWED)


def test_only_the_doc_map_has_an_open_gap():
    assert placement("DOC")._gaps is not None and len(placement("DOC")._gaps[0]) == 1
    assert placement("WIDE")._gaps is None and placement("NOOUT")._gaps is None


@pytest.mark.parametrize(
    ("prop", "params", "top"),
    [
        (*crate(0, 0, size=1.0), 1.0),
        (*crate(0, 0, size=1.0, variant="banded"), 1.02),
        (*crate(0, 0, size=1.0, variant="stacked"), 1.7),
        (*barrel(0, 0), 0.9),
        (*sandbags(0, 0), 0.6),
        (*lamp(0, 0), 3.15),
        ("lamp", {**lamp(0, 0)[1], "variant": "arm"}, 3.03),
        ("rock", {"x": 0, "y": 0, "rotation_deg": 0, "radius": 1.0, "variant": "boulder"}, 0.88),
        ("rock", {"x": 0, "y": 0, "rotation_deg": 0, "radius": 1.0, "variant": "slab"}, 0.35),
        ("rock", {"x": 0, "y": 0, "rotation_deg": 0, "radius": 1.0, "variant": "cluster"}, 0.6),
    ],
)
def test_top_of_each_prop(prop, params, top):
    p = PROPS[prop].params.model_validate(params)
    assert prop_top_m(prop, p, THEMES["industrial"]) == pytest.approx(top)


def test_desert_sandbags_use_the_theme_bag_height():
    p = PROPS["sandbag_stack"].params.model_validate(sandbags(0, 0)[1])
    assert prop_top_m("sandbag_stack", p, THEMES["desert"]) == pytest.approx(0.66)


def test_bad_calls_raise_instead_of_getting_a_reason():
    with pytest.raises(ValueError, match="Unknown prop"):
        placement("NOOUT").check("tree", {})
    with pytest.raises(ValidationError):
        placement("NOOUT").check("crate", {**crate(52.0, 20.0)[1], "size": 9.0})


def test_a_tall_prop_seen_from_one_side_only_blocks_nothing():
    # S4 with the right slit walled shut: walk ground still sees the crate, but nothing behind it
    shut = [w for w in SLIT_POCKET if w[0][0] != 34.0] + [((34.0, 10.0), (34.0, 14.0))]
    ground = Placement(layout([*OUTLINE, LEFT, *POCKET, *shut, *FILLED]))
    assert ground._sight.visible_from((32.0, 12.0), ground._seen_from).any()
    assert ground.check(*crate(32.0, 12.0, size=1.0, variant="stacked")).allowed


def test_a_sightline_off_the_centre_still_counts():
    # the line through both slits passes beside this lamp's centre, not through it
    assert placement("DOC").check(*lamp(31.75, 11.75)).reason == "blocks_sight"


def test_check_placement_checks_one_call():
    assert check_placement(MAPS["NOOUT"](), *crate(52.0, 20.0)).allowed


BIGGEST = {  # the largest of each tool, with the variants that reach furthest
    "crate": [{"size": 3.0, "variant": v} for v in ("plain", "stacked")],
    "barrel": [{"radius": 0.8, "height": 2.0, "variant": "pair"}],
    "sandbag_stack": [{"length": 6.0, "layers": 3, "variant": v} for v in ("straight", "curved")],
    "lamp": [{"height": 8.0, "variant": v} for v in ("post", "arm")],
    "rock": [{"radius": 3.0, "variant": v} for v in ("boulder", "cluster")],
}
BIG_CASES = [(n, p) for n, ps in BIGGEST.items() for p in ps]
BIG_IDS = [f"{n}-{p['variant']}" for n, p in BIG_CASES]


def _dist_to_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _dist_to_rect(pt, points):
    xs, ys = [q[0] for q in points], [q[1] for q in points]
    dx = max(min(xs) - pt[0], pt[0] - max(xs), 0)
    dy = max(min(ys) - pt[1], pt[1] - max(ys), 0)
    return math.hypot(dx, dy)


@pytest.mark.parametrize(("name", "params"), BIG_CASES, ids=BIG_IDS)
def test_the_biggest_props_keep_clear_of_walls_cover_spawns_and_walk_ground(name, params):
    place, lay, theme = placement("DOC"), MAPS["DOC"](), THEMES["industrial"]
    walls = [(w.a, w.b) for w in lay.walls]
    markers = [lay.markers.spawn_a, lay.markers.spawn_b, lay.markers.objective]
    m = int(theme.floor_margin_m)
    allowed = 0
    for y in range(0, 40 + m + 1, 2):
        for x in range(0, 50 + m + 1, 2):
            for turn in (0.0, 37.0, 90.0):
                p = {"x": float(x), "y": float(y), "rotation_deg": turn, **params}
                if not place.check(name, p).allowed:
                    continue
                allowed += 1
                shapes = PROPS[name].run(theme, p, seed=int(turn))
                for px, py in ((px, -py) for s in shapes for px, py in _points(s)):
                    pt = (px, py)
                    assert min(_dist_to_segment(pt, a, b) for a, b in walls) >= 0.5  # box + 0.3
                    assert all(_dist_to_rect(pt, c.points) >= 0.3 for c in lay.covers)
                    assert all(math.dist(pt, mk) > 0.5 for mk in markers)
                    assert _to_boxes(pt, place._walk).min() > 0  # not on a walk cell
    assert allowed, "a big prop fits nowhere on the map: the test would check nothing"


def test_the_clearance_grows_with_the_size_of_the_prop():
    at = {"x": 46.0, "y": 20.0, "rotation_deg": 0.0, "variant": "plain"}  # 0.76 m from the wall box
    assert placement("DOC").check("crate", {**at, "size": 0.4}).allowed
    assert placement("DOC").check("crate", {**at, "size": 1.0}).reason == "near_wall"
    assert placement("DOC").check("crate", {**at, "size": 3.0}).reason == "near_wall"
    far = {**at, "x": 47.0}  # 1.76 m: room for a 1.0 crate (needs 1.11), not a 3.0 one (needs 2.53)
    assert placement("DOC").check("crate", {**far, "size": 1.0}).allowed
    assert placement("DOC").check("crate", {**far, "size": 3.0}).reason == "near_wall"


def test_a_tall_big_prop_is_checked_as_tall():
    theme = THEMES["industrial"]
    stacked = {"x": 1.0, "y": 1.0, "rotation_deg": 0.0, "size": 3.0, "variant": "stacked"}
    top = prop_top_m("crate", PROPS["crate"].params.model_validate(stacked), theme)
    assert top == pytest.approx(5.1)
    lamp8 = {"x": 38.0, "y": 20.0, "rotation_deg": 0.0, "height": 8.0, "variant": "post"}
    assert placement("DOC").check("lamp", lamp8).reason == "walk_ground"
    # walls 2 m off: the big crate is refused for room before sight is looked at
    slit = {**stacked, "x": 32.0, "y": 12.0}
    assert placement("DOC").check("crate", slit).reason == "near_wall"
    # an 8 m lamp keeps 3 m from the opening on top of its 1.6 m reach: G3's spot is now too close
    g3 = {"x": 2.86, "y": 35.06, "rotation_deg": 0.0, "height": 8.0, "variant": "post"}
    assert placement("DOC").check("lamp", g3).reason == "tall_near_opening"
    assert placement("DOC").check("lamp", {**g3, "x": 3.0, "y": 38.0}).allowed


# A 16 m pocket with a 0.9 m slit in both side walls, in line with spawn A and the objective.
BIG_POCKET = Layout.model_validate(
    {
        "version": 1,
        "size_m": [50.0, 40.0],
        "walls": [
            {"a": list(a), "b": list(b)}
            for a, b in [
                ((12.0, 8.0), (28.0, 8.0)),
                ((12.0, 24.0), (28.0, 24.0)),
                *[((x, 8.0), (x, 15.55)) for x in (12.0, 28.0)],
                *[((x, 16.45), (x, 24.0)) for x in (12.0, 28.0)],
            ]
        ],
        "covers": [],
        "markers": {"spawn_a": [5.0, 16.0], "spawn_b": [45.0, 30.0], "objective": [40.0, 16.0]},
        "outside": [],
    }
)


@cache
def big_pocket() -> Placement:
    return Placement(BIG_POCKET)


@pytest.mark.parametrize("share", [0.0, 0.3, 0.6, 0.9])  # how far off the line, of the reach
@pytest.mark.parametrize("name", ["crate", "rock", "lamp"])
def test_a_big_tall_prop_off_the_line_of_sight_still_blocks_it(name, share):
    tall = {
        "crate": {"size": 3.0, "variant": "stacked"},
        "rock": {"radius": 3.0, "variant": "boulder"},
        "lamp": {"height": 8.0, "variant": "post"},
    }[name]
    off = share * reach_m(name, tall)
    at = {"x": 20.0, "y": 16.0 + off, "rotation_deg": 0.0, **tall}
    assert big_pocket().check(name, at).reason == "blocks_sight"


def test_the_same_prop_clear_of_the_line_and_a_low_one_on_it_are_allowed():
    stacked = {"size": 3.0, "variant": "stacked", "rotation_deg": 0.0}
    assert big_pocket().check("crate", {**stacked, "x": 20.0, "y": 19.0}).allowed  # 3 m off
    low = {
        "x": 20.0,
        "y": 16.0,
        "rotation_deg": 0.0,
        "length": 6.0,
        "layers": 3,
        "variant": "straight",
    }
    assert big_pocket().check("sandbag_stack", low).allowed  # under 1 m: sight passes over


def test_the_footprint_is_sampled_closely_even_at_the_largest_reach():
    from app.scene.placement import SAMPLE_GAP_M, _footprint_samples

    for reach in (0.5, 1.0, 2.23, 3.9):
        pts = np.array(_footprint_samples((0.0, 0.0), reach))
        # every point of the disc is within the sample gap of a sample
        probe = np.array(
            [
                (x, y)
                for x in np.linspace(-reach, reach, 41)
                for y in np.linspace(-reach, reach, 41)
                if math.hypot(x, y) <= reach
            ]
        )
        gap = np.hypot(
            probe[:, None, 0] - pts[None, :, 0], probe[:, None, 1] - pts[None, :, 1]
        ).min(axis=1)
        assert gap.max() <= SAMPLE_GAP_M
