"""The ideas a fix round tried and why none became a card. Fake model answers and fake bots."""

import pickle

import pytest

from app.agent.fix_contract import fix_round_ask
from app.fixes.actions import ActionRefused, parse_actions
from app.fixes.tried import Tried, listed, refused
from app.fixes.validate import SpotRefused, validate
from tests.test_fix_round import PAPER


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
    move = [{"action": "move_cover", "index": 9, "by": [-9.0, 0.0]}]
    actions = parse_actions(3, move)
    with pytest.raises(ActionRefused) as caught:
        validate(PAPER, 3, actions)
    got = refused(PAPER, actions, caught.value)
    assert got.reason == "Refused: it isn't a change this round can make."
    assert "action 0" not in got.reason and "9" not in got.reason
