"""Where props may stand: every example case, by its row id."""

from functools import cache

import pytest
from pydantic import ValidationError

from app.layout import Layout
from app.scene.placement import ALLOWED, REASONS, Placement, check_placement, prop_top_m
from app.scene.props import PROPS
from app.scene.themes import THEMES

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


def crate(x, y, size=0.8, variant="plain", turn=0.0):
    return "crate", {"x": x, "y": y, "rotation_deg": turn, "size": size, "variant": variant}


def barrel(x, y):
    p = {"x": x, "y": y, "rotation_deg": 0.0, "radius": 0.4, "height": 0.9, "variant": "plain"}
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
    "F4": ("DOC", crate(33.3, 21.0), "near_cover"),
    "F5": ("DOC", crate(16.0, 26.0), "near_cover"),
    "O1": ("DOC", lamp(14.0, 37.5), None),
    "O2": ("DOC", sandbags(25.0, 38.5), None),
    "O3": ("DOC", crate(20.0, 41.5), None),
    "O4": ("DOC", crate(20.0, 43.2), "off_floor"),
    "E1": ("WIDE", lamp(12.0, 38.5), "tall_near_opening"),
    "E2": ("WIDE", lamp(12.0, 40.5), None),
    "E3": ("WIDE", crate(12.0, 37.4), None),
    "E4": ("WIDE", crate(12.0, 37.0), "walk_ground"),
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
