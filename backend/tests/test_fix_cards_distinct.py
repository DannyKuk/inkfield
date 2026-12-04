"""Options that change the same things by another amount and play the same make one card."""

import json
from dataclasses import replace
from itertools import permutations
from pathlib import Path

import pytest

from app.bots import run
from app.fixes import cards
from app.fixes.actions import apply_actions, parse_actions
from app.fixes.cards import distinct
from app.fixes.cost import change_cost
from app.fixes.rank import BotRound, Option
from app.layout import Layout
from app.rules.base import RuleResult

# The whiteboard sample before its round 3. Low cover 3 sits off the lanes: shrinks of it by close
# amounts play alike. (Low cover 2, the live run's, behind X: a flanker's second route passes it.)
WHITEBOARD = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "whiteboard-round-3.layout.json").read_text())
)
ROUNDS, SEED = 20, 1300


COVER = 3


def shrink(factor: float, index: int = COVER) -> list:
    return parse_actions(3, [{"action": "resize_cover", "index": index, "factor": factor}])


def move(by: tuple[float, float]) -> list:
    return parse_actions(3, [{"action": "move_cover", "index": COVER, "by": list(by)}])


def option(actions: list, cost: float = 3.0, failing: int = 0, playtest=None) -> Option:
    layout = apply_actions(WHITEBOARD, 3, actions)
    play = playtest or run(layout, ROUNDS, SEED, workers=1)
    return Option(0, 0, actions, layout, cost, failing, play, rules=[])


@pytest.fixture(scope="module")
def shrinks() -> list[Option]:
    return [option(shrink(f)) for f in (0.8, 0.82, 0.85)]


def test_each_shrink_amount_gives_its_own_layout(shrinks):
    covers = [o.layout.covers[COVER].points for o in shrinks]
    assert covers[0] != covers[1] != covers[2] != covers[0]
    assert [o.layout.covers[i] for o in shrinks for i in (0, 1, 2)] == [
        WHITEBOARD.covers[i] for _ in shrinks for i in (0, 1, 2)
    ]


def test_close_amounts_of_shrinking_cover_3_play_the_same(shrinks):
    assert shrinks[0].playtest == shrinks[1].playtest == shrinks[2].playtest


def test_d1_shrinks_that_play_the_same_make_one_card_the_first(shrinks):
    assert distinct(shrinks, [9]) == shrinks[:1]


def test_d1_a_round_3_re_test_of_close_shrinks_makes_one_card(shrinks):
    with BotRound(WHITEBOARD, 3, shrinks[0].playtest) as bots:
        for n, o in enumerate(shrinks):
            cost = change_cost(WHITEBOARD, o.actions)
            bots.options.append(replace(o, proposal=n, cost=cost, rules=None))
        bots.best = lambda: bots.options  # as before the near-duplicate merge
        bots.current_misses, bots.current_gap = 2, 50.0  # every re-test improves on this map
        again = bots.retest()
    assert [o.playtest.rounds for o in again] == [4000] * 3
    assert again[0].playtest == again[1].playtest == again[2].playtest
    play = again[0].playtest
    shown = [round(s * 100, 1) for s in (play.normal.a_win_rate, play.swapped.a_win_rate)]
    assert shown == [56.2, 42.8]
    assert [o.actions[0].factor for o in distinct(again, [9])] == [0.8]


def test_d2_a_different_play_keeps_its_card(shrinks):
    other = replace(shrinks[1], playtest=replace(shrinks[1].playtest, round_s=99.0))
    assert distinct([shrinks[0], other], [9]) == [shrinks[0], other]


def test_d3_another_action_on_the_same_cover_keeps_its_card(shrinks):
    moved = option(move((0.0, -0.4)), playtest=shrinks[0].playtest)
    assert distinct([shrinks[0], moved], [9]) == [shrinks[0], moved]


def test_d4_the_same_action_on_another_cover_keeps_its_card(shrinks):
    other = option(shrink(0.8, index=2), playtest=shrinks[0].playtest)
    assert distinct([shrinks[0], other], [9]) == [shrinks[0], other]


def test_d5_another_cost_or_failing_count_keeps_its_card(shrinks):
    dearer, failing = replace(shrinks[1], cost=4.0), replace(shrinks[2], failing=1)
    assert distinct([shrinks[0], dearer, failing], [9]) == [shrinks[0], dearer, failing]


def test_d6_a_card_that_fixes_other_rules_keeps_its_card(shrinks):
    rule_9 = RuleResult(9, "rule 9", "must", True, 0.0, 0.0, "", "")
    checked = replace(shrinks[1], rules=[rule_9])  # rule 9 holds after this one only
    assert distinct([shrinks[0], checked], [9]) == [shrinks[0], checked]


def _rules(*failing_after: int) -> list[RuleResult]:
    """Rules 7 and 8 (suggestions) pass today; the ones in `failing_after` fail after."""
    return [
        RuleResult(i, f"rule {i}", "suggest", i not in failing_after, 0.0, 0.0, "", "")
        for i in (7, 8)
    ]


TODAY = _rules()


def test_d7_a_shrink_that_breaks_a_suggestion_does_not_hide_the_one_that_does_not(shrinks):
    breaks_7 = replace(shrinks[0], rules=_rules(7))
    clean = replace(shrinks[1], rules=_rules())
    kept = distinct([breaks_7, clean], [9], TODAY)
    assert kept == [clean]
    assert cards.card(1, kept[0], WHITEBOARD, [9, 12], TODAY)["breaks"] == []


def test_d7_the_one_that_breaks_fewer_stays_in_either_order(shrinks):
    breaks_7, clean = replace(shrinks[0], rules=_rules(7)), replace(shrinks[1], rules=_rules())
    assert distinct([clean, breaks_7], [9], TODAY) == [clean]


def test_d7_equal_breaks_make_one_card_and_different_breaks_of_one_number_stay_apart(shrinks):
    a, b, c = (replace(shrinks[i], rules=_rules(*r)) for i, r in ((0, (7,)), (1, (7,)), (2, (8,))))
    assert distinct([a, b, c], [9], TODAY) == [a, c]


def broken_ids(option: Option) -> set[int]:
    return {r.id for r in option.rules if not r.passed}


def test_d7_twins_give_one_result_in_every_order(shrinks):
    a = replace(shrinks[0], rules=_rules(7))
    c = replace(shrinks[1], rules=_rules(8))
    o = replace(shrinks[2], rules=_rules())
    for order in permutations([a, c, o]):
        assert distinct(list(order), [9], TODAY) == [o], [x.actions[0].factor for x in order]
    twice_7 = replace(shrinks[2], rules=_rules(7))
    for order in permutations([a, c, twice_7]):
        kept = distinct(list(order), [9], TODAY)
        assert sorted(sorted(i for i in (7, 8) if i in broken_ids(x)) for x in kept) == [[7], [8]]
