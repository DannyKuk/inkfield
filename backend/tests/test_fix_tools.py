import json
from pathlib import Path

import pytest

from app.fixes.tools import MAX_CALLS, FixTools
from app.layout import Layout
from app.rules.sight import Sight

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
MOVE_B = {"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}


@pytest.fixture(scope="module")
def tools() -> FixTools:
    return FixTools(PAPER, 1, max_calls=1000)


def test_three_tools_with_descriptions():
    langchain_tools = FixTools(PAPER, 1).tools
    assert [t.name for t in langchain_tools] == ["rule_check", "line_of_sight", "walking_distance"]
    assert all(t.description for t in langchain_tools)
    assert "move_spawn" in langchain_tools[0].description


def test_cap_is_in_config():
    assert MAX_CALLS == 5
    assert FixTools(PAPER, 1).max_calls == MAX_CALLS


def test_rule_check_reports_what_a_move_fixes(tools):
    out = json.loads(tools.rule_check([MOVE_B]))
    assert {1, 2, 3, 5, 9} <= set(out["failing_now"])
    assert {2, 5} <= set(out["fixed"])
    assert out["broken"] == []
    assert set(out["failing_after"]) == set(out["failing_now"]) - set(out["fixed"])
    entry = next(r for r in out["rules"] if r["id"] == 2)
    assert entry["passed"] is True
    assert set(entry) == {"id", "name", "kind", "passed", "value", "was", "threshold", "unit"}


def test_tools_do_not_change_the_layout(tools):
    before = PAPER.model_dump()
    tools.rule_check([MOVE_B])
    tools.line_of_sight([5, 5], [20, 20])
    tools.walking_distance([5, 5], [20, 20])
    assert PAPER.model_dump() == before
    assert tools.layout is PAPER


@pytest.mark.parametrize(
    "actions, text",
    [
        ([], "1 to 3 actions"),
        ("move B", "1 to 3 actions"),
        ([{"action": "teleport"}], "unknown action"),
        ([{"action": "move_objective", "to": [45, 30]}], "round 2"),
        ([{"action": "move_spawn", "spawn": "b", "to": [500, 18]}], "refused"),
        ([{"action": "move_spawn", "spawn": "c", "to": [5, 5]}], "refused"),
    ],
)
def test_rule_check_bad_input_is_a_short_refusal(tools, actions, text):
    out = tools.rule_check(actions)
    assert out.startswith("refused: ") and text in out and len(out) < 200


@pytest.mark.parametrize(
    "a, b",
    [
        ([1], [2, 2]),
        ("x", [2, 2]),
        ([True, 1], [2, 2]),
        ([float("nan"), 1], [2, 2]),
        ([1, 2, 3], [2, 2]),
        ([-1, 5], [2, 2]),
        ([5, 5], [81, 5]),
        ([5, 5], [5, 61]),
    ],
)
def test_bad_points_give_a_short_error(tools, a, b):
    for call in (tools.line_of_sight, tools.walking_distance):
        out = call(a, b)
        assert out.startswith("error: ") and len(out) < 100


def test_line_of_sight(tools):
    spawn_a, spawn_b = PAPER.markers.spawn_a, PAPER.markers.spawn_b
    assert json.loads(tools.line_of_sight(list(spawn_a), list(spawn_a))) == {"visible": True}
    answers = {
        json.loads(tools.line_of_sight(list(spawn_a), list(p)))["visible"]
        for p in ([75.0, 55.0], [2.0, 55.0], [75.0, 5.0], list(spawn_b))
    }
    assert answers == {True, False}  # the sketch has sight blockers


def test_line_of_sight_matches_the_rules_engine(tools):
    sight = Sight.from_layout(PAPER)
    for p in ([30.0, 30.0], [60.0, 10.0], [10.0, 50.0]):
        seen = json.loads(tools.line_of_sight([20.0, 20.0], p))["visible"]
        assert seen == sight.visible((20.0, 20.0), (p[0], p[1]))


def test_walking_distance_is_at_least_the_straight_line(tools):
    spawn_a, objective = PAPER.markers.spawn_a, PAPER.markers.objective
    out = json.loads(tools.walking_distance(list(spawn_a), list(objective)))
    straight = ((spawn_a[0] - objective[0]) ** 2 + (spawn_a[1] - objective[1]) ** 2) ** 0.5
    assert out["reachable"] is True and out["walk_m"] >= straight - 1
    back = json.loads(tools.walking_distance(list(objective), list(spawn_a)))
    assert back["walk_m"] == pytest.approx(out["walk_m"], abs=0.5)


def test_points_buried_in_cover_are_an_error():
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [40, 30],
            "walls": [],
            "covers": [{"points": [[10, 5], [30, 5], [30, 25], [10, 25]], "height": "full"}],
            "markers": {"spawn_a": [4, 15], "spawn_b": [36, 15], "objective": [20, 28]},
        }
    )
    big = FixTools(layout, 1)
    assert big.walking_distance([20, 15], [4, 15]).startswith("error: a is inside")
    assert big.line_of_sight([4, 15], [20, 15]).startswith("error: b sits inside")
    assert json.loads(big.line_of_sight([4, 15], [36, 15])) == {"visible": False}
    assert json.loads(big.walking_distance([4, 15], [36, 15]))["reachable"] is True


def test_cap_stops_every_tool_and_counts_errors():
    capped = FixTools(PAPER, 1, max_calls=3)
    assert capped.line_of_sight([5, 5], [6, 6]).startswith("{")
    assert capped.walking_distance([5], [6, 6]).startswith("error: a must")  # counts
    capped.rule_check([])  # counts
    assert capped.calls == 3
    for out in (
        capped.line_of_sight([5, 5], [6, 6]),
        capped.walking_distance([5, 5], [6, 6]),
        capped.rule_check([MOVE_B]),
    ):
        assert "no more tool calls" in out
    assert capped.calls == 3


def test_through_the_langchain_interface():
    capped = FixTools(PAPER, 1, max_calls=2)
    rule_check, sight, _ = capped.tools
    assert json.loads(sight.invoke({"a": [5, 5], "b": [6, 6]}))["visible"] in (True, False)
    # wrong shapes become a short string, not an exception, and still use a call
    assert rule_check.invoke({"actions": "nonsense"}).startswith("error: ")
    assert "no more tool calls" in sight.invoke({"a": [5, 5], "b": [6, 6]})
    assert capped.calls == 2
    assert "no more tool calls" in rule_check.invoke({})
