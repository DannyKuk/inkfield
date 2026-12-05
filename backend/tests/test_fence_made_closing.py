"""A closing that an approved border fence made gets no gap fence, no barrier and no near-gap."""

import math

from app.agent.check_stage import check_layout
from app.fixes.fences import ALL_ID, openings
from app.layout import Layout
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import map_area, open_gaps
from app.rules.snap import snapped
from app.scene.build import scene_spec
from app.scene.placement import Placement
from tests.test_border_reference import MAPS, loose
from tests.test_edit_outside import FENCE, FENCED, covers, moved
from tests.test_fences import all_cards

GAP_39 = "Add a low fence across the 3.9"
EDGE_37 = "Add a 3.7 m"
EDGE_29 = "Add a 29 m"
MADE = ((35.13, 5.22), (34.02, 6.42))  # the 1.6 m closing the 3.7 m fence makes on seed 59


def approve(layout: Layout, start: str) -> Layout:
    option = next(o for o in all_cards(layout)["options"] if o["label"].startswith(start))
    return Layout.model_validate(option["after"])


def labels(layout: Layout) -> list[str]:
    return [o["label"] for o in all_cards(layout)["options"]]


def near(line, gap) -> bool:
    return any(
        math.dist(line[0], p) < 0.1 and math.dist(line[1], q) < 0.1 for p, q in (gap, gap[::-1])
    )


def test_seed_59_as_drawn_has_all_four_cards():
    found = labels(loose(59))
    assert len(found) == 4 and found[0] == "Fence all openings"


def test_a_closing_the_border_fence_made_gets_no_gap_card():
    fenced = approve(loose(59), EDGE_37)
    found = all_cards(fenced)["options"]
    assert not any(o["label"].startswith("Add a low fence across the 1.6") for o in found)
    assert found[1]["label"].startswith(GAP_39) and found[2]["label"].startswith(EDGE_29)
    assert len(found) == 3
    every = found[0]
    assert every["id"] == ALL_ID and len(every["actions"]) == 2
    assert not any(near(g, MADE) for g in openings(fenced))


def test_the_gap_fenced_first_leaves_only_the_long_edge():
    gap_first = approve(loose(59), GAP_39)
    fenced = approve(gap_first, EDGE_37)
    assert [o["id"] for o in all_cards(fenced)["options"]] == ["fence_1"]
    assert labels(fenced)[0].startswith(EDGE_29)


def test_the_other_edge_makes_no_closing_and_the_cards_stay():
    found = labels(approve(loose(59), EDGE_29))
    assert len(found) == 3 and found[0] == "Fence all openings"
    assert found[1].startswith(GAP_39) and found[2].startswith(EDGE_37)


def test_a_real_gap_beside_a_border_fence_keeps_its_card():
    fenced = approve(approve(MAPS[27], "Add a low fence across the 3.7"), "Add a 14.3 m")
    assert labels(fenced) == ["Add a low fence across the 2 m opening, 14.3 m from spawn A"]


def test_a_crate_the_user_drew_where_the_fence_goes_does_not_count_as_a_fence():
    fenced = approve(loose(59), EDGE_37)
    crate = fenced.model_copy(
        update={"covers": [c.model_copy(update={"fence": False}) for c in fenced.covers]}
    )
    assert any(near(g, MADE) for g in openings(crate))


def barriers(layout: Layout):
    return check_layout(layout.model_dump(mode="json"))["barriers"]


def test_the_made_closing_is_an_open_gap_on_the_fenced_layout_alone():
    fenced = approve(loose(59), EDGE_37)
    config = load_config()
    grid = Grid.from_layout(fenced)
    raw = open_gaps(
        snapped(fenced), grid, ~map_area(fenced, grid, config), config["map_area"]["max_gap_m"]
    )
    assert any(near(g, MADE) for g in raw)


def test_the_check_report_and_the_scene_hold_no_barrier_across_the_made_closing():
    drawn, fenced = loose(59), approve(loose(59), EDGE_37)
    assert len(barriers(drawn)) == 4
    assert barriers(fenced) == barriers(drawn)
    boxes = [s for s in scene_spec(fenced).primitives if s.name == "barrier"]
    assert len(boxes) == 4


def test_a_gap_fence_does_not_take_its_own_barrier_away():
    assert barriers(approve(loose(59), GAP_39)) == barriers(loose(59))


def test_tall_props_keep_clear_of_the_real_gap_and_not_of_the_made_one():
    ends = Placement(approve(loose(59), EDGE_37))._gaps
    assert ends is not None
    found = [(tuple(a), tuple(b)) for a, b in zip(*ends, strict=True)]
    assert len(found) == 1 and not near(found[0], MADE)  # the 3.9 m gap only


def test_a_fence_dragged_off_its_gap_leaves_no_card_on_either_reading():
    assert openings(covers(FENCED, moved(FENCE, -1, 1))) == []
