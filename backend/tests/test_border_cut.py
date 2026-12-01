"""A border fence cut at the keep-out: the parts of an open edge that fit get one card."""

import json
import math

import pytest

from app.fixes.fences import (
    HALF_THICKNESS_M,
    AddBorder,
    _in_keep_out,
    add_border,
    applied,
    border_pieces,
    borders,
    cut_label,
    fence_points,
    keep_out_holes,
    kept_runs,
)
from app.fixes.validate import _cover_gap
from app.layout import Cover, Layout
from app.rules.base import run_rule
from app.rules.border import Edge
from app.rules.grid import Grid
from app.rules.map_area import _reached, map_area
from tests.test_border import borders_of, cards, without
from tests.test_map_area import sample
from tests.test_rules_geometry import make

pytestmark = pytest.mark.real_stages

U_TOP = [((5, 5), (5, 25)), ((5, 25), (45, 25)), ((45, 25), (45, 5))]  # open along y = 5
CASE_8B = list(range(8))  # paper without walls 0-7: no outline


def new_covers(before: Layout, after: Layout):
    return after.covers[len(before.covers) :]


def nearest(layout: Layout, covers) -> float:
    m = layout.markers
    return min(_cover_gap(p, c) for p in (m.spawn_a, m.spawn_b, m.objective) for c in covers)


def walk_m2(layout: Layout) -> float:
    grid = Grid.from_layout(layout)
    return float(_reached(layout, grid.with_blocked(~map_area(layout, grid))).sum()) * 0.25


def test_case_8b_top_left_edge_is_fenced_outside_the_keep_out():
    layout = without(sample("paper"), CASE_8B)
    found = cards(layout)
    assert found["notes"] == []
    (_, cut) = borders_of(found)
    assert cut["label"] == (
        "Add 34.5 m of low fence along the 48.1 m open edge at (25.9, 17.2), "
        "11.7 m from spawn A; open within 4 m of spawn A and B"
    )
    (action,) = cut["actions"]
    after = Layout.model_validate(cut["after"])
    assert action["holes"] and 4.0 <= nearest(layout, new_covers(layout, after)) < 4.2
    # the 1.6 m run closing wall 17's end at (15.8, 30.4) stays: the ground behind goes off
    assert any(math.dist(a, (15.8, 30.4)) < 0.01 for a, _ in border_pieces(AddBorder(**action)))
    assert round(walk_m2(layout)) == 931 and round(walk_m2(after)) == 838
    assert run_rule(9, after).value == run_rule(9, layout).value == 1  # the slit counts either way
    # the card's JSON replays to its own after (`applied` alone falls back to `after`)
    replayed = add_border(layout, AddBorder.model_validate(json.loads(json.dumps(action))))
    assert replayed.model_dump(mode="json") == cut["after"]
    assert applied(layout.model_dump(mode="json"), cut) == cut["after"]


def test_an_approved_cut_fence_gets_no_card_again():
    layout = without(sample("paper"), CASE_8B)
    (_, cut) = borders_of(cards(layout))
    fenced = Layout.model_validate(cut["after"])
    assert len(borders(fenced)) == 2  # the holes still let the markers out
    labels = [o["label"] for o in borders_of(cards(fenced))]
    assert not any("open within" in text for text in labels)


def u_top(a, b, x=(25.0, 20.0)) -> Layout:
    return make(size=(50.0, 30.0), walls=U_TOP, a=a, b=b, x=x)


def test_a_short_leftover_goes_unless_it_closes_a_wall_end():
    # A's hole leaves 0.5 m at the left wall's end; 0.62 m is left between A's and B's holes
    layout = u_top(a=(8.0, 8.5), b=(13.3, 8.5))
    (edge,) = borders(layout)
    holes, names = keep_out_holes(layout, edge)
    assert names == ["spawn A", "spawn B"]
    runs = kept_runs(edge.length_m, edge.ring, holes)
    assert [round(b - a, 2) for a, b in runs] == [0.51, 29.21]  # the edge starts at the wall
    after = add_border(layout, AddBorder(points=list(edge.points), holes=holes))
    assert 4.0 <= nearest(layout, new_covers(layout, after)) < 4.2


def test_no_card_with_less_than_4_m_left():
    walls = [((2, 2), (2, 10)), ((2, 10), (12, 10))]  # open at the top and on the right
    layout = make(size=(14.0, 12.0), walls=walls, a=(5, 5), b=(9, 6), x=(7, 8))
    found = cards(layout)
    assert borders_of(found) == []
    assert any("less than 4 m of it stays 4 m from each spawn and X" in n for n in found["notes"])


def test_a_ring_cut_at_its_first_corner_wraps_round():
    layout = make(size=(30.0, 20.0), a=(2.5, 2.5), b=(27.0, 17.0), x=(15.0, 10.0))
    (edge,) = borders(layout)
    assert edge.ring
    holes, names = keep_out_holes(layout, edge)
    assert names == ["spawn A", "spawn B"]
    assert holes[0][0] == 0.0 and holes[-1][1] == round(edge.length_m, 3)  # across the start
    after = add_border(layout, AddBorder(points=list(edge.points), ring=True, holes=holes))
    assert 4.0 <= nearest(layout, new_covers(layout, after)) < 4.2
    runs = kept_runs(edge.length_m, True, holes)
    assert len(runs) == 2  # between A's corner and B's, both ways round
    (card,) = borders_of(cards(layout))
    assert card["label"].startswith("Add ") and "round the whole map" in card["label"]
    assert card["label"].endswith("; open within 4 m of spawn A and B")


def test_a_whole_fence_just_clear_of_the_keep_out_is_not_cut():
    layout = u_top(a=(25.0, 5.0 + 4.205), b=(40.0, 15.0))  # the fence's face 4.006 m from A
    (card,) = borders_of(cards(layout))
    assert card["label"].startswith("Add a 39.") and "holes" not in card["actions"][0]


def pieces_gap(layout: Layout, border: AddBorder) -> float:
    covers = [Cover(points=fence_points(a, b), height="low") for a, b in border_pieces(border)]
    return nearest(layout, covers)


def test_a_marker_beside_a_corner_the_fence_turns_at_opens_the_corner():
    # A is 4.24 m from the corner (20, 10) but nearer the half fence each piece runs on past it
    layout = make(size=(40.0, 30.0), a=(23.0, 13.0), b=(5.0, 12.0), x=(30.0, 25.0))
    edge = Edge(points=((0.0, 10.0), (20.0, 10.0), (20.0, 0.0)), ring=False)
    assert _in_keep_out(layout, AddBorder(points=list(edge.points)))
    holes, names = keep_out_holes(layout, edge)
    assert names == ["spawn A", "spawn B"] and any(a < 20.0 < b for a, b in holes)
    assert 4.0 <= pieces_gap(layout, AddBorder(points=list(edge.points), holes=holes)) < 4.2


def test_a_slanted_edge_gets_a_hole_as_long_as_the_keep_out_needs():
    layout = make(size=(40.0, 30.0), a=(12.8, 7.6), b=(35.0, 25.0), x=(30.0, 5.0))
    edge = Edge(points=((2.0, 2.0), (22.0, 17.0)), ring=False)  # A is 2 m off the line
    holes, names = keep_out_holes(layout, edge)
    reach = 4.0 + HALF_THICKNESS_M + 0.01
    ((a, b),) = holes
    assert names == ["spawn A"]
    assert math.isclose(b - a, 2 * math.sqrt(reach**2 - 2.0**2), abs_tol=0.002)
    assert 4.0 <= pieces_gap(layout, AddBorder(points=list(edge.points), holes=holes)) < 4.2


def test_x_and_both_spawns_named_when_all_three_cut_the_fence():
    layout = u_top(a=(10.0, 8.0), b=(25.0, 8.0), x=(40.0, 8.0))
    (edge,) = borders(layout)
    holes, names = keep_out_holes(layout, edge)
    assert names == ["spawn A", "spawn B", "X"] and len(holes) == 3
    assert cut_label(layout, edge, holes, names).endswith("; open within 4 m of spawn A, B and X")
    assert 4.0 <= pieces_gap(layout, AddBorder(points=list(edge.points), holes=holes)) < 4.2
