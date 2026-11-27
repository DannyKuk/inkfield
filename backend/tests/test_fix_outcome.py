from types import SimpleNamespace

import pytest

from app.fixes.outcome import round_outcome
from app.rules.base import RuleResult


def play(normal=0.5, swapped=0.5, pooled=0.5):
    return SimpleNamespace(
        normal=SimpleNamespace(a_win_rate=normal),
        swapped=SimpleNamespace(a_win_rate=swapped),
        spawn_a_win_rate=pooled,
    )


def rule(id, passed=True, kind="must", name="Rule", value=1.0, threshold=1.0, unit="m"):
    return RuleResult(id, name, kind, passed, value, threshold, unit, "text")


PASSING = [rule(1), rule(4, kind="suggest")]
X_SEEN = rule(5, False, name="X not visible", value=1.0, threshold=0.0, unit="can see")
X = "rule 5 still fails (X not visible: 1.0 can see against 0.0 can see)"


def test_goal_met_when_fair_and_musts_pass():
    out = round_outcome([*PASSING, rule(7, passed=False, kind="suggest")], play())
    assert out.goal_met and out.next_round is None and out.failing_rules == []


def test_failing_suggest_rule_does_not_count():
    assert round_outcome([rule(4, passed=False, kind="suggest")], play()).goal_met


def test_fair_band_edges_are_fair():
    assert round_outcome(PASSING, play(0.45, 0.55, 0.45)).goal_met


@pytest.mark.parametrize("rates", [(0.62, 0.5, 0.56), (0.5, 0.3, 0.5), (0.5, 0.5, None)])
def test_unfair_playtest_misses_goal(rates):
    out = round_outcome(PASSING, play(*rates))
    assert not out.goal_met and out.unfair and out.next_round == 1
    assert out.failing_ids == [12] and "rule 12 still fails" in out.message


@pytest.mark.parametrize(
    "rate, shown", [(0.553, "55.3%"), (0.447, "44.7%"), (0.5504, "55.1%"), (0.4496, "44.9%")]
)
def test_share_just_outside_band_never_reads_as_inside(rate, shown):
    out = round_outcome(PASSING, play(rate))
    assert f"team A wins {shown} as laid out, fair is 45-55%" in out.message


def test_share_with_no_decided_round_is_plain_english():
    out = round_outcome(PASSING, play(0.5, 0.5, None))
    assert "no round was decided pooled" in out.message
    assert "no result" not in out.message


def test_rule_ids_and_numbers_together():
    out = round_outcome([X_SEEN], play(0.7))
    assert out.failing_ids == [5, 12]
    assert X in out.message and "rule 12 still fails" in out.message


def test_numbers_are_capped_to_keep_the_line_short():
    rules = [rule(i, False, name=f"R{i}", value=1.7, threshold=2.0, unit="m") for i in (1, 2, 3)]
    msg = round_outcome(rules, play()).message
    assert "rule 1 still fails (R1: 1.7 m against 2.0 m)" in msg
    assert "rule 2 still fails (R2: 1.7 m against 2.0 m)" in msg
    assert "rule 3 still fails (R3)" in msg


def test_failing_must_rule_with_fair_bots():
    out = round_outcome([*PASSING, X_SEEN], play())
    assert [r.id for r in out.failing_rules] == [5]
    assert out.unfair == [] and out.next_round == 1


def test_round_0_message():
    out = round_outcome([X_SEEN], play())
    assert out.message == (
        f"The map misses the goal: {X}. "
        "Round 1 may change the spawns: move a spawn. Cost is from 1 per change."
    )


def test_after_round_1_names_next_round_and_rule():
    out = round_outcome([X_SEEN], play(), rounds_done=1)
    assert out.next_round == 2
    assert out.message.startswith("Moving spawns wasn't enough: " + X)
    assert "Round 2 may change the objective: move X." in out.message


def test_after_round_2_points_to_cover():
    out = round_outcome([X_SEEN, rule(9, passed=False)], play(), rounds_done=2)
    assert out.next_round == 3
    assert out.message.startswith("Moving spawns and X wasn't enough: rule 5")
    assert "rule 9" in out.message
    assert out.message.endswith(
        "Round 3 may change cover: add, shrink or move cover. Cost is 3-4 per change."
    )


def test_after_round_3_points_to_structure():
    out = round_outcome([X_SEEN], play(), rounds_done=3)
    assert out.next_round == 4
    assert "Round 4 may change the structure" in out.message


def test_after_round_4_ends_with_a_note():
    out = round_outcome([X_SEEN], play(0.7, 0.5, 0.6), rounds_done=4)
    assert out.next_round is None and not out.goal_met
    assert out.message.startswith("No more rounds: " + X)
    assert "team A wins 70% as laid out" in out.message
    assert out.message.endswith("The scene is built from this map.")


def test_unfair_message_names_worst_share_and_band():
    out = round_outcome(PASSING, play(0.5, 0.3, 0.4), rounds_done=1)
    assert "team A wins 30% with sides swapped, fair is 45-55%" in out.message


def test_goal_met_after_a_round_stops_the_rounds():
    out = round_outcome(PASSING, play(), rounds_done=2)
    assert out.goal_met and out.next_round is None
