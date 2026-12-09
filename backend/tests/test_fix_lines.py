"""The lines a fix card draws (rules 2, 5, 8 and 11) and today's numbers, on hand-built maps."""

import math
from typing import Any

import pytest

from app.agent.fix_contract import fix_round_ask, openings_ask
from app.fixes.lines import lanes, today, with_lines
from app.layout import Layout
from app.rules.base import check

A, B = (5.0, 15.0), (35.0, 15.0)
SPLIT = ((20, 5), (20, 20))  # between the spawns: they can't see each other
SHELF = ((8, 20), (32, 20))  # between the spawns and X below it


def make(walls=(), a=A, b=B, x=(20.0, 25.0)) -> dict[str, Any]:
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [40.0, 30.0],
            "walls": [{"a": list(p), "b": list(q)} for p, q in walls],
            "covers": [],
            "markers": {"spawn_a": list(a), "spawn_b": list(b), "objective": list(x)},
        }
    ).model_dump(mode="json")


def checked(layout: dict[str, Any]) -> dict[str, Any]:
    return {"rules": [r.to_dict() for r in check(Layout.model_validate(layout))]}


def card(option_id: str, after: dict[str, Any]) -> dict[str, Any]:
    return {"id": option_id, "after": after}


def failing(layout: dict[str, Any]) -> set[int]:
    return {r["id"] for r in checked(layout)["rules"] if not r["passed"]}


def test_the_maps_fail_and_pass_as_the_cases_need():
    assert {2, 5} <= failing(make())
    assert 2 not in failing(make([SPLIT])) and 5 in failing(make([SPLIT]))
    assert not {2, 5} & failing(make([SPLIT, SHELF]))
    assert 11 in failing(make(x=(10.0, 25.0))) and 11 not in failing(make())


def test_rule_2_is_the_line_between_the_spawns_for_the_cards_that_block_it():
    now = make()
    got = lanes(now, checked(now), [card("wall", make([SPLIT])), card("none", now)])
    assert {"rule": 2, "kind": "sight", "points": [list(A), list(B)], "options": ["wall"]} in got
    assert all(lane["options"] != ["none"] for lane in got)


def test_rule_5_is_a_line_from_each_spawn_that_sees_x():
    now = make()
    found = lanes(now, checked(now), [card("both", make([SPLIT, SHELF]))])
    got = [x for x in found if x["rule"] == 5]
    assert [x["points"] for x in got] == [[list(A), [20.0, 25.0]], [list(B), [20.0, 25.0]]]
    assert all(x["kind"] == "sight" and x["options"] == ["both"] for x in got)


def test_rule_5_draws_the_line_of_the_one_spawn_a_card_hides_x_from():
    now = make()  # both spawns see X
    left = make([((8, 20), (16, 20))])  # hides X from A only: rule 5 still fails
    assert 5 in failing(left)
    found = lanes(now, checked(now), [card("left", left), card("both", make([SPLIT, SHELF]))])
    got = [(x["points"][0], x["options"]) for x in found if x["rule"] == 5]
    assert got == [(list(A), ["left", "both"]), (list(B), ["both"])]


def test_rule_8_is_the_long_line_of_the_check():
    now = make()
    rules = checked(now)
    rule8 = next(r for r in rules["rules"] if r["id"] == 8)
    rule8.update(passed=False, value=60.0, location=[[1.0, 2.0], [31.0, 2.0]])
    blocked = make([((10, 0), (10, 5))])
    got = [x for x in lanes(now, rules, [card("cut", blocked)]) if x["rule"] == 8]
    line = [[1.0, 2.0], [31.0, 2.0]]
    assert got == [{"rule": 8, "kind": "sight", "points": line, "options": ["cut"]}]


def test_rule_11_is_both_walks_to_x_kept_to_their_corners():
    now = make([SHELF], x=(10.0, 25.0))  # A walks round the shelf's left end, B the long way
    after = make([SHELF], x=(20.0, 25.0))
    walks = [
        x
        for x in lanes(now, checked(now), [card("move_x", after)])
        if x["rule"] == 11 and x["phase"] == "now"
    ]
    assert [w["kind"] for w in walks] == ["walk", "walk"]
    assert all(w["options"] == ["move_x"] and w["rule"] == 11 for w in walks)
    for walk, spawn in zip(walks, (A, B), strict=True):
        start, end = walk["points"][0], walk["points"][-1]
        assert math.dist(start, spawn) < 0.5 and math.dist(end, (10.0, 25.0)) < 0.5
        assert 3 <= len(walk["points"]) < 40  # turns round the shelf, not every grid cell


def test_each_walk_says_its_spawn_metres_and_seconds_and_the_card_gets_its_own_walks_after():
    now = make([SHELF], x=(10.0, 25.0))
    after = make([SHELF], x=(20.0, 25.0))
    found = lanes(now, checked(now), [card("move_x", after)])
    walks = [w for w in found if w["rule"] == 11]
    here = [w for w in walks if w["phase"] == "now"]
    later = [w for w in walks if w["phase"] == "after"]
    assert [w["spawn"] for w in here] == ["A", "B"] and [w["spawn"] for w in later] == ["A", "B"]
    assert all(w["options"] == ["move_x"] for w in later)
    rule = next(r for r in checked(now)["rules"] if r["id"] == 11)
    t_a, t_b = (w["time_s"] for w in here)
    assert abs(100 * abs(t_a - t_b) / max(t_a, t_b) - rule["value"]) < 1.0  # the rule's own gap
    assert all(abs(w["time_s"] - w["length_m"] / (here[0]["length_m"] / t_a)) < 0.2 for w in walks)
    assert math.dist(later[0]["points"][-1], (20.0, 25.0)) < 0.5  # ends at X on the changed map
    assert abs(later[0]["time_s"] - later[1]["time_s"]) < abs(t_a - t_b)  # the walks even out


def test_a_card_that_leaves_the_gap_alone_gets_no_walks():
    now = make([SHELF], x=(10.0, 25.0))
    assert not [w for w in lanes(now, checked(now), [card("same", now)]) if w["rule"] == 11]


def walks_of(found: list[dict[str, Any]], option_id: str, phase: str) -> list[dict[str, Any]]:
    return [
        w for w in found if w["rule"] == 11 and w["phase"] == phase and option_id in w["options"]
    ]


def test_a_card_that_narrows_the_gap_without_clearing_rule_11_gets_its_walks_both_ways():
    now = make([SHELF], x=(10.0, 25.0))  # the walks are 3.8 s apart
    closer = make([SHELF], x=(16.0, 25.0))  # 1.6 s apart: better, still failing
    assert 11 in failing(closer)
    found = lanes(now, checked(now), [card("closer", closer)])
    here, later = walks_of(found, "closer", "now"), walks_of(found, "closer", "after")
    assert [w["spawn"] for w in here] == ["A", "B"] and [w["spawn"] for w in later] == ["A", "B"]
    assert [w["time_s"] for w in later] == [3.4, 5.0] and not any(w["clears"] for w in later)
    assert math.dist(later[0]["points"][-1], (16.0, 25.0)) < 0.5


def test_a_card_that_widens_the_gap_gets_its_walks_too():
    now = make([SHELF], x=(10.0, 25.0))
    wider = make([SHELF], x=(5.0, 25.0))
    found = lanes(now, checked(now), [card("wider", wider)])
    here, later = walks_of(found, "wider", "now"), walks_of(found, "wider", "after")
    assert len(here) == 2 and len(later) == 2 and not any(w["clears"] for w in later)
    assert abs(later[0]["time_s"] - later[1]["time_s"]) > abs(here[0]["time_s"] - here[1]["time_s"])


def test_a_clearing_card_says_so_and_a_card_that_leaves_the_gap_alone_gets_no_walks():
    now = make([SHELF], x=(10.0, 25.0))
    cards = [card("clears", make([SHELF], x=(20.0, 25.0))), card("same", now)]
    found = lanes(now, checked(now), cards)
    assert all(w["clears"] for w in walks_of(found, "clears", "after"))
    assert not walks_of(found, "same", "now") + walks_of(found, "same", "after")


def gap(layout: dict[str, Any]) -> float:
    return next(r["value"] for r in checked(layout)["rules"] if r["id"] == 11)


def test_rule_11s_percentage_must_move_half_a_point_for_the_walks_to_show():
    now = make([SHELF], x=(18.0, 24.0))  # rule 11 reads 17.3%
    below = make([SHELF], x=(18.0, 23.0))  # both walks 0.1 s shorter, 17.7%: 0.4 points
    at = make([SHELF], x=(18.0, 22.5))  # 17.8%: 0.5 points
    assert (gap(now), gap(below), gap(at)) == (17.3, 17.7, 17.8)
    found = lanes(now, checked(now), [card("below", below), card("at", at)])
    assert not walks_of(found, "below", "now") + walks_of(found, "below", "after")
    assert len(walks_of(found, "at", "now")) == len(walks_of(found, "at", "after")) == 2


def test_both_walks_changing_while_the_percentage_stays_put_gets_no_walks():
    now = make([SHELF], x=(18.0, 25.0))
    other = make([SHELF], x=(18.0, 25.5))  # 3.8, 4.6 s now and 3.9, 4.7 s after: 17.2% to 17.1%
    assert gap(now) == 17.2 and gap(other) == 17.1
    assert not [w for w in lanes(now, checked(now), [card("other", other)]) if w["rule"] == 11]


def test_a_card_moves_the_timing_by_the_rules_own_percentage_not_by_the_seconds_shown():
    now = make([SHELF], x=(10.0, 25.0))  # walks 2.4 s and 6.2 s: 61.3%
    after = make([SHELF], x=(9.0, 28.0))  # walks 2.9 s and 6.7 s: 56.5%
    found = lanes(now, checked(now), [card("moves", after)])
    here, later = walks_of(found, "moves", "now"), walks_of(found, "moves", "after")
    assert [w["gap_pct"] for w in here] == [61.3, 61.3]
    assert [w["gap_pct"] for w in later] == [56.5, 56.5] and not any(w["clears"] for w in later)
    assert {w["limit_pct"] for w in here + later} == {10.0}


def test_a_card_that_flips_the_nearer_spawn_within_half_a_point_gets_its_walks():
    now = make([SHELF], x=(10.0, 25.0))  # A is nearer, 61.3%
    mirrored = make([SHELF], x=(30.6, 25.0))  # B is nearer, 61.6%
    assert (gap(now), gap(mirrored)) == (61.3, 61.6)
    found = lanes(now, checked(now), [card("flip", mirrored)])
    assert len(walks_of(found, "flip", "now")) == len(walks_of(found, "flip", "after")) == 2


def test_the_walks_after_go_only_to_the_card_that_clears_rule_11():
    now = make([SHELF], x=(10.0, 25.0))
    clears, stays = make([SHELF], x=(20.0, 25.0)), now
    assert 11 not in failing(clears) and 11 in failing(stays)
    found = lanes(now, checked(now), [card("clears", clears), card("stays", stays)])
    later = [w for w in found if w["rule"] == 11 and w["phase"] == "after"]
    assert [w["spawn"] for w in later] == ["A", "B"]
    assert all(w["options"] == ["clears"] for w in later)
    assert not any("stays" in w["options"] for w in found if w["rule"] == 11)


def test_no_line_for_a_rule_that_passes_cannot_be_measured_or_no_card_clears():
    open_map = make()
    assert lanes(open_map, checked(open_map), []) == []
    assert lanes(open_map, checked(open_map), [card("same", open_map)]) == []
    hidden = make([SPLIT, SHELF])
    assert lanes(hidden, checked(hidden), [card("open", open_map)]) == []
    rules = checked(open_map)
    for rule in rules["rules"]:  # as when a marker sits in a wall: nothing measured
        rule["value"] = None
    assert lanes(open_map, rules, [card("w", make([SPLIT, SHELF]))]) == []


PLAYTEST = {
    "normal": {"a_win_rate": 0.7, "a_win_ci95": [0.66, 0.74], "a_wins": 700},
    "swapped": {"a_win_rate": 0.32, "a_win_ci95": [0.28, 0.36], "kills": 9},
    "spawn_a_win_rate": 0.69,
    "kills_near_x": 0.31,
    "rounds": 1000,
}


def test_today_is_the_current_play_without_the_rest_of_the_report():
    assert today(PLAYTEST) == {
        "normal": {"a_win_rate": 0.7, "a_win_ci95": [0.66, 0.74]},
        "swapped": {"a_win_rate": 0.32, "a_win_ci95": [0.28, 0.36]},
        "spawn_a_win_rate": 0.69,
        "kills_near_x": 0.31,
    }


@pytest.fixture
def option() -> dict[str, Any]:
    side = {"a_win_rate": 0.5, "a_win_ci95": [0.46, 0.54]}
    return {
        "id": "option_1",
        "label": "Add a wall",
        "cost": 5.0,
        "actions": [{"action": "add_wall", "a": [20, 5], "b": [20, 20]}],
        "before": make(),
        "after": make([SPLIT]),
        "normal": side,
        "swapped": side,
        "kills_near_x": 0.2,
        "fixes": [2],
        "reason": "The wall hides the spawns from each other.",
    }


def test_the_fix_round_question_carries_the_lines_and_today(option):
    found = {"options": [option], "problem": None, "escalation": "Rule 2 fails.", "failing": [2]}
    ask = fix_round_ask(1, with_lines(found, make(), checked(make()), PLAYTEST))
    line = [[5.0, 15.0], [35.0, 15.0]]
    sight = {"rule": 2, "kind": "sight", "points": line, "options": ["option_1"]}
    walk_facts = {
        "spawn": None,
        "length_m": None,
        "time_s": None,
        "phase": None,
        "clears": None,
        "gap_pct": None,
        "limit_pct": None,
    }  # a walk's only
    assert {**sight, **walk_facts} in ask["lanes"]
    assert ask["today"]["spawn_a_win_rate"] == 0.69 and ask["today"]["kills_near_x"] == 0.31


def test_a_question_without_them_still_asks(option):
    found = {"options": [option], "problem": None, "escalation": "Rule 2 fails.", "failing": [2]}
    ask = fix_round_ask(1, found)  # an old checkpoint's round
    assert ask["lanes"] == [] and ask["today"] is None
    fences = openings_ask({"options": [option], "notes": [], "failing": [2]})
    assert fences["lanes"] == [] and fences["today"] is None


def test_a_real_failed_round_keeps_the_plain_question():
    found = {"options": [], "problem": "failed", "escalation": "Rule 2 fails.", "failing": [2]}
    ask = fix_round_ask(3, found)
    assert ask["question"] == "This round couldn't finish" and ask["sample"] is None


def test_the_lines_and_numbers_stay_out_of_the_cards(option):
    found = {"options": [option], "problem": None, "escalation": "", "failing": [2]}
    out = with_lines(found, make(), checked(make()), PLAYTEST)
    assert out["options"] == [option] and set(out) == {*found, "lanes", "today"}
