"""A border round every map: the open edges, the fence along them, its card, barrier and props."""

import math
from pathlib import Path

import numpy as np
import pytest
from scipy.ndimage import binary_dilation

from app.agent import check_stage, stubs
from app.fixes.actions import ActionRefused, parse_actions
from app.fixes.fences import (
    HALF_THICKNESS_M,
    AddBorder,
    add_border,
    applied,
    border_pieces,
    borders,
    fence_cards,
    no_bots,
)
from app.layout import Layout
from app.rules.base import check
from app.rules.border import open_edges
from app.rules.grid import Grid
from app.rules.map_area import _box, _reached, map_area
from app.scene.build import scene_spec
from app.scene.placement import Placement
from tests.test_map_area import sample
from tests.test_rules_geometry import make

pytestmark = pytest.mark.real_stages  # the real rules engine for every check

FAIR = stubs.playtest(5)
FIXTURES = Path(__file__).parent / "fixtures"
LAMP = {"variant": "post", "height": 3.0, "rotation_deg": 0.0}


def without(layout: Layout, walls: list[int]) -> Layout:
    """The sample with some walls taken out, by their place in the fixture."""
    kept = [w for i, w in enumerate(layout.walls) if i not in walls]
    return layout.model_copy(update={"walls": kept})


def cards(layout: Layout) -> dict:
    report = check_stage.check_layout(layout.model_dump(mode="json"))
    return fence_cards(layout, report, FAIR, no_bots(FAIR, check_stage.check_layout))


def borders_of(found: dict) -> list[dict]:
    return [o for o in found["options"] if o["actions"][0]["action"] == "add_border"]


def at_the_box(layout: Layout) -> int:
    """Walk cells (covers count) beside the ground outside the map area's box."""
    grid = Grid.from_layout(layout)
    walk = _reached(layout, grid.with_blocked(~map_area(layout, grid)))
    off = np.pad(~_box(layout, grid), 1, constant_values=True)
    return int((walk & binary_dilation(off, np.ones((3, 3), bool))[1:-1, 1:-1]).sum())


def rule(layout: Layout, rule_id: int):
    return next(r for r in check(layout) if r.id == rule_id)


def test_the_paper_samples_wide_gap_gets_a_card_after_the_gaps():
    found = cards(sample("paper"))
    gap, edge = found["options"]  # #260's 2.9 m gap first, then the 14.8 m top-left opening
    assert gap["actions"][0]["action"] == "add_fence"
    assert edge["label"] == (
        "Add a 15.1 m low fence along the open edge at (15.4, 11.7), 14.4 m from spawn A"
    )
    assert edge["actions"][0] == {
        "action": "add_border",
        "points": [[8.4, 12.2], [8.4, 11.7], [23.0, 11.7]],  # down to wall 7's end, to wall 0
        "ring": False,
    }
    assert edge["cost"] == 3.0 and edge["reason"].startswith("Shows where the map ends")


def test_a_border_fence_leaves_the_map_area_and_seals_the_walk():
    layout = sample("paper")
    (edge,) = open_edges(layout)
    after = add_border(layout, AddBorder(points=list(edge.points)))
    grid = Grid.from_layout(layout)
    assert (map_area(after, grid) == map_area(layout, grid)).all()
    assert at_the_box(layout) > 0 and at_the_box(after) == 0  # nobody walks to the box any more
    assert borders(after) == []  # fenced: no card again
    assert open_edges(after) == open_edges(layout)  # found with the walls alone: the barrier stays


def test_a_missing_side_with_ground_round_a_wall_end_is_closed_to_that_end():
    layout = without(sample("digital"), [4, 5])  # the right side gone
    (edge,) = open_edges(layout)
    assert edge.points[-1] == (57.1, 36.5)  # closed to wall 6's end, the strip under it left off
    (card,) = borders_of(cards(layout))
    after = Layout.model_validate(card["after"])
    assert not rule(layout, 1).passed and rule(after, 1).passed  # spawns far apart, as drawn


def test_a_missing_bottom_is_closed_to_the_left_walls_end():
    layout = without(sample("paper"), [3, 4])
    bottom = open_edges(layout)[0]
    assert bottom.points[-2:] == ((8.4, 43.9), (10.0, 43.9))
    assert any(o["label"].startswith("Add a 59.6 m") for o in borders_of(cards(layout)))


def test_ground_the_user_kept_is_not_closed_off():
    layout = sample("paper").model_copy(update={"outside": []})  # kept on the map
    edges = open_edges(layout)
    round_it = max(edges, key=lambda e: e.length_m)
    assert (10.0, 43.9) not in round_it.points  # no closing to wall 5's end into the kept ground
    found = cards(layout)
    assert [o["label"][:13] for o in borders_of(found)] == ["Add a 15.1 m "]
    assert any("86.7 m open edge" in n and "rule 9" in n for n in found["notes"])


def test_no_walls_gives_one_ring_round_the_sheet():
    layout = sample("digital").model_copy(update={"walls": []})
    (edge,) = open_edges(layout)
    assert edge.ring and edge.points == ((0.2, 0.2), (79.8, 0.2), (79.8, 44.8), (0.2, 44.8))
    (card,) = cards(layout)["options"]
    assert card["label"] == "Add a 248.4 m low fence round the whole map"
    assert len(Layout.model_validate(card["after"]).covers) == len(layout.covers) + 4


def test_no_outline_refused_by_the_keep_out_still_gets_its_barriers():
    layout = without(sample("digital"), [4, 5, 6, 7, 8, 9, 10])
    found = cards(layout)
    assert found["options"] == []
    assert any("from spawn A" in n and "stay 4 m" in n for n in found["notes"])
    segments = sum(len(e.segments) for e in open_edges(layout))
    barriers = [s for s in scene_spec(layout).primitives if s.name == "barrier"]
    assert segments >= 3 and len(barriers) == segments


@pytest.mark.parametrize(
    "name", ["digital-sketch", "planted-no-cover-a", "planted-x-near-b"]
)  # closed outlines; the planted ones on the sheet's edge
def test_a_closed_outline_has_no_open_edge(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    assert open_edges(layout) == []


def test_corners_close_and_the_ends_meet_the_walls_without_overhang():
    pieces = border_pieces(AddBorder(points=[(8.4, 12.2), (8.4, 11.7), (23.0, 11.7)]))
    h = HALF_THICKNESS_M
    assert pieces[0][0] == (8.4, 12.2) and pieces[-1][1] == (23.0, 11.7)
    assert math.isclose(pieces[0][1][1], 11.7 - h) and math.isclose(pieces[1][0][0], 8.4 - h)
    ring = border_pieces(AddBorder(points=[(0.2, 0.2), (9.8, 0.2), (9.8, 4.8)], ring=True))
    assert len(ring) == 3 and all(math.dist(a, b) > 4 for a, b in ring)


def test_a_tall_prop_keeps_3_m_from_the_edge_fenced_or_not():
    layout = sample("paper")
    (edge,) = open_edges(layout)
    after = add_border(layout, AddBorder(points=list(edge.points)))
    for lay in (layout, after):
        lamp = Placement(lay).check("lamp", {**LAMP, "x": 16.0, "y": 9.5})
        assert lamp.reason == "tall_near_opening"


def test_applying_a_border_card_gives_its_after():
    layout = sample("paper")
    (_, edge) = cards(layout)["options"]
    assert applied(layout.model_dump(mode="json"), edge) == edge["after"]


def test_luna_cannot_propose_a_border():
    raw = [{"action": "add_border", "points": [[8.4, 12.2], [23.0, 11.7]]}]
    for round_no in (1, 2, 3, 4):
        with pytest.raises(ActionRefused, match="unknown action 'add_border'"):
            parse_actions(round_no, raw)


def test_open_edges_are_the_same_in_any_wall_order():
    layout = without(sample("paper"), [3, 4])
    flipped = layout.model_copy(update={"walls": layout.walls[::-1]})
    assert open_edges(flipped) == open_edges(layout)
    assert np.isclose(sum(e.length_m for e in open_edges(layout)), 59.6 + 15.1, atol=0.1)


def test_a_map_without_walls_and_a_tiny_sheet_still_has_its_ring():
    layout = make(size=(10.0, 8.0), a=(2, 2), b=(8, 6), x=(5, 4))
    (edge,) = open_edges(layout)
    assert edge.ring and math.isclose(edge.length_m, 2 * (9.6 + 7.6))
