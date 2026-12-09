"""A fix's new wall or cover may touch a cover, not run into it; a wall end inside is trimmed."""

import json
from pathlib import Path

import pytest

from app.fixes.actions import (
    ActionRefused,
    AddWall,
    apply_actions,
    read_actions,
    removed_covers,
    settle_new_walls,
)
from app.fixes.answer import check_answer
from app.fixes.overlap import TOUCH_M, strip, thickness, trim_new_walls
from app.fixes.places import Places
from app.fixes.random_proposer import _settled
from app.fixes.snap import Snapped, snap
from app.fixes.tools import FixTools
from app.fixes.validate import (
    SpotRefused,
    _check_overlaps,
    _cover_shapes,
    check_spots,
    validated,
)
from app.fixes.variants import candidates
from app.layout import Cover, Layout, Wall
from app.rules.base import check

FIXTURES = Path(__file__).parent / "fixtures"


def _layout(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())


# The walkthrough map before its extra round: cover 2 is the user's low cover right of X, cover 4
# the gap filler approved in round 3, wall 12 the long wall below X.
WALK = _layout("walkthrough-round5")
WHITE = _layout("whiteboard-sketch")
PAPER = _layout("paper-sketch")
CORNER = WALK.model_copy(
    update={
        "covers": [
            *WALK.covers,
            Cover(points=[(50, 29), (52, 29), (52, 31), (50, 31)], height="low"),
        ]
    }
)
NO_FILLER = WALK.model_copy(update={"covers": WALK.covers[:4]})
TWO = WALK.model_copy(
    update={
        "covers": [
            *WALK.covers,
            Cover(points=[(45, 25), (48, 25), (48, 26.5), (45, 26.5)], height="low"),
        ]
    }
)
# A U-shaped low cover (arms x 62-63 and 66-67, bar y 4-5), and a low cover beside the wall tests.
U = WALK.model_copy(
    update={
        "covers": [
            *WALK.covers,
            Cover(
                points=[(62, 4), (67, 4), (67, 9), (66, 9), (66, 5), (63, 5), (63, 9), (62, 9)],
                height="low",
            ),
        ]
    }
)
SLANT = WALK.model_copy(
    update={
        "covers": [
            *WALK.covers,
            Cover(
                points=[(62, 4), (67, 4), (67, 9), (66, 9), (66, 5), (63, 5), (63.3, 9), (62, 9)],
                height="low",
            ),
        ]
    }
)
SIDE = WALK.model_copy(
    update={
        "covers": [
            *WALK.covers,
            Cover(points=[(49, 25), (52, 25), (52, 26.5), (49, 26.5)], height="low"),
        ]
    }
)
LAYOUTS = {
    "walk": WALK,
    "white": WHITE,
    "paper": PAPER,
    "corner": CORNER,
    "no_filler": NO_FILLER,
    "two": TWO,
    "u": U,
    "side": SIDE,
    "slant": SLANT,
}
TOP = (46.5, 27.2)  # the agent's wall starts here and runs down into cover 2
EDGE = (46.5, 32.68)  # where its centre line meets cover 2's top edge, to the centimetre


def wall(a, b) -> dict:
    return {"action": "add_wall", "a": list(a), "b": list(b)}


def box(x0, y0, x1, y1, height="low") -> dict:
    return {
        "action": "add_cover",
        "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
        "height": height,
    }


def settled(layout: Layout, raw: list[dict]) -> list:
    return trim_new_walls(layout, settle_new_walls(layout, read_actions(raw)))


def step(layout: Layout, typed: list, round_no: int = 5) -> ActionRefused | None:
    """The overlap step's refusal of a settled proposal, None if it passes."""
    after = apply_actions(layout, round_no, typed)
    try:
        _check_overlaps(layout, after, _cover_shapes(layout, after, removed_covers(typed)))
    except ActionRefused as err:
        return err
    return None


# (id, map, proposal, round, the new walls after the trim or None if unchanged, refusal or None)
ROWS = [
    ("row1", "walk", [wall(TOP, (46.5, 32.676))], 5, None, None),
    ("row2", "walk", [wall(TOP, (46.5, 32.776))], 5, None, None),
    ("row3", "walk", [wall(TOP, (46.5, 33.0))], 5, [(TOP, EDGE)], None),
    ("row4", "walk", [wall(TOP, (46.5, 34.0))], 5, [(TOP, EDGE)], None),
    ("row5", "walk", [wall(TOP, (46.5, 36.0))], 5, [(TOP, EDGE)], None),
    ("row6", "walk", [wall((45.2, 34.0), (47.2, 34.0))], 5, None, "stands inside cover 2"),
    ("row7", "walk", [wall(TOP, (46.5, 32.4))], 5, None, None),
    ("row8", "walk", [wall((47.533, 30.0), (47.533, 36.0))], 5, None, None),
    ("row9", "walk", [wall((47.333, 30.0), (47.333, 36.0))], 5, None, None),
    (
        "row10",
        "walk",
        [wall((47.033, 30.0), (47.033, 36.0))],
        5,
        [((47.033, 30.0), (47.03, 32.7))],
        None,
    ),
    ("row11", "corner", [wall((52, 31), (57, 34))], 4, None, None),
    ("row12", "walk", [box(47.333, 33, 48.333, 34)], 5, None, None),
    ("row13", "walk", [box(47.133, 33, 48.133, 34)], 5, None, None),
    ("row14", "no_filler", [box(45.9, 35.2, 46.4, 37.4)], 3, None, None),
    ("row15", "walk", [box(46.333, 33, 48.333, 34)], 5, None, "overlaps cover 2 by 1 m"),
    (
        "row15-full",
        "walk",
        [box(46.333, 33, 48.333, 34, "full")],
        5,
        None,
        "overlaps cover 2 by 1 m",
    ),
    ("row16", "walk", [box(45.5, 33.5, 46.5, 34.5)], 5, None, "overlaps cover 2 by 1 m"),
    ("row17", "walk", [box(44.5, 32.3, 47.6, 35.8)], 5, None, "overlaps cover 2 by 2.3"),
    ("row18", "walk", [box(40, 36.33, 41, 37.33)], 5, None, None),
    ("row19", "walk", [box(40, 36.8, 41, 37.9)], 5, None, "overlaps wall 12 by 0.4 m"),
    (
        "row20",
        "walk",
        [{"action": "move_cover", "index": 4, "by": [0, -0.5]}],
        5,
        None,
        "changed cover 4 overlaps cover 2 by 0.5 m",
    ),
    ("row21", "paper", [box(60.2, 17.0, 62.3, 17.5)], 3, None, None),
    (
        "row22",
        "white",
        [wall((46.5, 29.5), (46.5, 33.5)), wall((46.5, 33.5), (46.5, 37.5))],
        5,
        [((46.5, 29.5), (46.5, 32.26)), ((46.5, 35.39), (46.5, 37.5))],
        None,
    ),
    ("row23", "walk", [wall((46.5, 24.0), (46.5, 36.0))], 5, [((46.5, 24.0), EDGE)], None),
    ("row24", "two", [wall((46.5, 24.0), (46.5, 36.0))], 5, [((46.5, 26.5), EDGE)], None),
    ("row27", "two", [wall((46.5, 25.0), (46.5, 30.0))], 5, [((46.5, 26.5), (46.5, 30.0))], None),
    ("row28", "two", [wall((46.5, 26.5), (46.5, 22.0))], 5, [((46.5, 25.0), (46.5, 22.0))], None),
    ("row29", "side", [wall((49.0, 25.7), (56.0, 25.7))], 5, [((52.0, 25.7), (56.0, 25.7))], None),
    ("row30", "side", [wall((52.0, 25.7), (45.0, 25.7))], 5, [((49.0, 25.7), (45.0, 25.7))], None),
    ("row31", "u", [wall((62.5, 7.0), (69.0, 7.0))], 5, [((63.0, 7.0), (66.0, 7.0))], None),
    ("row32", "u", [wall((66.5, 7.0), (60.0, 7.0))], 5, [((66.0, 7.0), (63.0, 7.0))], None),
    ("row33", "two", [wall((46.5, 20.0), (46.5, 31.5))], 5, [((46.5, 20.0), (46.5, 25.0))], None),
    ("row34", "slant", [wall((62.5, 6.0), (69.0, 8.3))], 5, [((63.09, 6.21), (66.0, 7.24))], None),
    ("row35", "slant", [wall((66.6, 8.3), (60.0, 6.1))], 5, [((66.0, 8.1), (63.16, 7.15))], None),
    ("row36", "two", [wall((45.0, 25.7), (52.0, 25.7))], 5, [((48.0, 25.7), (52.0, 25.7))], None),
]


# Rows drawn the other way round: the same piece is kept, its ends in the drawn order.
BOTHWAYS = ["row5", "row10", "row23", "row24", *[f"row{n}" for n in range(27, 37)]]


@pytest.mark.parametrize(
    ("layout", "raw", "round_no", "walls", "refusal"),
    [pytest.param(*row[1:], id=row[0]) for row in ROWS],
)
def test_each_case_of_the_rule(layout, raw, round_no, walls, refusal):
    before = LAYOUTS[layout]
    typed = settled(before, raw)
    asked = read_actions(raw)
    if walls is None:
        assert typed == asked
    else:
        assert [(a.a, a.b) for a in typed if isinstance(a, AddWall)] == walls
    err = step(before, typed, round_no)
    if refusal is None:
        assert err is None
    else:
        assert err is not None and err.code == "overlap" and refusal in str(err)


@pytest.mark.parametrize("name", BOTHWAYS)
def test_a_cut_wall_keeps_the_same_piece_whichever_way_it_is_drawn(name):
    _, layout, raw, round_no, walls, _ = next(row for row in ROWS if row[0] == name)
    before = LAYOUTS[layout]
    asked = [wall(raw[0]["b"], raw[0]["a"])]
    typed = settled(before, asked)
    assert [(a.a, a.b) for a in typed] == [(b, a) for a, b in walls]
    assert step(before, typed, round_no) is None


def test_a_wall_from_a_covers_right_edge_is_cut_whichever_way_it_is_drawn():
    """Cut to (45, 25.7)-(43.34, 25.7), then the round refuses it as a lone wall under 2 m."""
    for a, b in [((48.0, 25.7), (40.0, 25.7)), ((40.0, 25.7), (48.0, 25.7))]:
        typed = settled(TWO, [wall(a, b)])
        assert {tuple(sorted((x.a, x.b))) for x in typed} == {((43.34, 25.7), (45.0, 25.7))}
    with pytest.raises(ActionRefused) as err:
        validated(TWO, 5, settled(TWO, [wall((48.0, 25.7), (40.0, 25.7))]))
    assert err.value.code == "short_wall"


def test_a_wall_across_a_u_shaped_cover_is_cut_whichever_arm_it_starts_in():
    """The end trim moves the end to the arm's edge, and the cut then runs on what is left."""
    for a, b in [((62.5, 7.0), (69.0, 7.0)), ((66.5, 7.0), (60.0, 7.0))]:
        typed = settled(U, [wall(a, b)])
        assert sorted((x.a, x.b) for x in typed)[0] in (
            ((63.0, 7.0), (66.0, 7.0)),
            ((66.0, 7.0), (63.0, 7.0)),
        )
        assert step(U, typed) is None


def test_a_wall_with_both_ends_in_a_u_shaped_cover_is_still_refused():
    typed = settled(U, [wall((62.5, 7.0), (66.5, 7.0))])
    assert typed == read_actions([wall((62.5, 7.0), (66.5, 7.0))])
    err = step(U, typed)
    assert err is not None and err.code == "overlap"


def test_two_equal_pieces_keep_the_one_at_the_lower_end_point_whichever_way_it_is_drawn():
    for a, b in [((46.5, 20.0), (46.5, 31.5)), ((46.5, 31.5), (46.5, 20.0))]:
        typed = settled(TWO, [wall(a, b)])
        assert {tuple(sorted((x.a, x.b))) for x in typed} == {((46.5, 20.0), (46.5, 25.0))}


def test_the_measure_near_the_touch():
    cover_2 = WALK.covers[2].points
    filler = WALK.covers[4].points
    assert thickness(strip(TOP, (46.5, 33.0)), cover_2) == pytest.approx(0.32, abs=0.01)
    assert thickness(filler, cover_2) == pytest.approx(0.25, abs=0.01)
    assert thickness(filler, strip(WALK.walls[12].a, WALK.walls[12].b)) < TOUCH_M
    # The agent's full cover in the walkthrough's extra round: just past the touch.
    agent = [(46.5, 27.2), (47.5, 27.2), (47.5, 33.0), (46.5, 33.0)]
    assert thickness(agent, cover_2) == pytest.approx(0.31, abs=0.01)
    assert step(WALK, settled(WALK, [box(46.5, 27.2, 47.5, 33.0, "full")])) is not None


def test_the_approved_walkthrough_wall_is_trimmed_and_still_passes_rule_8():
    """The card the user approved (row 4) and the agent's own wall (row 3) are one wall now."""
    rules = check(WALK)
    r8 = next(r for r in rules if r.id == 8)
    assert not r8.passed and r8.value == pytest.approx(47.6, abs=0.05)
    after, rules = validated(WALK, 5, settled(WALK, [wall(TOP, (46.5, 34.0))]), rules)
    r8 = next(r for r in rules if r.id == 8)
    assert r8.passed and r8.value == pytest.approx(39.6, abs=0.05)
    assert after.walls[-1] == after.walls[-1].model_copy(update={"a": TOP, "b": EDGE})


def test_the_agents_answer_is_trimmed_and_its_longer_version_is_the_same_wall():
    data = {
        "diagnosis": "Long sight lines past X.",
        "proposals": [
            {
                "reason": "A wall cuts the long line (rule 8).",
                "rule_ids": [8],
                "actions": [
                    {"action": "add_wall", "a": {"x": 46.5, "y": 27.2}, "b": {"x": 46.5, "y": 33.0}}
                ],
            }
        ],
    }
    got = check_answer(5, WALK, data).proposals[0].actions
    assert got == [AddWall(action="add_wall", a=TOP, b=EDGE)]
    # End b 1 m further is trimmed back to the same wall, so variants play it once.
    assert candidates(got, WALK)[0] == got


def test_a_wall_through_a_cover_is_cut_and_the_longer_piece_passes_validation():
    """The live run's 12 m wall, 5 m from X, through the low cover right of X (row 23)."""
    typed = settled(WALK, [wall((46.5, 24.0), (46.5, 36.0))])
    rules = check(WALK)
    after, rules = validated(WALK, 5, typed, rules)
    r8 = next(r for r in rules if r.id == 8)
    assert r8.passed and r8.value == pytest.approx(39.6, abs=0.05)
    assert (after.walls[-1].a, after.walls[-1].b) == ((46.5, 24.0), EDGE)


def test_the_answer_variants_and_random_proposer_cut_a_wall_through_a_cover():
    cut = [AddWall(action="add_wall", a=(46.5, 24.0), b=EDGE)]
    asked = [wall((46.5, 24.0), (46.5, 36.0))]
    data = {"diagnosis": "", "proposals": [_proposal(asked)]}
    assert check_answer(5, WALK, data).proposals[0].actions == cut
    assert _settled(WALK, 5, asked) == cut
    # Variants of the uncut wall that still run through the cover are the same cut wall.
    versions = candidates(read_actions(asked), WALK)
    assert cut in versions
    assert all(step(WALK, v) is None for v in versions)


def test_an_uncut_wall_through_a_cover_is_still_refused_in_plain_words():
    """The overlap step still refuses a through wall that reaches it untrimmed."""
    with pytest.raises(ActionRefused) as err:
        validated(WALK, 5, read_actions([wall(TOP, (46.5, 36.0))]))
    assert err.value.code == "overlap"
    shown = Places(WALK).text(err.value.plain)
    assert shown == "the new wall would run through the low cover right of X"


def test_a_wall_across_two_covers_keeps_the_longest_piece_of_the_three():
    typed = settled(TWO, [wall((46.5, 24.0), (46.5, 36.0))])
    assert [(a.a, a.b) for a in typed] == [((46.5, 26.5), EDGE)]
    assert step(TWO, typed) is None


def test_a_wall_lying_across_a_cover_with_both_ends_inside_is_still_refused():
    """No piece of it reaches outside, so nothing is kept (row 6)."""
    typed = settled(WALK, [wall((45.2, 34.0), (47.2, 34.0))])
    assert typed == read_actions([wall((45.2, 34.0), (47.2, 34.0))])
    err = step(WALK, typed)
    assert err is not None and "stands inside cover 2" in str(err)


def test_a_wall_too_short_once_trimmed_is_refused():
    with pytest.raises(ActionRefused) as err:
        settled(WALK, [wall((46.5, 32.0), (46.5, 34.0))])  # 0.68 m once trimmed
    assert err.value.code == "short_wall"
    # Through the cover, both pieces under 1 m (0.68 and 0.54): refused as short
    with pytest.raises(ActionRefused) as err:
        settled(WALK, [wall((46.5, 32.0), (46.5, 36.0))])
    assert err.value.code == "short_wall"
    # 1.48 m once cut and touching no wall: the 2 m minimum for a lone wall refuses it
    for lone in ([wall((46.5, 31.2), (46.5, 34.2))], [wall((46.5, 31.2), (46.5, 36.6))]):
        checked = check_answer(5, WALK, {"diagnosis": "", "proposals": [_proposal(lone)]})
        assert checked.proposals == [] and checked.dropped[0].code == "short_wall"


def _proposal(actions: list[dict]) -> dict:
    return {"reason": "A wall by X (rule 8).", "rule_ids": [8], "actions": actions}


def test_the_random_proposer_trims_like_the_agent():
    assert _settled(WALK, 5, [wall(TOP, (46.5, 34.0))]) == [
        AddWall(action="add_wall", a=TOP, b=EDGE)
    ]


def test_code_fillers_and_fences_are_exempt_and_rule_check_unchanged():
    deep = box(46.333, 33, 48.333, 34)
    after = apply_actions(WALK, 5, read_actions([deep]))
    with pytest.raises(ActionRefused):
        check_spots(WALK, after)
    check_spots(WALK, after, overlaps=False)  # code's gap fillers
    fence = Cover(points=after.covers[-1].points, height="low", fence=True)
    check_spots(WALK, WALK.model_copy(update={"covers": [*WALK.covers, fence]}))
    out = json.loads(FixTools(WALK, 5, max_calls=10).rule_check(json.dumps([deep])))
    assert "breaks" not in out


def test_a_moved_cover_may_keep_an_overlap_the_user_drew():
    """A user's cover 0.35 m into wall 12: moved along it, fine; moved deeper, refused."""
    drawn_in = Cover(points=[(38, 36.8), (40, 36.8), (40, 37.488), (38, 37.488)], height="low")
    drawn = WALK.model_copy(update={"covers": [*WALK.covers, drawn_in]})
    assert thickness(drawn_in.points, strip(WALK.walls[12].a, WALK.walls[12].b)) > TOUCH_M
    along = settled(drawn, [{"action": "move_cover", "index": 5, "by": [-1.0, 0]}])
    assert step(drawn, along) is None
    deeper = settled(drawn, [{"action": "move_cover", "index": 5, "by": [0, 0.05]}])
    assert "changed cover 5 overlaps wall 12 by 0.4 m" in str(step(drawn, deeper))


def test_a_snapped_wall_is_trimmed_at_the_spot_it_lands():
    """Refused for keep-out, the wall moves 1.1 m off X, across cover 2, and is cut at its edge."""
    asked = read_actions([wall((50.0, 34.0), (44.0, 34.0))])
    rules = check(WALK)
    with pytest.raises(SpotRefused) as err:
        validated(WALK, 5, asked, rules)
    got = snap(WALK, 5, asked, err.value, rules)
    assert isinstance(got, Snapped)
    assert got.actions == [AddWall(action="add_wall", a=(50.8, 34.8), b=(47.33, 34.8))]
    assert got.note == "1.1 m away from X, to keep 4 m clear"


def _beside_cover_2(fence: bool, x: float = 48.5) -> Layout:
    post = Cover(
        points=[(x, 33.0), (x + 0.4, 33.0), (x + 0.4, 35.0), (x, 35.0)], height="low", fence=fence
    )
    return WALK.model_copy(update={"covers": [*WALK.covers, post]})


@pytest.mark.parametrize("fence", [False, True])
def test_a_moved_cover_is_judged_whether_or_not_it_is_a_fence(fence):
    """0.4 x 2 m cover 5 moved 1.5 m left lands 0.3+ m in cover 2."""
    layout = _beside_cover_2(fence)
    moved = settled(layout, [{"action": "move_cover", "index": 5, "by": [-1.5, 0]}])
    assert "changed cover 5 overlaps cover 2 by 0.3" in str(step(layout, moved))


def test_a_resized_fence_is_judged_but_a_new_fence_is_not():
    layout = _beside_cover_2(True, x=47.1)  # 0.23 m into cover 2, as drawn
    grown = settled(layout, [{"action": "resize_cover", "index": 5, "factor": 1.5}])
    assert "changed cover 5 overlaps" in str(step(layout, grown))
    new = Cover(points=WALK.covers[2].points, height="low", fence=True)
    after = WALK.model_copy(update={"covers": [*WALK.covers, new]})
    _check_overlaps(WALK, after, _cover_shapes(WALK, after))


def test_a_zero_length_wall_has_no_body_to_overlap():
    point = Wall(a=(30.0, 30.0), b=(30.0, 30.0))
    layout = WALK.model_copy(update={"walls": [*WALK.walls, point]})
    for raw in (
        box(30.2, 30.2, 31.2, 31.2),
        {"action": "move_cover", "index": 3, "by": [0.5, 0]},
        {"action": "resize_cover", "index": 3, "factor": 1.2},
    ):
        assert step(layout, settled(layout, [raw])) is None
