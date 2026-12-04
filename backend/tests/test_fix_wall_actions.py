import copy
import json
import math
from pathlib import Path

import pytest

from app.fixes.actions import (
    _MODELS,
    ROUND_KINDS,
    ActionRefused,
    AddWall,
    OpenGap,
    RemoveCover,
    RemoveWall,
    ShortenWall,
    apply_actions,
    check_round,
    parse_actions,
)
from app.layout import Layout, Wall

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
# Wall 0 runs (23.2, 11.7) to (52.1, 12.8), about 28.9 m; wall 9 is about 9.1 m.
LONG, SHORT = 0, 9


def parsed(round_no: int, *raw: dict):
    return parse_actions(round_no, list(raw))


def applied(*raw: dict, layout: Layout = PAPER) -> Layout:
    return apply_actions(layout, 4, parsed(4, *raw))


def refusal(*raw: dict, layout: Layout = PAPER) -> str:
    with pytest.raises(ActionRefused) as err:
        applied(*raw, layout=layout)
    return str(err.value)


def length(wall) -> float:
    return math.hypot(wall.b[0] - wall.a[0], wall.b[1] - wall.a[1])


def test_every_round_4_kind_has_a_typed_model():
    assert all(kind in _MODELS for kinds in ROUND_KINDS.values() for kind in kinds)
    expected = {
        "add_wall": (AddWall, {"a": [10, 10], "b": [14, 10]}),
        "shorten_wall": (ShortenWall, {"index": 0, "end": "a", "by_m": 2}),
        "open_gap": (OpenGap, {"index": 0, "at_m": 10, "width_m": 2}),
        "remove_cover": (RemoveCover, {"index": 0}),
        "remove_wall": (RemoveWall, {"index": 0}),
    }
    for kind, (model, fields) in expected.items():
        assert isinstance(parsed(4, {"action": kind, **fields})[0], model)


@pytest.mark.parametrize("round_no", [1, 2, 3])
@pytest.mark.parametrize(
    "raw",
    [
        {"action": "add_wall", "a": [10, 10], "b": [14, 10]},
        {"action": "shorten_wall", "index": 0, "end": "a", "by_m": 2},
        {"action": "open_gap", "index": 0, "at_m": 10, "width_m": 2},
        {"action": "remove_cover", "index": 0},
        {"action": "remove_wall", "index": 0},
    ],
)
def test_wall_actions_are_for_round_4_only(round_no, raw):
    with pytest.raises(ActionRefused, match=f"round {round_no} allows only"):
        parsed(round_no, raw)


def test_round_4_refuses_the_other_rounds_actions():
    with pytest.raises(ActionRefused, match="move_cover is for round 3; round 4 allows only"):
        parsed(4, {"action": "move_cover", "index": 0, "by": [1, 0]})


def test_add_wall_appends_one_wall_at_the_end():
    out = applied({"action": "add_wall", "a": [30, 20], "b": [34, 20]})
    assert out.walls[:-1] == PAPER.walls
    assert (out.walls[-1].a, out.walls[-1].b) == ((30, 20), (34, 20))
    assert out.covers == PAPER.covers


@pytest.mark.parametrize(("b", "ok"), [([30.9, 20], False), ([31, 20], True), ([42, 20], True)])
def test_add_wall_length_is_one_to_twelve_metres(b, ok):
    raw = {"action": "add_wall", "a": [30, 20], "b": b}
    if ok:
        parsed(4, raw)  # a lone wall under 2 m is the round check's to refuse
    else:
        with pytest.raises(ActionRefused, match="action 0: a new wall must be 1.0 to 12.0 m long"):
            parsed(4, raw)


def test_a_wall_longer_than_twelve_metres_is_refused():
    with pytest.raises(ActionRefused, match="12.0 m"):
        parsed(4, {"action": "add_wall", "a": [30, 20], "b": [42.1, 20]})


def test_add_wall_off_the_map_is_refused_by_layout_validation():
    assert "outside the map" in refusal({"action": "add_wall", "a": [78, 20], "b": [82, 20]})


def test_shorten_wall_pulls_the_named_end_towards_the_other():
    old = PAPER.walls[LONG]
    out = applied({"action": "shorten_wall", "index": LONG, "end": "b", "by_m": 5})
    new = out.walls[LONG]
    assert new.a == old.a
    assert length(new) == pytest.approx(length(old) - 5)
    # Still on the same line: the cut end lies between a and b.
    t = (new.b[0] - old.a[0]) / (old.b[0] - old.a[0])
    assert new.b[1] == pytest.approx(old.a[1] + t * (old.b[1] - old.a[1]))
    assert len(out.walls) == len(PAPER.walls)
    out = applied({"action": "shorten_wall", "index": LONG, "end": "a", "by_m": 5})
    assert out.walls[LONG].b == old.b
    assert length(out.walls[LONG]) == pytest.approx(length(old) - 5)


def test_shorten_wall_leaving_too_short_a_piece_is_refused():
    total = length(PAPER.walls[SHORT])
    # End a sits on another wall, so the piece kept there may be 0.5 m.
    reason = refusal({"action": "shorten_wall", "index": SHORT, "end": "b", "by_m": total - 0.4})
    assert reason.startswith(f"action 0: wall {SHORT} is 9.1 m long: shortening by ")
    assert reason.endswith("leaves a piece of 0.40 m (at least 0.5 m); remove the wall instead")
    applied({"action": "shorten_wall", "index": SHORT, "end": "b", "by_m": total - 0.5})
    # End b is free: the piece kept there stands alone and must be 2 m.
    reason = refusal({"action": "shorten_wall", "index": SHORT, "end": "a", "by_m": total - 1.9})
    assert reason.endswith("1.90 m standing alone (at least 2 m); remove the wall instead")
    applied({"action": "shorten_wall", "index": SHORT, "end": "a", "by_m": total - 2.0})
    assert "leaves a piece" in refusal(
        {"action": "shorten_wall", "index": SHORT, "end": "a", "by_m": total + 3}
    )


def test_open_gap_splits_a_wall_into_two_pieces_with_the_gap_between():
    old = PAPER.walls[LONG]
    total = length(old)
    out = applied({"action": "open_gap", "index": LONG, "at_m": 10, "width_m": 2})
    first, second = out.walls[LONG], out.walls[LONG + 1]
    assert len(out.walls) == len(PAPER.walls) + 1
    assert out.walls[LONG + 2 :] == PAPER.walls[LONG + 1 :]
    assert first.a == old.a
    assert second.b == old.b
    assert length(first) == pytest.approx(9)
    assert length(second) == pytest.approx(total - 11)
    assert math.hypot(second.a[0] - first.b[0], second.a[1] - first.b[1]) == pytest.approx(2)
    # Both pieces lie on the old wall's line.
    for p in (first.b, second.a):
        t = (p[0] - old.a[0]) / (old.b[0] - old.a[0])
        assert p[1] == pytest.approx(old.a[1] + t * (old.b[1] - old.a[1]))


@pytest.mark.parametrize(
    ("at_m", "width_m", "left"),
    [
        (1.2, 2.0, "0.20 m standing alone (at least 2 m)"),
        (0.5, 1.0, "0.00 m (at least 0.5 m)"),
        (28.0, 2.0, "0.00 m (at least 0.5 m)"),
    ],
)
def test_a_gap_leaving_too_short_a_piece_is_refused(at_m, width_m, left):
    reason = refusal({"action": "open_gap", "index": LONG, "at_m": at_m, "width_m": width_m})
    assert reason.startswith(f"action 0: wall {LONG} is 28.9 m long: a {width_m} m gap")
    assert f"leaves a piece of {left}; shorten the wall from that end instead" in reason


def test_a_gap_may_leave_two_metres_alone_and_half_a_metre_joined():
    # Wall 0's end a is free, its end b sits on another wall.
    total = length(PAPER.walls[LONG])
    out = applied({"action": "open_gap", "index": LONG, "at_m": 3.0, "width_m": 2})
    assert length(out.walls[LONG]) == pytest.approx(2.0)
    out = applied({"action": "open_gap", "index": LONG, "at_m": total - 1.5, "width_m": 2})
    assert length(out.walls[LONG + 1]) == pytest.approx(0.5)


@pytest.mark.parametrize("width_m", [0.9, 6.1, 0, -2, True])
def test_gap_width_is_one_to_six_metres(width_m):
    with pytest.raises(ActionRefused, match="action 0: width_m"):
        parsed(4, {"action": "open_gap", "index": 0, "at_m": 10, "width_m": width_m})


@pytest.mark.parametrize("by_m", [0, -1, True])
def test_shorten_by_must_be_positive(by_m):
    with pytest.raises(ActionRefused, match="action 0: by_m"):
        parsed(4, {"action": "shorten_wall", "index": 0, "end": "a", "by_m": by_m})


def test_shorten_end_must_be_a_or_b():
    with pytest.raises(ActionRefused, match="action 0: end"):
        parsed(4, {"action": "shorten_wall", "index": 0, "end": "c", "by_m": 1})


def test_remove_wall_drops_it_and_keeps_the_others_in_order():
    out = applied({"action": "remove_wall", "index": SHORT})
    assert out.walls == PAPER.walls[:SHORT] + PAPER.walls[SHORT + 1 :]
    assert out.covers == PAPER.covers


def test_remove_cover_drops_it():
    out = applied({"action": "remove_cover", "index": 0})
    assert out.covers == PAPER.covers[1:]
    assert out.walls == PAPER.walls


@pytest.mark.parametrize("index", [99, -1])
@pytest.mark.parametrize(
    ("kind", "extra", "what", "count"),
    [
        ("remove_wall", {}, "wall", len(PAPER.walls)),
        ("shorten_wall", {"end": "a", "by_m": 1}, "wall", len(PAPER.walls)),
        ("open_gap", {"at_m": 5, "width_m": 2}, "wall", len(PAPER.walls)),
        ("remove_cover", {}, "cover", len(PAPER.covers)),
    ],
)
def test_a_missing_index_is_refused(kind, extra, what, count, index):
    reason = refusal({"action": kind, "index": index, **extra})
    assert reason == f"action 0: {what} {index} does not exist (the map has {count})"


# Indices mean the input layout. One action that removes or splits a wall moves the later walls
# in the list, so a second action on the same wall is a clash; other walls keep their input index.
def test_two_actions_on_one_wall_or_cover_are_refused():
    gap = {"action": "open_gap", "index": LONG, "at_m": 10, "width_m": 2}
    assert refusal(gap, {"action": "remove_wall", "index": LONG}) == (
        f"action 1: wall {LONG} is already changed by action 0"
    )
    assert "already changed by action 0" in refusal(
        {"action": "shorten_wall", "index": LONG, "end": "a", "by_m": 2}, gap
    )
    assert refusal(
        {"action": "remove_cover", "index": 1}, {"action": "remove_cover", "index": 1}
    ) == ("action 1: cover 1 is already changed by action 0")


def test_a_later_index_still_names_the_input_wall_after_a_split_or_removal():
    out = applied(
        {"action": "remove_wall", "index": 1},
        {"action": "open_gap", "index": LONG, "at_m": 10, "width_m": 2},
        {"action": "shorten_wall", "index": SHORT, "end": "b", "by_m": 3},
    )
    old = PAPER.walls
    shortened = [w for w in out.walls if w.a == old[SHORT].a]
    assert len(shortened) == 1
    assert length(shortened[0]) == pytest.approx(length(old[SHORT]) - 3)
    assert old[1] not in out.walls
    assert out.walls[0].a == old[0].a and out.walls[1].b == old[0].b
    assert len(out.walls) == len(old) - 1 + 1
    # Same result in any order.
    again = applied(
        {"action": "shorten_wall", "index": SHORT, "end": "b", "by_m": 3},
        {"action": "open_gap", "index": LONG, "at_m": 10, "width_m": 2},
        {"action": "remove_wall", "index": 1},
    )
    assert again == out


def test_added_walls_cannot_be_named_by_index():
    reason = refusal(
        {"action": "add_wall", "a": [30, 20], "b": [34, 20]},
        {"action": "remove_wall", "index": len(PAPER.walls)},
    )
    assert f"wall {len(PAPER.walls)} does not exist" in reason


def test_applying_wall_actions_leaves_the_input_unchanged_and_the_result_valid():
    before = copy.deepcopy(PAPER.model_dump())
    out = applied(
        {"action": "open_gap", "index": LONG, "at_m": 10, "width_m": 2},
        {"action": "remove_cover", "index": 0},
        {"action": "add_wall", "a": [30, 20], "b": [34, 20]},
    )
    assert PAPER.model_dump() == before
    Layout.model_validate(out.model_dump())
    assert out.markers == PAPER.markers


def test_a_proposal_is_still_one_to_three_actions():
    remove = {"action": "remove_wall", "index": 0}
    with pytest.raises(ActionRefused):
        parse_actions(4, [remove] * 4)
    with pytest.raises(ActionRefused):
        check_round(PAPER, 4, [])


# The decision's round-4 example cases. The no-regression check (rule 9 passed before and fails
# after) is a later validation step, so case 13 passes the round check and applies here.
def test_case_13_add_wall_near_b_after_case_9():
    after_case_9 = apply_actions(
        PAPER, 3, parsed(3, {"action": "move_cover", "index": 1, "by": [-0.6, 0]})
    )
    raw = {"action": "add_wall", "a": [50.1, 12.8], "b": [50.1, 15.5]}
    actions = parsed(4, raw)
    check_round(after_case_9, 4, actions)
    out = apply_actions(after_case_9, 4, actions)
    assert len(out.walls) == len(after_case_9.walls) + 1
    assert (out.walls[-1].a, out.walls[-1].b) == ((50.1, 12.8), (50.1, 15.5))
    assert length(out.walls[-1]) == pytest.approx(2.7)


def test_case_14_round_3_refuses_removing_a_wall():
    with pytest.raises(ActionRefused, match="remove_wall is for round 4; round 3 allows only"):
        apply_actions(PAPER, 3, [RemoveWall(action="remove_wall", index=9)])


BORDER_WALL = ((16.3, 49.5), (80.0, 1.9))  # b lies on the 80 m border; drifts if recomputed


@pytest.mark.parametrize("flipped", [False, True])
@pytest.mark.parametrize("end", ["a", "b"])
def test_shorten_keeps_the_other_end_exactly_on_the_border(flipped, end):
    a, b = BORDER_WALL[::-1] if flipped else BORDER_WALL
    layout = PAPER.model_copy(update={"walls": [Wall(a=a, b=b)]})
    out = applied({"action": "shorten_wall", "index": 0, "end": end, "by_m": 0.5}, layout=layout)
    kept = out.walls[0].b if end == "a" else out.walls[0].a
    assert kept == (b if end == "a" else a)


@pytest.mark.parametrize("flipped", [False, True])
@pytest.mark.parametrize("at_m", [3, 60])
def test_open_gap_keeps_both_wall_ends_exactly(flipped, at_m):
    a, b = BORDER_WALL[::-1] if flipped else BORDER_WALL
    layout = PAPER.model_copy(update={"walls": [Wall(a=a, b=b)]})
    out = applied({"action": "open_gap", "index": 0, "at_m": at_m, "width_m": 1}, layout=layout)
    assert out.walls[0].a == a
    assert out.walls[1].b == b
