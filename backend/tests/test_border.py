"""A border round every map: the open edges, the fence along them, its card, barrier and props."""

import math
import time
from pathlib import Path

import numpy as np
import pytest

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
    openings,
)
from app.layout import Layout, Wall
from app.rules.base import check
from app.rules.border import _open_edges, open_edges
from app.rules.border import at_the_box as walls_and_covers_at_the_box
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import box_line, map_area
from app.scene.build import scene_spec
from app.scene.placement import Placement
from tests.test_fences import answered
from tests.test_map_area import SLANTED, sample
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
    return int(walls_and_covers_at_the_box(layout).sum())


def rule(layout: Layout, rule_id: int):
    return next(r for r in check(layout) if r.id == rule_id)


def test_the_paper_samples_wide_gap_gets_a_card_after_the_gaps():
    found = cards(sample("paper"))
    gap, edge = found["options"]  # the 2.9 m gap first, then the 14.8 m top-left opening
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
    new = after.covers[len(layout.covers) :]
    assert new and all(c.fence and c.height == "low" for c in new)  # built as a railing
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


def test_no_outline_grows_the_map_so_one_fence_fits_its_whole_edge():
    layout = without(sample("digital"), [4, 5, 6, 7, 8, 9, 10])
    found = cards(layout)
    # the box grew 4.2 m past A and B, so the fence keeps out of their 4 m everywhere
    assert [o["label"] for o in found["options"]] == [
        "Add a 157.4 m low fence along the open edge at (57.1, 17.6), 8.2 m from spawn B"
    ]
    assert found["notes"] == []
    segments = sum(len(e.segments) for e in open_edges(layout))
    barriers = [s for s in scene_spec(layout).primitives if s.name == "barrier"]
    assert segments >= 3 and len(barriers) == segments


def moved(layout: Layout, **markers) -> Layout:
    return layout.model_copy(update={"markers": layout.markers.model_copy(update=markers)})


@pytest.mark.parametrize(
    "layout, label",
    [
        (  # B outside the outline's right wall: the right grows 4.2 m past it
            moved(sample("paper"), spawn_b=(64.7, 18.7)),
            "Add a 109.2 m low fence along the open edge at (60, 9.2), 10.6 m from spawn B",
        ),
        (  # a C opening right, A on the box's left: the left grows 4.2 m past it
            make(
                size=(60.0, 40.0),
                walls=[((30, 10), (40, 10)), ((30, 10), (30, 30)), ((30, 30), (40, 30))],
                a=(10, 20),
                b=(35, 20),
                x=(15, 20),
            ),
            "Add a 111.1 m low fence along the open edge at (14.3, 7), 13 m from X",
        ),
        (  # the left side missing, A 2.6 m in from it: A now walks round wall 3's end too
            moved(without(sample("paper"), [5, 6, 7]), spawn_a=(15.0, 25.9)),
            "Add a 49.2 m low fence along the open edge at (10, 23.3), 5.6 m from spawn A",
        ),
    ],
    ids=["spawn-outside-the-outline", "c-opening", "a-near-the-missing-left"],
)
def test_a_marker_on_an_open_side_gets_room_for_its_border_fence(layout, label):
    assert label in [o["label"] for o in borders_of(cards(layout))]


def test_a_custom_gap_size_moves_the_map_and_the_fences_line_together():
    # with gaps up to 2 m closed, SLANTED's 3.2 m gap stays open: X in its mouth grows the left
    cfg = load_config()
    cfg["map_area"]["max_gap_m"] = 2.0
    layout = make(**dict(SLANTED, x=(9.0, 31.5)))
    (edge,) = open_edges(layout, cfg)
    assert min(x for x, _ in edge.points) == box_line(layout, max_gap_m=2.0)[0] == 2.6
    grid = Grid.from_layout(layout)
    assert map_area(layout, grid, cfg)[grid.cell_of((3.0, 20.0))]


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


def barrier_count(layout: Layout) -> int:
    return len([s for s in scene_spec(layout).primitives if s.name == "barrier"])


def crated(layout: Layout, points: list[list[float]]) -> Layout:
    covers = [*layout.model_dump(mode="json")["covers"], {"points": points, "height": "low"}]
    return Layout.model_validate({**layout.model_dump(mode="json"), "covers": covers})


def test_a_users_cover_on_the_line_leaves_the_edge_its_card_while_it_is_still_open():
    corner = crated(sample("paper"), [[8.3, 11.6], [9.3, 11.6], [9.3, 12.1], [8.3, 12.1]])
    assert at_the_box(corner) > 0  # the markers still walk out past the crate
    assert [round(e.length_m, 1) for e in borders(corner)] == [15.1]
    walls = [((5, 5), (15, 5)), ((25, 5), (45, 5)), ((45, 5), (45, 25)), ((5, 25), (45, 25))]
    walls.append(((5, 5), (5, 25)))
    run = make(size=(50.0, 30.0), walls=walls, a=(10, 15), b=(40, 15), x=(25, 20))
    crate = make(
        size=(50.0, 30.0),
        walls=walls,
        covers=[([[19.5, 4.5], [20.5, 4.5], [20.5, 5.5], [19.5, 5.5]], "low")],
        a=(10, 15),
        b=(40, 15),
        x=(25, 20),
    )
    (edge,) = borders(run)
    assert [e.points for e in borders(crate)] == [edge.points]
    assert borders_of(cards(crate))  # the card is still offered


def test_an_approved_fence_keeps_the_edges_and_barriers_of_kept_ground_and_refused_edges():
    for layout in (
        sample("paper").model_copy(update={"outside": []}),  # case 11: the ground kept
        without(sample("paper"), [0, 1, 7]),  # case 7: both edges refused
    ):
        edges = open_edges(layout)
        fenced = layout
        for e in edges:
            fenced = add_border(fenced, AddBorder(points=list(e.points), ring=e.ring))
        assert open_edges(fenced) == edges
        barriers = [s for s in scene_spec(fenced).primitives if s.name == "barrier"]
        assert len(barriers) == len(
            [s for s in scene_spec(layout).primitives if s.name == "barrier"]
        )


def test_a_hole_a_gaps_closing_shuts_is_the_gaps_card_and_barrier_only():
    walls = list(sample("paper").walls)
    walls[0] = Wall(a=(10.107, 10.96), b=walls[0].b)  # as read: a 2.2 m pen gap at the corner
    pen = answered(sample("paper").model_copy(update={"walls": walls}))
    assert open_edges(pen) == []
    labels = [o["label"][:41] for o in cards(pen)["options"]]
    assert labels == [
        "Add a low fence across the 2.9 m opening ",
        "Add a low fence across the 2.2 m opening ",
    ]
    barriers = [s for s in scene_spec(pen).primitives if s.name == "barrier"]
    assert len(barriers) == 2  # one per gap, none for the corner as an edge


@pytest.mark.parametrize(
    "walls, expected, refused",
    [
        ([0, 1], ["Add a 55 m low fence along the open edge"], []),  # case 2: a U open at the top
        ([5, 6, 7], ["Add a 44.3 m low fence along the open edge"], []),  # case 3: no left side
        ([0, 1, 7], [], ["66.7 m open edge", "55 m open edge"]),  # case 7: unequal arms
        # case 8b: the top-left (grown past A) is refused at wall 9's free end, 3.5 m from B
        (list(range(8)), ["Add a 48.8 m low fence along the open edge"], ["58.5 m"]),
    ],
    ids=["case-2", "case-3", "case-7", "case-8b"],
)
def test_the_tables_open_sides(walls, expected, refused):
    found = cards(without(sample("paper"), walls))
    assert [o["label"][: len(e)] for o, e in zip(borders_of(found), expected, strict=True)] == [
        *expected
    ]
    notes = [n for n in found["notes"] if "open edge" in n]
    assert len(notes) == len(refused)
    for note, where in zip(notes, refused, strict=True):
        assert where in note
        assert ("rule 9" in note) == (walls == [0, 1, 7])  # case 7: slits; case 8b: keep-out
        assert ("stay 4 m" in note) == (walls != [0, 1, 7])


@pytest.mark.serial
def test_the_open_edges_of_a_map_at_the_caps_take_under_a_few_seconds():
    walls = [((5, 5), (245, 5)), ((245, 5), (245, 245)), ((5, 245), (245, 245))]
    walls += [((7.5, 6 + k * 1.6), (9, 6 + k * 1.6)) for k in range(147)]  # 147 ends near the line
    big = make(size=(250.0, 250.0), walls=walls, a=(30, 30), b=(220, 220), x=(120, 120))
    _open_edges.cache_clear()
    start = time.perf_counter()
    (edge,) = open_edges(big)
    assert time.perf_counter() - start < 4  # about 0.4 s on a laptop (6.3 s on the move graph)
    assert math.isclose(edge.length_m, 239.7, abs_tol=0.1)


def test_two_holes_meeting_at_a_wall_tip_get_two_barriers_and_two_cards():
    walls = [((5, 5), (20, 5)), ((23.5, 5), (45, 5)), ((45, 5), (45, 25)), ((45, 25), (5, 25))]
    walls += [((5, 25), (5, 5)), ((21.5, 6.5), (21.5, 12))]  # its tip splits a 3.5 m gap in two
    layout = make(size=(50.0, 30.0), walls=walls, a=(10, 15), b=(40, 15), x=(30, 20))
    assert len(openings(layout)) == 2
    assert barrier_count(layout) == 2
    gaps = [o for o in cards(layout)["options"] if o["actions"][0]["action"] == "add_fence"]
    assert len(gaps) == 2
