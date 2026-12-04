"""A card that fixes no rule says what it improves: the decision's case table, and round 1 of the
whiteboard walkthrough through `card()`."""

import json
from pathlib import Path

import pytest

from app.bots.playtest import KillZones, PlaytestResult, SideResult, wilson
from app.fixes.actions import parse_actions
from app.fixes.card_text import LATER, NOTHING, improves
from app.fixes.cards import card
from app.fixes.rank import Option
from app.layout import Layout
from app.rules.base import RuleResult

WALKTHROUGH = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "walkthrough-round1.layout.json").read_text())
)  # the walkthrough's map before round 1: spawn B at (64.6, 15.4)
KINDS = {4: "suggest", 6: "suggest", 7: "suggest", 8: "suggest", 11: "suggest"}


def rule(i: int, value: float | None, threshold: float, passed: bool = False) -> RuleResult:
    return RuleResult(i, f"rule {i}", KINDS.get(i, "must"), passed, value, threshold, "", "")


def play(normal: float | None, swapped: float | None, pooled: float | None) -> dict:
    side = lambda r: {"a_win_rate": r, "a_win_ci95": None}  # noqa: E731
    return {"normal": side(normal), "swapped": side(swapped), "spawn_a_win_rate": pooled}


# The walkthrough's round 1: today as the question sent it.
TODAY = play(0.6766, 0.3323, 0.6721)
FAIR = "fair is 45-55%"

# (case, rules now, rules after, today, after, failing now, text): the decision's table
CASES = [
    (
        "rule 12 over both, and suggestion 11 passes after",
        [rule(11, 23.5, 10)],
        [rule(11, 8.2, 10, passed=True)],
        TODAY,
        play(0.6291, 0.3782, 0.6254),
        [12],
        f"Closer to fair (rule 12): over both arrangements A wins 67.2% → 62.5%, {FAIR}. "
        "Fixes suggestion 11 (Similar timing to X): timing gap 23.5% → 8.2%, limit 10%.",
    ),
    (
        "rule 12 by less than 3 points: nothing",
        [],
        [],
        TODAY,
        play(0.665, 0.347, 0.659),
        [12],
        NOTHING,
    ),
    (
        "pooled in the band: the arrangement furthest from even",
        [],
        [],
        play(0.70, 0.68, 0.51),
        play(0.64, 0.66, 0.49),
        [12],
        f"Closer to fair (rule 12): as laid out, team A wins 70.0% → 64.0%, {FAIR}.",
    ),
    (
        "over both into the band, across to B",
        [],
        [],
        play(0.60, 0.42, 0.59),
        play(0.50, 0.53, 0.485),
        [12],
        f"Closer to fair (rule 12): over both arrangements A wins 59.0% → B wins 51.5%, {FAIR}.",
    ),
    (
        "a shorter sight line that still fails",
        [rule(8, 80.0, 60)],
        [rule(8, 65.0, 60)],
        None,
        None,
        [],
        "Improves rule 8 (No extreme sightlines, suggestion): longest sight line 80 m → 65 m, "
        "limit 60 m.",
    ),
    (
        "rule 3 the same as shown",
        [rule(3, 3.81, 5)],
        [rule(3, 3.79, 5)],
        None,
        None,
        [3],
        NOTHING,
    ),
    (
        "rule 3 longer: higher is better",
        [rule(3, 3.8, 5)],
        [rule(3, 4.4, 5)],
        None,
        None,
        [3],
        "Improves rule 3 (No spawn camping): 3.8 s → 4.4 s to a spot that sees a spawn, needs 5 s.",
    ),
    (
        "rule 5: one spawn of two stops seeing X",
        [rule(5, 2, 0)],
        [rule(5, 1, 0)],
        None,
        None,
        [5],
        "Improves rule 5 (X not visible from a spawn): 2 → 1 spawns see X.",
    ),
    (
        "rule 1 shorter is worse: nothing",
        [rule(1, 31, 40)],
        [rule(1, 29, 40)],
        None,
        None,
        [1],
        NOTHING,
    ),
    (
        "rules 2 and 10 have no number to improve",
        [rule(2, 1, 0), rule(10, 300, 100)],
        [rule(2, 1, 0), rule(10, 120, 100)],
        None,
        None,
        [2, 10],
        NOTHING,
    ),
    (
        "musts first, then rule 12, then suggestions",
        [rule(11, 30, 10), rule(9, 3, 0)],
        [rule(11, 20, 10), rule(9, 2, 0)],
        TODAY,
        play(0.6291, 0.3782, 0.6254),
        [9, 12],
        "Improves rule 9 (Passages wide enough): 3 → 2 narrow gaps. "
        f"Closer to fair (rule 12): over both arrangements A wins 67.2% → 62.5%, {FAIR}. "
        "Improves rule 11 (Similar timing to X, suggestion): timing gap 30% → 20%, limit 10%.",
    ),
    (
        "a value missing after says nothing",
        [rule(7, 30, 20)],
        [rule(7, None, 20)],
        None,
        None,
        [],
        NOTHING,
    ),
]


@pytest.mark.parametrize(("case", "now", "after", "today", "played", "failing", "text"), CASES)
def test_each_case_of_the_decision_table(case, now, after, today, played, failing, text):
    assert improves(now, after, today, played, failing) == text, case


def test_a_share_of_zero_is_the_most_unfair_arrangement_not_an_even_one():
    text = improves([], [], play(0.0, 0.70, 0.49), play(0.05, 0.60, 0.50), [12])
    assert text == f"Closer to fair (rule 12): as laid out, team A wins 0.0% → 5.0%, {FAIR}."


def test_a_round_before_the_last_says_later_rounds_can_do_the_rest():
    text = improves([rule(3, 3.8, 5)], [rule(3, 4.4, 5)], None, None, [3], more_rounds=True)
    assert text.endswith(f"needs 5 s. {LATER}")
    assert improves([], [], None, None, [], more_rounds=True) == NOTHING


def side(spawn: str, a_wins: int, b_wins: int) -> SideResult:
    n = a_wins + b_wins
    return SideResult(
        spawn, n, a_wins, b_wins, 0, a_wins / n, wilson(a_wins, n), 10, 0.25, 5.0, n, 30.0, {}
    )


def test_the_walkthrough_round_1_card_says_what_it_improves():
    """Round 1 offered "Move spawn B 2.6 m left and 3.6 m down": it fixed no rule, took team A
    from 67.2% to 62.5% over both arrangements and passed rule 11. The re-test's counts are
    derived from its shares (62.9% as laid out, 37.8% swapped, 4000 rounds a side)."""
    normal, swapped = side("spawn_a", 2516, 1484), side("spawn_b", 1513, 2487)
    pooled = (2516 + 2487) / 8000  # spawn A's side's wins over both, as `merge` pools them
    played = PlaytestResult(
        1, 4000, normal, swapped, pooled, wilson(5003, 8000), 0.2317, 5.0, 30.0,
        KillZones(4.0, 1, 1, [[0]]),
    )  # fmt: skip
    actions = parse_actions(1, [{"action": "move_spawn", "spawn": "b", "to": [62.0, 19.0]}])
    after = [rule(11, 8.2, 10, passed=True)]
    option = Option(0, 0, actions, WALKTHROUGH, 2.11, 0, played, after)
    shown = card(1, option, WALKTHROUGH, [12], [rule(11, 23.5, 10)], TODAY, more_rounds=True)
    assert (shown["fixes"], shown["breaks"]) == ([], [])
    assert shown["label"] == "Move spawn B 2.6 m left and 3.6 m down"
    assert shown["spawn_a_win_rate"] == pooled
    assert shown["reason"] == (
        f"Closer to fair (rule 12): over both arrangements A wins 67.2% → 62.5%, {FAIR}. "
        "Fixes suggestion 11 (Similar timing to X): timing gap 23.5% → 8.2%, limit 10%. "
        "Later rounds can do the rest."
    )
