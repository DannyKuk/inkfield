"""The ideas a fix round tried and why none became a card. Fake model answers and fake bots."""

import pickle
from functools import partial

import pytest

from app.agent.fix_contract import fix_round_ask
from app.fixes.actions import ActionRefused, parse_actions
from app.fixes.answer import check_answer
from app.fixes.tried import Tried, dropped, listed, refused
from app.fixes.validate import SpotRefused, check_change, validate, validated
from app.layout import Layout
from tests.test_fix_answer import answer, proposal
from tests.test_fix_outside import BASE, gap
from tests.test_fix_round import PAPER
from tests.test_fix_validate import OPEN, move_b, move_x, run, with_markers


def test_the_listed_ideas_are_capped_and_the_rest_counted():
    tries = [Tried(f"idea {i}", "x", "y") for i in range(5)] + [Tried("idea 0", "x", "y")]
    shown, more = listed(tries, cap=2)
    assert [t["idea"] for t in shown] == ["idea 0", "idea 1"] and more == 3  # twins count once


def test_a_question_stored_without_the_list_still_loads():
    old = {"options": [], "problem": "no_safe_change", "escalation": "x", "failing": [3]}
    ask = fix_round_ask(3, old)
    assert (ask["tried"], ask["tried_more"]) == ([], 0)


def test_a_refusal_keeps_its_code_and_plain_sentence_through_a_pool_worker():
    plain = ActionRefused("m", "breaks_rule", "it would break the rule")
    spot = SpotRefused("m", "keep_out", 4.0, marker="objective", name="X", plain="too close")
    for error in (plain, spot):
        again = pickle.loads(pickle.dumps(error))
        assert (again.code, again.plain, str(again)) == (error.code, error.plain, "m")


def test_a_cover_too_close_to_x_is_refused_in_place_words():
    move = [{"action": "add_cover", "centre": [49.0, 29.6], "size": [2.0, 2.0], "height": "low"}]
    actions = parse_actions(3, move)
    with pytest.raises(SpotRefused) as caught:
        validate(PAPER, 3, actions)
    got = refused(PAPER, actions, caught.value)
    assert got.code == "keep_out"
    assert got.reason == "Refused: the new cover would sit 3.7 m from X, under the 4 m minimum."
    assert got.idea.startswith("Add a low cover 2 x 2 m")


def test_a_moved_cover_too_close_to_a_spawn_is_named_by_its_place():
    move = [{"action": "move_cover", "index": 1, "by": [-6.0, 0.0]}]
    actions = parse_actions(3, move)
    with pytest.raises(SpotRefused) as caught:
        validate(PAPER, 3, actions)
    got = refused(PAPER, actions, caught.value)
    assert got.idea == "Move the low cover right of spawn B left by 6 m"
    assert got.reason == (
        "Refused: the changed low cover right of spawn B would sit 2.94 m from spawn B, "
        "under the 4 m minimum."
    )


def test_a_refusal_with_no_plain_sentence_never_shows_its_internal_message():
    actions = parse_actions(1, [{"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}])
    got = refused(PAPER, actions, ActionRefused("action 0: internal detail 9"))
    assert got.reason == "Refused: it isn't a change this round can make."


def real(before, round_no, *raw, asked=None):
    """The tried idea of a proposal that a real validation refuses."""
    actions = parse_actions(round_no, list(raw))
    check = partial(check_change, asked=asked or before)
    with pytest.raises(ActionRefused) as caught:
        validated(before, round_no, actions, None, check)
    return refused(before, actions, caught.value)


SPLIT = Layout.model_validate(
    {
        "version": 1,
        "size_m": [60.0, 40.0],
        "walls": [{"a": [40.0, 0.0], "b": [40.0, 18.5]}, {"a": [40.0, 21.5], "b": [40.0, 40.0]}],
        "covers": [],
        "markers": {"spawn_a": [5.0, 20.0], "spawn_b": [55.0, 5.0], "objective": [20.0, 20.0]},
    }
)
CASE_9 = run(PAPER, 3, {"action": "move_cover", "index": 1, "by": [-0.6, 0]})
ROUND_2 = with_markers(PAPER, spawn_b=(60.0, 23.0), objective=(45.1, 29.5))
WIDE_COVER = {"action": "add_cover", "centre": [22.5, 25.9], "size": [0.5, 5.8], "height": "full"}
GAP_AT = gap(2, 27.84, 5.0)
ADD_WALL = {"action": "add_wall", "a": [50.1, 12.8], "b": [50.1, 15.5]}
COVER_AT_X = {"action": "add_cover", "centre": [44.3, 32.6], "size": [2, 2], "height": "low"}
# Fills the door, touching both wall ends.
CROSS_DOOR = {"action": "add_cover", "centre": [40.0, 20.0], "size": [1.5, 3.4], "height": "low"}
A_TO_OUTSIDE = {"action": "move_spawn", "spawn": "a", "to": [5.5, 30.0]}
# name: (map, round, actions, code, the sentence the user reads); each refused by real validation
REFUSALS = {
    "a move over the cap": (
        PAPER, 1, [move_b([64.7, 18.7])], "too_far",
        "Refused: spawn B would move 18 m, over the 16 m limit.",
    ),
    "a spawn past the sheet": (
        PAPER, 1, [move_b([81, 18.7])], "off_sheet",
        "Refused: it would put a point outside the map.",
    ),
    "a spawn past the drawn outline": (
        PAPER, 1, [move_b([46.7, 8.0])], "off_map",
        "Refused: spawn B would stand outside the drawn map.",
    ),
    "a spawn onto ground called outside": (
        PAPER, 1, [A_TO_OUTSIDE], "off_map",
        "Refused: spawn A would stand on ground you called outside the map.",
    ),
    "X on a cover": (
        OPEN, 2, [move_x([30.0, 20.0])], "on",
        "Refused: X would stand on the low cover below X.",
    ),
    "a spawn near a cover": (
        PAPER, 1, [move_b([54.7, 18.7])], "clearance",
        "Refused: spawn B would sit 0.95 m from the low cover right of spawn B, "
        "under the 2 m minimum.",
    ),
    "a cover near X": (
        PAPER, 3, [COVER_AT_X], "keep_out",
        "Refused: the new cover would sit 2 m from X, under the 4 m minimum.",
    ),
    "a wall that breaks a rule": (
        CASE_9, 4, [ADD_WALL], "breaks_rule",
        "Refused: it would break the rule \u201cPassages wide enough\u201d, which passes now.",
    ),
    "a cover that worsens a failing rule": (
        ROUND_2, 3, [WIDE_COVER], "worse_rule",
        "Refused: it would make the failing rule \u201cPassages wide enough\u201d worse.",
    ),
    "a cover that shuts a spawn off from X": (
        SPLIT, 3, [CROSS_DOOR], "no_walk",
        "Refused: spawn B could no longer walk to X.",
    ),
    "a gap that joins ground called outside to the map": (
        BASE, 4, [GAP_AT], "outside_answer",
        "Refused: it would change which ground counts as outside the map, as you answered.",
    ),
}  # fmt: skip


@pytest.mark.parametrize(
    ("before", "round_no", "raw", "code", "reason"), REFUSALS.values(), ids=REFUSALS
)
def test_a_real_refusal_has_its_code_and_a_sentence_in_place_words(
    before, round_no, raw, code, reason
):
    got = real(before, round_no, *raw, asked=BASE if before is BASE else None)
    assert (got.code, got.reason) == (code, reason)


def drops(round_no, *proposals):
    """What the answer check kept as dropped, as tried ideas on the paper sample."""
    got = check_answer(round_no, PAPER, answer(*proposals))
    return [dropped(PAPER, d) for d in got.dropped]


def shorten(index, by):
    return {"action": "shorten_wall", "index": index, "end": "a", "by_m": by}


def test_a_proposal_the_answer_check_drops_after_reading_it_is_kept_with_its_reason():
    got = drops(
        4,
        proposal(shorten(10, 4.7), ids=[9]),
        proposal(shorten(3, 1.0), shorten(3, 2.0), ids=[9]),
        proposal({"action": "move_spawn", "spawn": "b", "to": {"x": 52.7, "y": 18.7}}, ids=[9]),
    )
    assert [(t.code, t.reason) for t in got] == [
        ("short_piece", "Refused: it would leave a piece of wall too short."),
        ("changed_twice", "Refused: it changes the same wall twice."),
        ("wrong_kind", "Refused: that kind of change is for another round."),
    ]
    assert [t.idea for t in got][2] == "Move spawn B 6 m right"
    assert got[0].idea == "Shorten the wall 8.3 m left of X by 4.7 m"


def test_a_proposal_that_names_no_known_rule_is_kept_too():
    (got,) = drops(4, proposal(shorten(3, 1.0), ids=[77]))
    assert (got.code, got.reason) == ("no_rule", "Refused: it names no rule the change aims at.")


@pytest.mark.parametrize(
    ("round_no", "action", "idea"),
    [
        (
            3,
            {"action": "move_cover", "index": 9, "by": {"x": 1, "y": 0}},
            "Move a cover right by 1 m",
        ),
        (
            4,
            {"action": "shorten_wall", "index": 99, "end": "a", "by_m": 1},
            "Shorten a wall by 1 m",
        ),
        (4, {"action": "remove_cover", "index": 9}, "Remove a cover"),
        (1, {"action": "remove_wall", "index": 99}, "Remove a wall"),
    ],
)
def test_a_proposal_naming_a_shape_the_map_lacks_is_listed_without_an_index(round_no, action, idea):
    (got,) = drops(round_no, proposal(action, ids=[9]))
    assert got.idea == idea and got.reason.startswith("Refused: ")


def test_a_proposal_whose_actions_cant_be_read_is_not_kept():
    assert drops(4, proposal({"action": "dance"}), proposal({"nope": 1})) == []
