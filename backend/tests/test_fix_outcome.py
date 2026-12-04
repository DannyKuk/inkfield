from pathlib import Path
from types import SimpleNamespace

import pytest

from app.fixes.outcome import goal_is_met, goal_misses, round_outcome
from app.layout import Layout
from app.rules.base import RuleResult, check

PAPER = Path(__file__).parent / "fixtures" / "paper-sketch.layout.json"
# the paper sample as drawn: must rules 1, 2, 3, 5 and 9 fail
REAL = {r.id: r for r in check(Layout.model_validate_json(PAPER.read_text()))}


def play(normal=0.5, swapped=0.5, pooled=0.5):
    return SimpleNamespace(
        normal=SimpleNamespace(a_win_rate=normal),
        swapped=SimpleNamespace(a_win_rate=swapped),
        spawn_a_win_rate=pooled,
    )


def rule(id, passed=True, kind="must", name="Rule"):
    return RuleResult(id, name, kind, passed, 1.0, 1.0, "m", f"{name} text.")


PASSING = [rule(1), rule(4, kind="suggest")]
X_SEEN = REAL[5]
X = "rule 5 still fails (X is in plain view from spawn B; block the line with a wall or tall cover)"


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
    "rate, shown", [(0.553, "55.3%"), (0.447, "44.7%"), (0.5504, "55.04%"), (0.4496, "44.96%")]
)
def test_share_just_outside_band_never_reads_as_inside(rate, shown):
    out = round_outcome(PASSING, play(rate, 0.5, 0.5))
    assert f"team A wins {shown} as laid out, fair is 45-55%" in out.message


def test_share_with_no_decided_round_is_plain_english():
    out = round_outcome(PASSING, play(0.5, 0.5, None))
    assert "no round was decided pooled" in out.message
    assert "no result" not in out.message


def test_rule_ids_and_numbers_together():
    out = round_outcome([X_SEEN], play(0.7))
    assert out.failing_ids == [5, 12]
    assert X in out.message and "rule 12 still fails" in out.message


def test_first_two_rules_give_their_reason_the_rest_only_the_name():
    msg = round_outcome([REAL[3], REAL[5], REAL[9]], play()).message
    assert "rule 3 still fails (An enemy sees spawn A right from spawn B (needs 5.0 s)); " in msg
    assert "rule 5 still fails" in msg
    assert X in msg
    assert "rule 9 still fails (Passages wide enough)" in msg


def test_round_3_message_keeps_rule_9s_sentence_when_it_is_the_third_rule():
    msg = round_outcome([REAL[3], REAL[5], REAL[9]], play(), rounds_done=2).message
    assert "or close it with cover or a wall" in msg
    assert REAL[9].explanation.rstrip(".") in msg
    other = round_outcome([REAL[3], REAL[5], REAL[9]], play(), rounds_done=1).message
    assert "rule 9 still fails (Passages wide enough)" in other


def test_real_failures_read_without_raw_numbers_or_against():
    msg = round_outcome([REAL[2], REAL[5], REAL[9]], play(), rounds_done=1).message
    assert "rule 2 still fails (The two spawns can see each other; put a wall" in msg
    assert "against" not in msg and "1.0" not in msg


def test_failing_must_rule_with_fair_bots():
    out = round_outcome([*PASSING, X_SEEN], play())
    assert [r.id for r in out.failing_rules] == [5]
    assert out.unfair == [] and out.next_round == 1


def test_round_0_message():
    out = round_outcome([X_SEEN], play())
    assert out.message == (
        f"The map misses the goal: {X}. Round 1 may change the spawns: move a spawn."
    )


def test_after_round_1_names_next_round_and_rule():
    out = round_outcome([X_SEEN], play(), rounds_done=1)
    assert out.next_round == 2
    assert out.message.startswith("Moving spawns wasn't enough: " + X)
    assert "Round 2 may change the objective: move X." in out.message


def test_after_round_2_points_to_cover():
    out = round_outcome([X_SEEN, REAL[9]], play(), rounds_done=2)
    assert out.next_round == 3
    assert out.message.startswith("Moving spawns and X wasn't enough: rule 5")
    assert "rule 9" in out.message
    assert out.message.endswith("Round 3 may change cover: add, shrink or move cover.")


def test_after_round_3_points_to_structure():
    out = round_outcome([X_SEEN], play(), rounds_done=3)
    assert out.next_round == 4
    assert "Round 4 may change the structure" in out.message


def test_after_round_4_ends_with_a_note():
    out = round_outcome([X_SEEN], play(0.7, 0.5, 0.6), rounds_done=4)
    assert out.next_round is None and not out.goal_met
    assert out.message.startswith("No more rounds: " + X)
    assert "leans A, 60.0% over both arrangements" in out.message
    assert out.message.endswith("The scene is built from this map.")


def test_unfair_message_names_worst_share_and_band():
    out = round_outcome(PASSING, play(0.5, 0.3, 0.5), rounds_done=1)
    assert "team A wins 30.0% with sides swapped, fair is 45-55%" in out.message


def test_goal_met_after_a_round_stops_the_rounds():
    out = round_outcome(PASSING, play(), rounds_done=2)
    assert out.goal_met and out.next_round is None


def test_an_unfair_play_counts_as_one_more_miss_for_results_and_reports():
    shares = {"normal": {"a_win_rate": 0.6}, "swapped": {"a_win_rate": 0.5}}
    report = {**shares, "spawn_a_win_rate": 0.5}
    assert goal_misses(2, play()) == 2 and goal_misses(2, play(0.6)) == 3
    assert goal_misses(0, report) == 1 and not goal_is_met(0, report)
    assert goal_misses(0, play(pooled=None)) == 2  # no decided round is not fair, and far
    assert goal_is_met(0, play(0.45, 0.55, 0.5))  # the band's edges are fair


def test_a_play_more_than_fifteen_points_from_fair_counts_as_two_misses():
    assert goal_misses(0, play(0.5, 0.5, 0.6)) == 1  # unfair, not far
    assert goal_misses(0, play(0.5, 0.5, 0.7)) == 2  # 20 points
    assert goal_misses(3, play(0.5, 0.5, 0.2)) == 5  # far on the other side too
    assert goal_misses(0, play(0.81, 0.5, 0.5)) == 2  # any one of the three shares


def test_row_8_the_point_estimate_decides_at_the_line():
    assert goal_misses(0, play(0.5, 0.5, 0.646)) == 1  # 14.6 points: not far
    assert goal_misses(0, play(0.5, 0.5, 0.65)) == 1  # exactly 15 is not more than 15
    assert goal_misses(0, play(0.5, 0.5, 0.35)) == 1  # nor from the other side
    assert goal_misses(0, play(0.5, 0.5, 0.654)) == 2  # 15.4 points


def test_row_10_no_decided_round_is_far():
    assert goal_misses(0, play(pooled=None)) == 2
    assert goal_misses(1, play(None, None, None)) == 3


def test_the_playtest_report_reads_the_same():
    report = {"normal": {"a_win_rate": 0.5}, "swapped": {"a_win_rate": 0.5}}
    assert goal_misses(0, {**report, "spawn_a_win_rate": 0.7}) == 2


def test_the_message_says_far_from_fair_only_for_a_far_worst_share():
    far = round_outcome(PASSING, play(0.5, 0.3, 0.5), rounds_done=1)
    near = round_outcome(PASSING, play(0.5, 0.4, 0.5), rounds_done=1)
    assert "the bots find it far from fair: team A wins 30.0% with sides swapped" in far.message
    assert "the bots find it unfair: team A wins 40.0% with sides swapped" in near.message
    assert far.failing_ids == [12] and near.failing_ids == [12]  # still one rule 12


def test_the_summary_names_the_rules_and_leaves_the_numbers_to_the_message():
    out = round_outcome([X_SEEN], play(0.7), rounds_done=1)
    assert out.summary.startswith("Moving spawns wasn't enough: rules ")
    assert out.summary.endswith("still fail. Round 2 may change the objective: move X.")
    assert "(" not in out.summary and "(" in out.message


def test_the_rule_12_text_reads_the_pooled_share_like_the_screen():
    out = round_outcome(PASSING, play(0.648, 0.353, 0.6473), rounds_done=1)
    assert "leans A, 64.7% over both arrangements" in out.message
    out = round_outcome(PASSING, play(0.352, 0.647, 0.3527), rounds_done=1)
    assert "leans B, 64.7% over both arrangements" in out.message


@pytest.mark.parametrize("k, shown", [(771, "64.3%"), (675, "56.3%"), (775, "64.6%")])
def test_exact_ties_round_up_like_the_screen(k, shown):
    from app.fixes.outcome import _percent

    assert _percent(k / 1200) == shown
