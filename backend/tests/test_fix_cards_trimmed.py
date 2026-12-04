"""A card that only adds dearer changes to a cheaper card, and is no better, is dropped."""

import json
from pathlib import Path

from app.bots.playtest import KillZones, PlaytestResult, SideResult, wilson
from app.fixes.actions import parse_actions
from app.fixes.cards import trimmed
from app.fixes.rank import Option
from app.layout import Layout
from app.rules.base import RuleResult

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
SUGGEST = {4, 6, 7, 8, 11}
# The whiteboard map before the live round 4: rules 8, 9 and 11 fail, the play is fair.
LIVE_NOW = {i: i not in (8, 9, 11) for i in range(1, 12)}


def side(spawn: str, rate: float) -> SideResult:
    n = 4000
    wins = round(rate * n)
    return SideResult(
        spawn, n, wins, n - wins, 0, rate, wilson(wins, n), 10, 0.3, 5.0, n, 30.0, {"x": n}
    )


def play(normal: float, swapped: float) -> PlaytestResult:
    pooled = (normal + 1 - swapped) / 2
    return PlaytestResult(
        1, 4000, side("spawn_a", normal), side("spawn_b", swapped), pooled, None, 0.3, 5.0,
        30.0, KillZones(4.0, 1, 1, [[0]]),
    )  # fmt: skip


def gap_play(points: float) -> PlaytestResult:
    """Team A wins 50% + `points` as laid out and with the sides swapped: the gap is `points`."""
    return play(0.5 + points / 100, 0.5 - points / 100)


def results(passed: dict[int, bool]) -> list[RuleResult]:
    return [
        RuleResult(i, f"rule {i}", "suggest" if i in SUGGEST else "must", ok, 0.0, 0.0, "", "")
        for i, ok in passed.items()
    ]


def option(
    round_no: int, actions: list[dict], cost: float, playtest: PlaytestResult, after: dict
) -> Option:
    rules = results(after)
    failing = sum(r.kind == "must" and not r.passed for r in rules)
    return Option(0, 0, parse_actions(round_no, actions), PAPER, cost, failing, playtest, rules)


REMOVE_2 = {"action": "remove_cover", "index": 2}
GAP_12 = {"action": "open_gap", "index": 12, "at_m": 1.5, "width_m": 2.0}
WALL = {"action": "add_wall", "a": [10.0, 10.0], "b": [10.0, 16.0]}
FIXED_9 = {**LIVE_NOW, 9: True}


def live(gap_a: float = 2.8, gap_b: float = 0.9, b_after: dict | None = None):
    """Live round 4's two cards; the gaps are given, unless the live numbers are used."""
    a = option(4, [REMOVE_2], 5.0, gap_play(gap_a), FIXED_9)
    b = option(4, [GAP_12, REMOVE_2], 10.0, gap_play(gap_b), b_after or FIXED_9)
    return a, b


def test_1_the_live_round_4_card_that_adds_a_wall_cut_is_dropped():
    a = option(4, [REMOVE_2], 5.0, play(0.47234, 0.52579), FIXED_9)
    b = option(4, [GAP_12, REMOVE_2], 10.0, play(0.49211, 0.50939), FIXED_9)
    assert round(a.gap, 1) == 2.8 and round(b.gap, 1) == 0.9
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a]


def test_2_a_clearly_fairer_card_or_one_that_fixes_more_stays():
    a, b = live(gap_a=4.5)
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a, b]
    now = {**LIVE_NOW, 3: False}
    a = option(4, [REMOVE_2], 5.0, gap_play(2.8), {**FIXED_9, 3: False})
    b = option(4, [GAP_12, REMOVE_2], 10.0, gap_play(0.9), FIXED_9 | {3: True})
    assert trimmed([a, b], results(now), [3, 9]) == [a, b]


def test_exactly_3_points_fairer_is_clearly_fairer():
    a, b = live(gap_a=3.9, gap_b=0.9)
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a, b]


def test_3_a_card_that_breaks_less_stays():
    a = option(4, [REMOVE_2], 5.0, gap_play(2.8), {**FIXED_9, 7: False})
    _, b = live()
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a, b]


def test_4_a_card_that_breaks_more_and_is_slightly_fairer_is_dropped():
    a, b = live(gap_a=2.8, gap_b=0.8, b_after={**FIXED_9, 7: False})
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a]


def test_a_suggest_rule_only_the_dearer_card_fixes_keeps_it():
    a, b = live(b_after={**FIXED_9, 11: True})
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a, b]


SPAWN_B = {"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}  # 6 m right on the paper
SPAWN_A = {"action": "move_spawn", "spawn": "a", "to": [18.1, 27.9]}  # 2 m down


def test_5_a_spawn_move_within_1_5_m_counts_as_the_same_change():
    now = {2: False, 5: False}
    a = option(1, [SPAWN_B], 2.5, gap_play(3.0), {2: True, 5: True})
    near = {**SPAWN_B, "to": [51.7, 17.7]}  # 1.4 m from A's spot
    b = option(1, [near, SPAWN_A], 3.77, gap_play(2.0), {2: True, 5: True})
    assert trimmed([a, b], results(now), [2, 5]) == [a]
    far = {**SPAWN_B, "to": [50.7, 18.7]}  # 2 m from A's spot
    b = option(1, [far, SPAWN_A], 3.5, gap_play(2.0), {2: True, 5: True})
    assert trimmed([a, b], results(now), [2, 5]) == [a, b]


def test_6_another_cover_or_another_kind_of_change_is_not_contained():
    a = option(4, [REMOVE_2], 5.0, gap_play(2.8), FIXED_9)
    b = option(4, [{"action": "remove_cover", "index": 3}, GAP_12], 10.0, gap_play(2.0), FIXED_9)
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a, b]
    shorten = {"action": "shorten_wall", "index": 12, "end": "a", "by_m": 2.0}
    a = option(4, [shorten], 5.0, gap_play(2.8), FIXED_9)
    cut = {"action": "open_gap", "index": 12, "at_m": 1.0, "width_m": 2.0}
    b = option(4, [cut, REMOVE_2], 10.0, gap_play(2.0), FIXED_9)
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a, b]


def test_7_cards_with_as_many_changes_never_contain_each_other():
    shrink = lambda f: {"action": "resize_cover", "index": 1, "factor": f}  # noqa: E731
    a = option(3, [shrink(0.7)], 3.0, gap_play(2.8), FIXED_9)
    b = option(3, [shrink(0.5)], 3.5, gap_play(2.0), FIXED_9)
    assert trimmed([a, b], results(LIVE_NOW), [9]) == [a, b]


def test_8_a_card_that_fixes_12_or_has_fewer_misses_stays():
    now = results(LIVE_NOW)
    a = option(4, [REMOVE_2], 5.0, gap_play(7.0), FIXED_9)
    b = option(4, [REMOVE_2, GAP_12], 10.0, gap_play(4.0), FIXED_9)
    assert trimmed([a, b], now, [9, 12]) == [a, b]
    a = option(4, [REMOVE_2], 5.0, gap_play(16.0), FIXED_9)
    b = option(4, [REMOVE_2, GAP_12], 10.0, gap_play(14.0), FIXED_9)
    assert a.misses == 2 and b.misses == 1
    assert trimmed([a, b], now, [9, 12]) == [a, b]


def chain(gap_c: float) -> list[Option]:
    a = option(4, [REMOVE_2], 5.0, gap_play(3.0), FIXED_9)
    b = option(4, [REMOVE_2, GAP_12], 10.0, gap_play(1.5), FIXED_9)
    c = option(4, [WALL, GAP_12, REMOVE_2], 15.0, gap_play(gap_c), FIXED_9)
    return [a, b, c]


def test_9_in_a_chain_the_dearest_is_compared_with_the_kept_card():
    a, _, c = cards = chain(0.0)
    assert trimmed(cards, results(LIVE_NOW), [9]) == [a, c]
    a, _, _ = cards = chain(1.0)
    assert trimmed(cards, results(LIVE_NOW), [9]) == [a]


def test_10_the_card_ranked_first_is_dropped_and_the_order_kept():
    a = option(4, [REMOVE_2], 5.0, gap_play(5.0), FIXED_9)
    b = option(4, [GAP_12, REMOVE_2], 10.0, gap_play(3.5), FIXED_9)
    c = option(4, [WALL], 20.0, gap_play(1.0), FIXED_9)
    assert trimmed([b, c, a], results(LIVE_NOW), [9]) == [c, a]


def test_the_cheapest_card_always_stays():
    cards = chain(1.0)
    assert trimmed(cards[::-1], results(LIVE_NOW), [9]) == [cards[0]]
    assert trimmed([], results(LIVE_NOW), [9]) == []
