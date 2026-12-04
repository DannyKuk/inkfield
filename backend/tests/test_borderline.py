"""A win share near the fair line says borderline: the rule, the card and the rule 12 message."""

import dataclasses
from typing import Any

import pytest

from app.agent import playtest_stage
from app.agent.fix_contract import FixOption
from app.agent.playtest_stage import (
    is_borderline,
    is_borderline_bar,
    is_borderline_range,
    is_fair,
)
from app.bots import PlaytestResult, run
from app.fixes import fences
from app.fixes.cards import card
from app.fixes.outcome import goal_is_met, goal_misses, outcome_from_rules
from app.fixes.rank import Option
from app.layout import Layout
from app.rules.base import RuleResult
from tests.test_bots_sim import mirrored


def bar(rate: float | None, lo: float | None = None, hi: float | None = None) -> dict[str, Any]:
    return {"a_win_rate": rate, "a_win_ci95": None if lo is None else [lo, hi]}


def play(normal, swapped, pooled=None, rounds=4000, likely=None) -> dict[str, Any]:
    """A playtest report; the pooled share is the mean of the two bars unless given."""
    if pooled is None and normal["a_win_rate"] is not None and swapped["a_win_rate"] is not None:
        pooled = (normal["a_win_rate"] + swapped["a_win_rate"]) / 2
    report = {"rounds": rounds, "normal": normal, "swapped": swapped, "spawn_a_win_rate": pooled}
    return report | ({"spawn_a_likely": list(likely)} if likely else {})


MID = bar(0.52, 0.505, 0.535)  # clear of both edges

# (case, play, borderline?) the example table of the decision
CASES = [
    ("1 live card, swapped 46.2%", play(MID, bar(0.462, 0.447, 0.478)), True),
    ("2 re-test, swapped 44.9%", play(MID, bar(0.449, 0.434, 0.465)), True),
    ("3 recorded run, 53.3 / 46.2", play(bar(0.533, 0.518, 0.548), bar(0.462, 0.447, 0.477)), True),
    ("4 54.2% (52.6-55.7)", play(bar(0.542, 0.526, 0.557), bar(0.5, 0.485, 0.515)), True),
    ("5 an edge exactly on the range", play(bar(0.465, 0.45, 0.48), bar(0.5, 0.485, 0.515)), True),
    ("6 just clear", play(bar(0.467, 0.452, 0.482), bar(0.5, 0.485, 0.515)), False),
    ("7 clearly out, 43.0%", play(bar(0.43, 0.415, 0.445), bar(0.5, 0.485, 0.515)), False),
    ("8 near the far line", play(bar(0.353, 0.338, 0.368), bar(0.5, 0.485, 0.515)), False),
    ("9 screening, 1000 per side", play(bar(0.47, 0.439, 0.501), MID, rounds=1000), False),
    ("10 nothing decided", play(bar(None), bar(None), None), False),
    (
        "one bar clearly out, the other borderline",
        play(bar(0.35, 0.335, 0.365), bar(0.449, 0.434, 0.465)),
        False,
    ),
    ("both out bars borderline", play(bar(0.44, 0.425, 0.455), bar(0.449, 0.434, 0.465)), True),
    ("a bar with no range", play(bar(0.46), MID), False),
    ("the upper edge", play(bar(0.56, 0.545, 0.575), MID), True),
]

CLEAR = bar(0.53, 0.515, 0.545)  # in band, its own range clear of both edges

# (case, play, fair?, borderline?) the made-up rows of the spread rule's case table, and v3
SPREAD_CASES = [
    ("6 54.0 (52.5-55.5)", play(CLEAR, MID, 0.54, likely=(0.525, 0.555)), True, True),
    ("7 an edge on the range", play(CLEAR, MID, 0.54, likely=(0.53, 0.55)), True, True),
    ("8 53.0 (51.5-54.5)", play(CLEAR, MID, 0.53, likely=(0.515, 0.545)), True, False),
    ("9 a first play", play(CLEAR, MID, 0.54, 1000, likely=(0.525, 0.555)), True, False),
    (
        "v3 55.8 (52.4-59.2), bars clear",
        play(bar(0.57, 0.555, 0.585), bar(0.44, 0.425, 0.455), 0.558, likely=(0.524, 0.592)),
        False,
        True,
    ),
    (
        "v2 67.1 (64.8-69.5)",
        play(bar(0.67, 0.655, 0.685), bar(0.328, 0.313, 0.343), 0.671, likely=(0.648, 0.695)),
        False,
        False,
    ),
    ("an old report with no range", play(CLEAR, MID, 0.54), True, False),
]


@pytest.mark.parametrize(
    ("name", "report", "fair", "borderline"), SPREAD_CASES, ids=[c[0] for c in SPREAD_CASES]
)
def test_a_likely_range_on_a_band_edge_makes_a_play_borderline(name, report, fair, borderline):
    assert is_fair(report) is fair
    assert is_borderline(report) is borderline
    assert is_borderline_range(report) is borderline  # the bars alone say nothing here


@pytest.mark.parametrize(("name", "report", "expected"), CASES, ids=[c[0] for c in CASES])
def test_a_play_is_borderline_when_another_playtest_could_flip_its_verdict(name, report, expected):
    assert is_borderline(report) is expected


def test_a_range_edge_on_the_band_edge_counts_despite_float_noise():
    assert is_borderline_bar(play(bar(0.465, 0.45 + 1e-12, 0.48), MID), "normal")
    assert not is_borderline_bar(play(bar(0.465, 0.4501, 0.48), MID), "normal")


def test_each_bar_is_judged_by_its_own_range():
    report = play(MID, bar(0.462, 0.447, 0.478))
    assert [is_borderline_bar(report, a) for a in ("normal", "swapped")] == [False, True]


def test_the_label_needs_4000_rounds_per_side():
    assert playtest_stage.BORDERLINE_ROUNDS == 4000
    near = bar(0.462, 0.447, 0.478)
    assert not is_borderline_bar(play(MID, near, rounds=3999), "swapped")
    assert is_borderline_bar(play(MID, near, rounds=4000), "swapped")


def test_the_label_changes_no_decision():
    report = play(MID, bar(0.462, 0.447, 0.478))
    assert is_fair(report) and goal_is_met(0, report) and goal_misses(0, report) == 0
    unfair = play(MID, bar(0.449, 0.434, 0.465))
    assert not is_fair(unfair) and goal_misses(0, unfair) == 1


# the rule 12 message


def test_a_failing_borderline_play_says_but_borderline():
    out = outcome_from_rules([], play(MID, bar(0.449, 0.434, 0.465)))
    assert out.borderline and out.failing_ids == [12] and out.next_round == 1
    assert "the bots find it unfair, but borderline: team A wins 44.9% with sides swapped" in (
        out.message
    )


def test_a_clearly_unfair_play_keeps_its_message():
    out = outcome_from_rules([], play(bar(0.43, 0.415, 0.445), MID))
    assert not out.borderline and "the bots find it unfair: team A wins 43.0%" in out.message
    assert "borderline" not in out.message


def test_a_far_play_is_not_borderline():
    out = outcome_from_rules([], play(bar(0.34, 0.325, 0.355), bar(0.3, 0.285, 0.315)))
    assert not out.borderline and "far from fair" in out.message


def test_a_met_goal_has_no_borderline_message():
    out = outcome_from_rules([], play(MID, bar(0.462, 0.447, 0.478)))
    assert out.goal_met and not out.borderline and "borderline" not in out.message


# the card


def result_with(report: dict[str, Any]) -> PlaytestResult:
    base = run(mirrored(), rounds=2, seed=0, workers=1)

    def side(old, new):
        lo, hi = new["a_win_ci95"] or (None, None)
        return dataclasses.replace(
            old, a_win_rate=new["a_win_rate"], a_win_ci95=None if lo is None else (lo, hi)
        )

    likely = report.get("spawn_a_likely")
    return dataclasses.replace(
        base,
        rounds=report["rounds"],
        normal=side(base.normal, report["normal"]),
        swapped=side(base.swapped, report["swapped"]),
        spawn_a_win_rate=report["spawn_a_win_rate"],
        spawn_a_likely=tuple(likely) if likely else None,
    )


def a_card(report: dict[str, Any]) -> dict[str, Any]:
    layout = Layout.model_validate(mirrored_json())
    rules = [RuleResult(12, "Bots say fair", "must", True, 0, 0, "", "")]
    option = Option(1, 0, [], layout, 1.0, 0, result_with(report), rules)
    return card(1, option, layout, [12])


def mirrored_json() -> dict[str, Any]:
    return mirrored().model_dump(mode="json")


def test_a_fair_borderline_card_marks_its_bar_and_itself():
    out = a_card(play(MID, bar(0.462, 0.447, 0.478)))
    assert out["fixes"] == [12] and out["borderline"] is True
    assert out["normal"]["borderline"] is False and out["swapped"]["borderline"] is True


def test_a_clear_card_is_not_borderline():
    out = a_card(play(MID, bar(0.5, 0.485, 0.515)))
    assert out["borderline"] is False
    assert out["normal"]["borderline"] is out["swapped"]["borderline"] is False


def test_a_short_play_card_is_not_borderline():
    assert a_card(play(MID, bar(0.462, 0.447, 0.478), rounds=1000))["borderline"] is False


def test_the_short_line_marks_rule_12_borderline_too():
    near = outcome_from_rules([], play(MID, bar(0.449, 0.434, 0.465)))
    assert near.summary.startswith("The map misses the goal: rule 12 (borderline) still fails.")
    far = outcome_from_rules([], play(bar(0.43, 0.415, 0.445), MID))
    assert far.summary.startswith("The map misses the goal: rule 12 still fails.")


# the openings cards


def a_fence_card(report: dict[str, Any]) -> dict[str, Any]:
    layout = Layout.model_validate(mirrored_json())
    return fences._card("fence_1", "label", 1.0, [], layout, layout, report, [12], "why")


def test_an_openings_card_sends_borderline_for_the_card_and_each_side():
    out = a_fence_card(play(MID, bar(0.462, 0.447, 0.478)))
    assert out["borderline"] is True
    assert (out["normal"]["borderline"], out["swapped"]["borderline"]) == (False, True)
    assert out["fixes"] == [12]


def test_an_openings_card_of_a_clear_play_is_not_borderline():
    out = a_fence_card(play(MID, bar(0.5, 0.485, 0.515)))
    assert out["borderline"] is False
    assert out["normal"]["borderline"] is out["swapped"]["borderline"] is False


def test_a_play_unfair_under_a_borderline_range_says_but_borderline():
    v3 = play(bar(0.57, 0.555, 0.585), bar(0.44, 0.425, 0.455), 0.558, likely=(0.524, 0.592))
    out = outcome_from_rules([], v3)
    assert out.borderline and out.failing_ids == [12]
    assert "the bots find it unfair, but borderline: leans A, 55.8%" in out.message


def test_a_borderline_fair_card_still_fixes_12_and_sends_its_range():
    out = a_card(play(CLEAR, MID, 0.54, likely=(0.525, 0.555)))
    assert out["fixes"] == [12] and out["borderline"] is True
    assert out["spawn_a_likely"] == [0.525, 0.555]
    assert out["normal"]["borderline"] is out["swapped"]["borderline"] is False
    sent = FixOption.model_validate(out | {"actions": [{"action": "move_objective"}]})
    assert sent.spawn_a_likely == (0.525, 0.555)


def test_an_openings_card_sends_the_range_too():
    out = a_fence_card(play(CLEAR, MID, 0.54, likely=(0.525, 0.555)))
    assert out["borderline"] is True and out["spawn_a_likely"] == [0.525, 0.555]
