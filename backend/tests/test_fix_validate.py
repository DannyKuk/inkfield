import json
from pathlib import Path

import pytest

import app.fixes.validate as validate_module
from app.fixes.actions import ActionRefused, apply_actions, parse_actions, removed_covers
from app.fixes.validate import validate
from app.layout import Layout
from app.reader.outside import apply_outside_answers, find_outside_questions
from app.rules.base import RuleResult, check
from tests.test_map_area import SLANTED
from tests.test_rules_geometry import make

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
# 60 x 40 m, so a move is capped at 12 m; one wall along y = 30 from x = 20 to 40.
OPEN = Layout.model_validate(
    {
        "version": 1,
        "size_m": [60.0, 40.0],
        "walls": [{"a": [20.0, 30.0], "b": [40.0, 30.0]}],
        "covers": [{"points": [[27, 17], [33, 17], [33, 23], [27, 23]], "height": "low"}],
        "markers": {"spawn_a": [5.0, 20.0], "spawn_b": [55.0, 20.0], "objective": [30.0, 10.0]},
    }
)


def run(layout: Layout, round_no: int, *raw: dict) -> Layout:
    return validate(layout, round_no, parse_actions(round_no, list(raw)))


def refusal(layout: Layout, round_no: int, *raw: dict) -> str:
    with pytest.raises(ActionRefused) as err:
        run(layout, round_no, *raw)
    reason = str(err.value)
    assert "\n" not in reason
    return reason


def with_markers(layout: Layout, **markers) -> Layout:
    return layout.model_copy(update={"markers": layout.markers.model_copy(update=markers)})


def move_b(to):
    return {"action": "move_spawn", "spawn": "b", "to": to}


def move_x(to):
    return {"action": "move_objective", "to": to}


# The decision's example cases on the paper sample (80 x 60 m, so the move cap is 16 m).
# | # | Fix | Expected |
# | 1 | B to (52.7, 18.7), 6 m | valid (2.55 m from wall 9) |
# | 2 | B to (64.7, 18.7), 18 m | move cap; the point is not called outside |
# | 3 | B to (54.7, 18.7) | 0.95 m from cover 1, the nearest shape |
# | 4 | B to (46.7, 14.7) | 1.9 m from wall 0's face |
# | 5 | round 1 moves X | round |
# | 6 | B to (81, 18.7) | outside size_m |
# | 7 | X to (47.3, 29.6) | valid |
# | 8 | X to (39.0, 26.1) | stands on wall 11 |
# | 9 | cover 1 by (-0.6, 0) | valid |
# | 10 | cover 1 resized 0.8 | valid |
# | 11 | full cover 1 x 3 m at (32, 22) | valid |
# | 12 | low cover 2 x 2 m 3 m below X | keep-out: 2 m from X |
# | 13 | after 9, wall (50.1, 12.8)-(50.1, 15.5) | 4.47 m from B passes keep-out; rule 9 breaks |
# | 14 | round 3 removes wall 9 | round |
VALID_CASES = [
    (1, 1, move_b([52.7, 18.7])),
    (7, 2, move_x([47.3, 29.6])),
    (9, 3, {"action": "move_cover", "index": 1, "by": [-0.6, 0]}),
    (10, 3, {"action": "resize_cover", "index": 1, "factor": 0.8}),
    (11, 3, {"action": "add_cover", "centre": [32, 22], "size": [1, 3], "height": "full"}),
]
REFUSED_CASES = [
    (2, 1, move_b([64.7, 18.7]), "spawn B moves 18 m; a move is at most 16 m"),
    (3, 1, move_b([54.7, 18.7]), "spawn B is 0.95 m from cover 1; a moved spawn or X needs 2 m"),
    (4, 1, move_b([46.7, 14.7]), "spawn B is 1.9 m from wall 0; a moved spawn or X needs 2 m"),
    (5, 1, move_x([47.3, 29.6]), "move_objective is for round 2"),
    (6, 1, move_b([81, 18.7]), "markers.spawn_b (81.0, 18.7) is outside the map"),
    (8, 2, move_x([39.0, 26.1]), "X stands on wall 11"),
    (
        12,
        3,
        {"action": "add_cover", "centre": [44.3, 32.6], "size": [2, 2], "height": "low"},
        "the new cover at (44.3, 32.6) is 2 m from X; changed cover and walls stay 4 m",
    ),
    (14, 3, {"action": "remove_wall", "index": 9}, "remove_wall is for round 4"),
]


@pytest.mark.parametrize(("case", "round_no", "raw"), VALID_CASES)
def test_decision_valid_cases(case, round_no, raw):
    after = run(PAPER, round_no, raw)
    assert after == apply_actions(PAPER, round_no, parse_actions(round_no, [raw]))


@pytest.mark.parametrize(("case", "round_no", "raw", "reason"), REFUSED_CASES)
def test_decision_refused_cases(case, round_no, raw, reason):
    assert reason in refusal(PAPER, round_no, raw)


def test_case_13_a_wall_that_closes_a_passage_to_1_3_m_breaks_rule_9():
    case_9 = run(PAPER, 3, {"action": "move_cover", "index": 1, "by": [-0.6, 0]})
    assert {r.id: r for r in check(case_9)}[9].passed
    reason = refusal(case_9, 4, {"action": "add_wall", "a": [50.1, 12.8], "b": [50.1, 15.5]})
    assert reason.startswith("rule 9 (Passages wide enough) passed before and fails after: ")


def test_w1_paper_round_3_cover_that_adds_a_narrow_passage_is_refused():
    after_round_2 = with_markers(PAPER, spawn_b=(60.0, 23.0), objective=(45.1, 29.5))
    cover = {"action": "add_cover", "centre": [22.5, 25.9], "size": [0.5, 5.8], "height": "full"}
    reason = refusal(after_round_2, 3, cover)
    assert reason.startswith(
        "rule 9 (Passages wide enough) fails before and gets worse after: 1 → 2 narrow gaps. "
        "2 passages are narrower than 2.0 m"
    )


def result(rule_id: int, passed: bool, value, threshold=None, unit="", kind="must") -> RuleResult:
    return RuleResult(rule_id, f"rule {rule_id} name", kind, passed, value, threshold, unit, "Why.")


# A failing must rule that gets worse; W1 above, rule 1 (W6, W7) below, the rest with the
# rules' results given.
WORSE_CASES = [
    ("W2", result(9, False, 1.0), result(9, False, 1.0), None),
    ("W3", result(3, False, 1.9, 5.0, "s"), result(3, False, 3.0, 5.0, "s"), None),
    ("W4", result(3, False, 1.9, 5.0, "s"), result(3, False, 1.7, 5.0, "s"), None),
    ("W5", result(3, False, 1.9, 5.0, "s"), result(3, False, 1.5, 5.0, "s"), "1.9 → 1.5 s. Why."),
    ("W8", result(10, False, 60.0, 50.0, "m²"), result(10, False, 60.5, 50.0, "m²"), None),
    ("W9", result(10, False, 60.0, 50.0, "m²"), result(10, False, 75.0, 50.0, "m²"), "60 → 75 m²"),
    ("W10-W11", result(9, False, 1.0, 0.0, "gaps"), result(9, False, 1.0, 0.0, "gaps"), None),
    ("W12", result(10, False, 60.0, 50.0, "m²"), result(10, False, 60.0, 50.0, "m²"), None),
    ("W13", result(3, False, None, 5.0, "s"), result(3, False, 1.0, 5.0, "s"), None),
    (
        "W14",
        result(3, False, 1.9, 5.0, "s"),
        result(3, False, None, 5.0, "s"),
        "1.9 s → not measured",
    ),
    ("W15", result(3, False, 1.9, 5.0, "s"), result(3, True, None, 5.0, "s"), None),
    ("W16", result(2, False, 1.0, 0.0), result(2, False, 1.0, 0.0), None),
    (
        "W17",
        result(5, False, 1.0, 0.0, "see X"),
        result(5, False, 2.0, 0.0, "see X"),
        "1 → 2 see X",
    ),
    ("W18", result(9, True, 0.0, 0.0), result(9, False, 1.0, 0.0), "passed before and fails after"),
    ("W19", result(3, False, 1.9, 5.0, "s"), result(3, True, 5.6, 5.0, "s"), None),
    (
        "W20",
        result(7, False, 16.0, 15.0, kind="suggest"),
        result(7, False, 20.0, kind="suggest"),
        None,
    ),
]


@pytest.mark.parametrize(("case", "before", "after", "reason"), WORSE_CASES)
def test_a_failing_must_rule_that_gets_worse_is_refused(monkeypatch, case, before, after, reason):
    monkeypatch.setattr(validate_module, "load_rules", lambda: {after.id: lambda _: after})
    if reason is None:
        validate_module.check_change(PAPER, PAPER, [before])
        return
    with pytest.raises(ActionRefused) as err:
        validate_module.check_change(PAPER, PAPER, [before])
    assert reason in str(err.value)
    if "passed before" not in reason:
        assert str(err.value).startswith(
            f"rule {after.id} (rule {after.id} name) fails before and gets worse after: "
        )


# Rule 1 compares the walk's exact share of the longest walk, not its rounded numbers:
# (walk, longest walk) before and after.
@pytest.mark.parametrize(
    ("case", "before", "after", "reason"),
    [
        ("W6", (33.9, 69.0), (33.5, 69.0), None),
        ("W7", (33.9, 69.0), (33.9, 75.0), "49.1% → 45.2% of the longest walk"),
        # The rounded thresholds (41.4 → 42.3) would read 1.1 points; the real drop is 0.95.
        ("longest walk 69.08 → 70.42 m", (34.5, 69.08), (34.5, 70.42), None),
        ("longest walk 69.08 → 70.6 m", (34.5, 69.08), (34.5, 70.6), "49.9% → 48.9% of the"),
    ],
)
def test_rule_1_compares_the_exact_share_of_the_longest_walk(case, before, after, reason):
    shares = (before[0] / before[1], after[0] / after[1])
    change = validate_module._worse(1, "m", *shares)
    assert change is None if reason is None else change.startswith(reason)


def test_rule_1_on_the_paper_sample_b_moved_towards_a_is_refused():
    reason = refusal(PAPER, 1, move_b([44.7, 20.7]))
    assert reason.startswith(
        "rule 1 (Spawns far apart) fails before and gets worse after: 45.5% → 41."
    )
    assert reason.endswith("of the longest walk, 69.0 m).")


# Edge cases.
# | Case | Expected |
# | spawn A on the answered outside point, 22 m away | refused before the move cap |
# | spawn A 13 m to (5.5, 30), left of the outer wall | refused: the same ground |
# | X 25 m to (30, 50), below the bottom wall | refused: the same ground |
# | B 18 m beyond the right wall (case 2) / 30 m to (25, 40) | not called outside: move cap |
# | B 39 m to (70, 50): the box lets it walk to that ground | refused: called outside |
# | X moved into the middle of a 6 x 6 m cover | stands on cover 0 |
# | moved X exactly 2 m from a wall face / 1.99 m | valid / refused |
# | an unmoved spawn 1 m from a wall | not checked |
# | a move of exactly the cap / 0.01 m more | valid / refused |
# | two moves of one marker: net 0 / net past the cap | valid / refused |
# | a cover moved past the cap, also with a resize | refused, its box centre's shift |
# | a cover shrunk 4 m from X / height changed near X | refused / not checked |
# | a new cover near a spawn | keep-out names the spawn |
# | a wall shortened far from every marker | valid |
# | pieces of a shortened or gapped wall near X or a moved spawn | refused, old wall's index |
# | a gap in wall 0 and a new wall near X | the new wall named by its ends, not index 24 |
# | a change that leaves a spawn unable to walk to X | refused |
@pytest.mark.parametrize(
    ("round_no", "raw", "reason"),
    [
        (
            1,
            {"action": "move_spawn", "spawn": "a", "to": [9.75, 46.75]},
            "spawn A at (9.75, 46.75) stands on ground called outside the map",
        ),
        (
            1,
            {"action": "move_spawn", "spawn": "a", "to": [5.5, 30.0]},
            "spawn A at (5.5, 30.0) stands on ground called outside the map",
        ),
        (2, move_x([30.0, 50.0]), "X at (30.0, 50.0) stands on ground called outside the map"),
        (
            1,
            move_b([70.0, 50.0]),
            "spawn B at (70.0, 50.0) stands on ground called outside the map",
        ),
        (1, move_b([25.0, 40.0]), "spawn B moves 30.41 m; a move is at most 16 m"),
    ],
)
def test_ground_called_outside_is_refused_before_the_move_cap(round_no, raw, reason):
    assert refusal(PAPER, round_no, raw).startswith(reason)


# A moved spawn or X stands on the drawn map: the map area of the layout before the move, so
# inside the drawn outline and not on ground called outside. Checked after the move cap.
# | Case | Expected |
# | paper: B 10.7 m up to (46.7, 8.0), beyond the top wall | refused: outside the drawn map |
# | paper: B 6 m right / X 3 m right (cases 1, 7) | valid |
# | paper: spawn A onto the ground called outside | refused: called outside (above) |
# | paper: B 18 m beyond the right wall (case 2) | move cap, which comes first |
# | slanted outline, gap closed: A to (5.5, 34), past the closing | refused if called outside; |
# |   line, on ground a marker walks to through the gap          | valid if "map" or no answer |
# | the same with a 5 m gap, not closed: A under the slant / past the box | valid / refused |
# | one wall, no closed outline: past the box of walls and markers | refused |
# | no walls | the whole sheet is the map: valid |
# | B on wall 0's centre line | on the map; clearance: stands on wall 0 |
def test_a_marker_moved_beyond_the_top_wall_is_outside_the_drawn_map():
    assert refusal(PAPER, 1, move_b([46.7, 8.0])) == (
        "spawn B at (46.7, 8.0) is outside the drawn map"
    )


def test_the_move_cap_comes_before_the_drawn_map():
    assert refusal(PAPER, 1, move_b([64.7, 18.7])).startswith("spawn B moves 18 m")


def test_a_marker_on_the_outline_line_stands_on_that_wall():
    assert refusal(PAPER, 1, move_b([46.7, 12.594])) == "spawn B stands on wall 0"


def slant_answered(answer: str | None) -> Layout:
    layout = make(**dict(SLANTED, a=(10.0, 28.0)))
    questions = find_outside_questions(layout)
    return apply_outside_answers(layout, questions, [answer] * len(questions))


@pytest.mark.parametrize(("answer", "valid"), [("outside", False), ("map", True), (None, True)])
def test_ground_past_a_closed_gap_is_the_map_unless_called_outside(answer, valid):
    layout, past_the_gap = (
        slant_answered(answer),
        {"action": "move_spawn", "spawn": "a", "to": [5.5, 34.0]},
    )
    if valid:
        run(layout, 1, past_the_gap)
    else:
        assert "stands on ground called outside the map" in refusal(layout, 1, past_the_gap)


def test_a_gap_too_wide_to_close_leaves_the_ground_behind_it_on_the_map():
    walls = SLANTED["walls"][:3] + [((5.5, 28.5), (5.0, 5.0))]  # a 5 m gap
    wide = make(**dict(SLANTED, a=(10.0, 28.0), walls=walls))
    run(wide, 1, {"action": "move_spawn", "spawn": "a", "to": [5.5, 34.0]})
    reason = refusal(wide, 1, {"action": "move_spawn", "spawn": "a", "to": [4.0, 32.0]})
    assert reason == "spawn A at (4.0, 32.0) is outside the drawn map"


@pytest.mark.parametrize(
    ("round_no", "raw", "reason"),
    [
        (2, move_x([30.0, 5.0]), "X at (30.0, 5.0) is outside the drawn map"),
        (1, move_b([59.5, 20.0]), "spawn B at (59.5, 20.0) is outside the drawn map"),
    ],
)
def test_without_a_closed_outline_the_map_ends_4_m_past_the_markers(round_no, raw, reason):
    # the wall is far from the left, top and right, so the map reaches 4.2 m past X (30, 10) and
    # B (55, 20): top 5.8, right 59.2, plus the box's 0.2 m margin
    run(OPEN, 2, move_x([30.0, 5.5]))
    run(OPEN, 1, move_b([59.0, 20.0]))
    assert refusal(OPEN, round_no, raw) == reason


def test_without_walls_the_whole_sheet_is_the_map():
    no_walls = OPEN.model_copy(update={"walls": []})
    run(no_walls, 2, move_x([30.0, 2.0]))
    run(no_walls, 1, move_b([60.0, 20.0]))


def test_a_marker_inside_a_cover_is_on_it():
    assert refusal(OPEN, 2, move_x([30.0, 20.0])) == "X stands on cover 0"


def test_clearance_is_measured_to_the_wall_face_and_two_metres_is_enough():
    before = with_markers(OPEN, objective=(30.0, 26.0))
    run(before, 2, move_x([30.0, 27.8]))  # 2.2 m from the wall's centre line
    reason = refusal(before, 2, move_x([30.0, 27.81]))
    assert reason == "X is 1.99 m from wall 0; a moved spawn or X needs 2 m"


def test_an_unmoved_marker_keeps_its_drawn_place():
    near_wall = with_markers(OPEN, spawn_a=(30.0, 28.8))  # 1 m from the wall's face
    run(
        near_wall, 1, move_b([55.0, 16.0])
    )  # sideways: 5 m towards A worsens rule 1 on the grown map


def test_move_cap_is_a_share_of_the_longest_side():
    run(OPEN, 1, move_b([43.0, 20.0]))  # 12 m on a 60 m map
    assert "spawn B moves 12.01 m; a move is at most 12 m (20% of the longest side)" == refusal(
        OPEN, 1, move_b([42.99, 20.0])
    )


def test_the_move_cap_is_on_the_net_move():
    run(OPEN, 1, move_b([45.0, 20.0]), move_b([55.0, 20.0]))
    assert "moves 16 m" in refusal(OPEN, 1, move_b([47.0, 20.0]), move_b([39.0, 20.0]))


def test_a_cover_move_is_capped_also_with_a_resize():
    reason = refusal(PAPER, 3, {"action": "move_cover", "index": 0, "by": [0, 17]})
    assert reason.startswith("cover 0 moves 17 m")
    reason = refusal(
        PAPER,
        3,
        {"action": "move_cover", "index": 0, "by": [0, 16.5]},
        {"action": "resize_cover", "index": 0, "factor": 0.8},
    )
    assert reason.startswith("cover 0 moves 16.5 m")


def remove_cover(index):
    return {"action": "remove_cover", "index": index}


def move_cover(index, by):
    return {"action": "move_cover", "index": index, "by": by}


# Removing one cover and changing another (paper sample, move cap 16 m). Cover 0 is at
# (18.85, 17.1), cover 1 at (57.9, 18.85); a kept cover is checked against its own outline.
# | Round | Fix | Expected |
# | 5, 6 | remove 0, move 1 by 1 m | valid (was "cover 0 moves 40.09 m") |
# | 5, 6 | remove 0, add a cover at (65, 45) | valid (an added cover has no move) |
# | 5, 6 | remove 0, resize 1 x 1.2 | valid (was "cover 0 moves 39.09 m") |
# | 5, 6 | remove 1, move 0 by 1 m | valid |
# | 5, 6 | remove 0, move 1 by 17 m | cover 1 moves 17 m |
# | 5, 6 | remove 1, move 0 by 17 m | cover 0 moves 17 m |
# | 5 | remove 0, move 1 by 6 m towards B | keep-out names changed cover 1 |
# | 3 | move 0 by 1 m, resize 1 | valid |
# | 3 | move 1 by 17 m | cover 1 moves 17 m |
# | 3 | remove 0, move 1 by 1 m | round (round 3 removes nothing) |
# | 4 | remove 0; remove 0 and 1 | valid |
_ADD_FAR = {"action": "add_cover", "centre": [65.0, 45.0], "size": [2, 1], "height": "low"}
REMOVE_AND_CHANGE_VALID = [
    (n, case)
    for n in (5, 6)
    for case in (
        [remove_cover(0), move_cover(1, [1.0, 0.0])],
        [remove_cover(0), _ADD_FAR],
        [remove_cover(0), {"action": "resize_cover", "index": 1, "factor": 1.2}],
        [remove_cover(1), move_cover(0, [1.0, 0.0])],
    )
] + [
    (3, [move_cover(0, [1.0, 0.0]), {"action": "resize_cover", "index": 1, "factor": 1.2}]),
    (4, [remove_cover(0)]),
    (4, [remove_cover(0), remove_cover(1)]),
]
REMOVE_AND_CHANGE_REFUSED = [
    *[
        (n, case, reason)
        for n in (5, 6)
        for case, reason in (
            ([remove_cover(0), move_cover(1, [17.0, 0.0])], "cover 1 moves 17 m; a move is at"),
            ([remove_cover(1), move_cover(0, [0.0, 17.0])], "cover 0 moves 17 m; a move is at"),
        )
    ],
    (5, [remove_cover(0), move_cover(1, [-6.0, 0.0])], "changed cover 1 is 2.94 m from spawn B"),
    (3, [move_cover(1, [17.0, 0.0])], "cover 1 moves 17 m; a move is at"),
    (3, [remove_cover(0), move_cover(1, [1.0, 0.0])], "remove_cover is for round 4"),
]


@pytest.mark.parametrize(("round_no", "raw"), REMOVE_AND_CHANGE_VALID)
def test_a_kept_cover_is_checked_against_its_own_outline(round_no, raw):
    run(PAPER, round_no, *raw)


@pytest.mark.parametrize(("round_no", "raw", "reason"), REMOVE_AND_CHANGE_REFUSED)
def test_a_kept_cover_moved_too_far_or_too_near_is_still_refused(round_no, raw, reason):
    assert reason in refusal(PAPER, round_no, *raw)


def test_with_a_cover_removed_the_covers_after_are_named_as_on_the_map_before():
    actions = parse_actions(5, [remove_cover(0), move_cover(1, [1.0, 0.0]), _ADD_FAR])
    after = apply_actions(PAPER, 5, actions)
    shapes = validate_module._cover_shapes(PAPER, after, removed_covers(actions))
    assert [(s.name, s.changed, s.was) for s in shapes] == [
        ("cover 1", True, PAPER.covers[1].points),
        ("the new cover at (65, 45)", True, None),
    ]


def test_a_shrunk_cover_near_x_is_checked_but_a_new_height_is_not():
    near_x = with_markers(OPEN, objective=(30.0, 14.0))  # 3 m above cover 0
    resize = {"action": "resize_cover", "index": 0, "factor": 0.9}
    assert refusal(near_x, 3, resize).startswith("changed cover 0 is 3.3 m from X")
    run(near_x, 3, {"action": "set_cover_height", "index": 0, "height": "full"})


def test_keep_out_also_holds_around_spawns():
    reason = refusal(
        OPEN, 3, {"action": "add_cover", "centre": [52.0, 20.0], "size": [2, 2], "height": "low"}
    )
    assert reason.startswith("the new cover at (52, 20) is 2 m from spawn B")


def shorten(index, end, by_m):
    return {"action": "shorten_wall", "index": index, "end": end, "by_m": by_m}


def test_wall_pieces_left_by_a_shorten_or_a_gap_are_changed_shapes():
    run(OPEN, 4, shorten(0, "b", 3.0))  # 20 m from X
    before = with_markers(OPEN, objective=(30.0, 27.0))  # 2.8 m from the wall's face
    assert refusal(before, 4, shorten(0, "b", 3.0)).startswith("changed wall 0 is 2.8 m from X")
    gap = {"action": "open_gap", "index": 0, "at_m": 10.0, "width_m": 3.0}
    assert refusal(before, 4, gap).startswith("changed wall 0 is 3.15 m from X")


def test_shortening_a_wall_near_a_moved_spawn_is_refused():
    case_1 = run(PAPER, 1, move_b([52.7, 18.7]))  # 2.55 m from wall 9
    reason = refusal(case_1, 4, shorten(9, "a", 1.0))
    assert reason.startswith("changed wall 9 is 2.55 m from spawn B")


def test_reasons_name_walls_in_the_layout_the_fix_was_made_on():
    reason = refusal(
        PAPER,
        4,
        {"action": "open_gap", "index": 0, "at_m": 5.0, "width_m": 2.0},
        {"action": "add_wall", "a": [44.3, 31.0], "b": [44.3, 34.0]},
    )
    assert reason == (
        "the new wall (44.3, 31)–(44.3, 34) is 1.2 m from X; "
        "changed cover and walls stay 4 m from each spawn and X"
    )


def test_a_change_that_cuts_a_spawn_off_from_x_is_refused():
    # A wall across the map with a 3 m door; a new cover far from every marker fills the door,
    # touching both wall ends.
    split = Layout.model_validate(
        {
            "version": 1,
            "size_m": [60.0, 40.0],
            "walls": [
                {"a": [40.0, 0.0], "b": [40.0, 18.5]},
                {"a": [40.0, 21.5], "b": [40.0, 40.0]},
            ],
            "covers": [],
            "markers": {"spawn_a": [5.0, 20.0], "spawn_b": [55.0, 5.0], "objective": [20.0, 20.0]},
        }
    )
    door = {"action": "add_cover", "centre": [40.0, 20.0], "size": [1.5, 3.4], "height": "low"}
    reason = refusal(split, 3, door)
    assert reason == "spawn B can't walk to X after the change"


def test_given_before_results_skip_the_rules_run_on_the_old_layout(monkeypatch):
    results = check(PAPER)
    monkeypatch.setattr(validate_module, "check", lambda *_: pytest.fail("ran the rules again"))
    after = validate(PAPER, 1, parse_actions(1, [move_b([52.7, 18.7])]), results)
    assert after.markers.spawn_b == (52.7, 18.7)


@pytest.mark.parametrize(
    ("round_no", "raw"),
    [
        (1, move_b([52.7, 18.7])),
        (3, {"action": "add_cover", "centre": [30.0, 20.0], "size": [2.0, 1.0], "height": "low"}),
    ],
)
def test_validated_gives_the_rules_results_check_gives_on_the_layout_after(round_no, raw):
    after, results = validate_module.validated(PAPER, round_no, parse_actions(round_no, [raw]))
    assert after == run(PAPER, round_no, raw)
    assert results == check(after)
    assert results == check(Layout.model_validate_json(after.model_dump_json()))
