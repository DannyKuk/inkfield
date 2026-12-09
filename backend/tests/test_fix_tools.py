import json
from pathlib import Path

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from app.fixes.actions import ActionRefused, parse_actions
from app.fixes.tools import _MAX_TEXT as MAX_TEXT
from app.fixes.tools import MAX_CALLS, FixTools, _rule_entry
from app.fixes.validate import validate
from app.layout import Layout
from app.rules.sight import Sight
from tests.test_rules_duel import DUEL_SAYS, rule8, sample

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
MOVE_B = {"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}
HUGE = 10**400


def js(*actions: object) -> str:
    return json.dumps(list(actions))


@pytest.fixture(scope="module")
def tools() -> FixTools:
    return FixTools(PAPER, 1, max_calls=10_000)


def test_three_tools_with_descriptions():
    langchain_tools = FixTools(PAPER, 1).tools
    assert [t.name for t in langchain_tools] == ["rule_check", "line_of_sight", "walking_distance"]
    assert all(t.description for t in langchain_tools)
    assert "move_spawn" in langchain_tools[0].description


def test_cap_is_in_config():
    assert MAX_CALLS == 5
    assert FixTools(PAPER, 1).max_calls == MAX_CALLS


def test_strict_schemas_have_concrete_types():
    for tool in FixTools(PAPER, 1).tools:
        spec = convert_to_openai_tool(tool, strict=True)["function"]
        params = spec["parameters"]
        assert spec["strict"] is True and params["additionalProperties"] is False
        assert set(params["required"]) == set(params["properties"])
        for name, prop in params["properties"].items():
            assert prop.get("type") in ("string", "number"), (tool.name, name, prop)
            assert "items" not in prop and "anyOf" not in prop


def test_rule_check_reports_what_a_move_fixes(tools):
    out = json.loads(tools.rule_check(js(MOVE_B)))
    assert {1, 2, 3, 5, 9} <= set(out["failing_now"])
    assert {2, 5} <= set(out["fixed"])
    assert out["broken"] == []
    assert set(out["failing_after"]) == set(out["failing_now"]) - set(out["fixed"])
    fixed = next(r for r in out["rules"] if r["id"] == 2)
    assert fixed["passed"] is True and "why" not in fixed
    failing = next(r for r in out["rules"] if r["id"] == 1)
    assert failing["why"] and len(failing["why"]) <= MAX_TEXT


def test_rule_8s_duel_sentence_reaches_the_reply_with_its_advice():
    assert MAX_TEXT == 300
    layout = Layout.model_validate(sample("whiteboard-round-3"))
    nudge = {"action": "move_spawn", "spawn": "a", "to": [layout.markers.spawn_a[0], 21.0]}
    out = json.loads(FixTools(layout, 1).rule_check(js(nudge)))
    why = next(r["why"] for r in out["rules"] if r["id"] == 8)
    assert (
        "ways to X see each other across X" in why and "Hide one way from the other near X" in why
    )
    assert 200 < len(why) <= MAX_TEXT


def test_a_duel_only_explanation_is_sent_whole():
    result = rule8(sample("whiteboard-round-3"), max_line_m=60.0)
    assert not result.passed and result.explanation.startswith(DUEL_SAYS)
    assert _rule_entry(result, result)["why"] == result.explanation
    assert result.explanation.endswith("with a full cover or a wall.")


# Limits the recorded paper run's proposals broke (the round may snap some), plus the move cap.
REFUSED = {
    "clearance": (1, {"action": "move_spawn", "spawn": "b", "to": [57.5, 29.5]}),
    "on cover": (1, {"action": "move_spawn", "spawn": "b", "to": [58, 20]}),
    "on wall": (2, {"action": "move_objective", "to": [39.0, 26.1]}),
    "keep-out": (3, {"action": "add_cover", "centre": [46, 26], "size": [3, 3], "height": "full"}),
    "move cap": (2, {"action": "move_objective", "to": [10, 10]}),
}


@pytest.mark.parametrize(("round_no", "action"), REFUSED.values(), ids=REFUSED)
def test_rule_check_says_which_limit_the_proposal_breaks(round_no, action):
    with pytest.raises(ActionRefused) as why:
        validate(PAPER, round_no, parse_actions(round_no, [action]))
    out = json.loads(FixTools(PAPER, round_no).rule_check(js(action)))
    assert out["breaks"] == str(why.value) and len(out["breaks"]) <= MAX_TEXT
    assert {"failing_now", "failing_after", "fixed", "broken", "rules"} <= set(out)


def test_rule_check_stays_quiet_when_validation_accepts(tools):
    assert "breaks" not in json.loads(tools.rule_check(js(MOVE_B)))


@pytest.mark.parametrize(("by", "breaks"), [([1.0, 0.0], ""), ([17.0, 0.0], "cover 1 moves 17 m")])
def test_rule_check_measures_a_kept_covers_move_from_its_own_outline(by, breaks):
    remove_0 = {"action": "remove_cover", "index": 0}
    move_1 = {"action": "move_cover", "index": 1, "by": by}
    out = json.loads(FixTools(PAPER, 5).rule_check(js(remove_0, move_1)))
    assert out.get("breaks", "").split(";")[0] == breaks


def test_rule_check_asks_validation_on_the_map_the_outside_questions_were_asked(monkeypatch):
    seen = []
    monkeypatch.setattr("app.fixes.tools.check_spots", lambda *args, **_: seen.append(args))
    asked = PAPER.model_copy(update={"outside": []})
    FixTools(PAPER, 1, asked=asked).rule_check(js(MOVE_B))
    assert [a[2] for a in seen] == [asked] and seen[0][0] is PAPER


def test_rule_check_takes_the_answers_action_shape(tools):
    shaped = {"action": "move_spawn", "spawn": "b", "to": {"x": 52.7, "y": 18.7}}
    assert tools.rule_check(js(shaped)) == tools.rule_check(js(MOVE_B))
    cover = FixTools(PAPER, 3)
    answer_shape = {
        "action": "add_cover",
        "points": None,
        "centre": {"x": 32, "y": 22},
        "size": {"width": 1, "depth": 3},
        "height": "full",
        "index": None,
        "by": None,
        "factor": None,
    }
    plain = {"action": "add_cover", "centre": [32, 22], "size": [1, 3], "height": "full"}
    out = cover.rule_check(js(answer_shape))
    assert out.startswith("{") and out == cover.rule_check(js(plain))


def test_rule_check_deep_nesting_is_a_short_error(tools):
    deep = "[" * 900 + "]" * 900
    out = tools.rule_check(f'[{{"action": "move_spawn", "spawn": "b", "to": {deep}}}]')
    assert out.startswith(("error: ", "refused: ")) and len(out) <= MAX_TEXT


def test_a_marker_on_a_wall_reads_as_broken():
    objective = FixTools(PAPER, 2, max_calls=100)
    out = json.loads(objective.rule_check(js({"action": "move_objective", "to": [39.0, 26.1]})))
    assert 5 in out["fixed"] and {6, 7} <= set(out["broken"])  # looks fixed, but X is shut in
    reasons = {r["id"]: r["why"] for r in out["rules"] if not r["passed"]}
    assert "can't walk to X" in reasons[4] and "can't walk to X" in reasons[6]
    assert all(len(why) <= MAX_TEXT for why in reasons.values())


def test_tools_do_not_change_the_layout(tools):
    before = PAPER.model_dump()
    tools.rule_check(js(MOVE_B))
    tools.line_of_sight(5, 5, 20, 20)
    tools.walking_distance(5, 5, 20, 20)
    assert PAPER.model_dump() == before
    assert tools.layout is PAPER


@pytest.mark.parametrize(
    "actions, text",
    [
        ("[]", "1 to 3 actions"),
        ('"move B"', "1 to 3 actions"),
        ("not json", "JSON list"),
        ("[1, 2", "JSON list"),
        ("[" * 100_000, "JSON list"),
        (js({"action": "teleport"}), "unknown action"),
        (js({"action": "move_objective", "to": [45, 30]}), "round 2"),
        (js({"action": "move_spawn", "spawn": "b", "to": [500, 18]}), "refused"),
        (js({"action": "move_spawn", "spawn": "c", "to": [5, 5]}), "refused"),
    ],
)
def test_rule_check_bad_input_is_a_short_error(tools, actions, text):
    out = tools.rule_check(actions)
    assert out.startswith(("refused: ", "error: ")) and text in out and len(out) <= MAX_TEXT


def test_long_input_is_not_echoed_in_full(tools):
    long_name = "x" * 5000
    for bad in (
        {"action": long_name},
        {**MOVE_B, long_name: 1},
        {**MOVE_B, "spawn": long_name},
    ):
        out = tools.rule_check(js(bad))
        assert out.startswith("refused: ") and len(out) <= MAX_TEXT


def test_rule_check_takes_a_json_list_like_the_same_text():
    as_text = FixTools(PAPER, 1).tools[0].invoke({"actions": js(MOVE_B)})
    as_list = FixTools(PAPER, 1).tools[0].invoke({"actions": [MOVE_B]})
    assert as_list == as_text and as_list.startswith("{")


def test_rule_check_list_goes_through_a_tool_call():
    call = {"name": "rule_check", "args": {"actions": [MOVE_B]}, "id": "c1", "type": "tool_call"}
    text = {**call, "args": {"actions": js(MOVE_B)}}
    tool = FixTools(PAPER, 1).tools[0]
    assert tool.invoke(call).content == tool.invoke(text).content


def test_rule_check_schema_declares_text_only():
    spec = convert_to_openai_tool(FixTools(PAPER, 1).tools[0], strict=True)["function"]
    assert spec["parameters"]["properties"]["actions"] == {
        "description": "a JSON list of 1 to 3 actions",
        "type": "string",
    }


def test_rule_check_still_refuses_other_shapes():
    out = FixTools(PAPER, 1).tools[0].invoke({"actions": 5})
    assert out == "error: wrong input shape; use the documented arguments"


POINT_CASES = [
    (1, 2, 2, 2),
    ("x", 2, 2, 2),
    (True, 1, 2, 2),
    (float("nan"), 1, 2, 2),
    (float("inf"), 1, 2, 2),
    (-1, 5, 2, 2),
    (5, 5, 81, 5),
    (5, 5, 5, 61),
    (HUGE, 5, 1, 1),
    (1, 1, -HUGE, 1),
    (None, 1, 2, 2),
    ([1], 1, 2, 2),
]


@pytest.mark.parametrize("args", POINT_CASES[2:])
def test_bad_points_give_a_short_error(tools, args):
    for call in (tools.line_of_sight, tools.walking_distance):
        out = call(*args)
        assert out.startswith("error: ") and len(out) <= MAX_TEXT


@pytest.mark.parametrize("args", POINT_CASES)
def test_bad_shapes_through_invoke_are_strings(args):
    capped = FixTools(PAPER, 1, max_calls=100)
    _, sight, walk = capped.tools
    names = ("from_x", "from_y", "to_x", "to_y")
    payload = dict(zip(names, args, strict=True))
    for tool in (sight, walk):
        out = tool.invoke(payload)
        assert isinstance(out, str) and len(out) <= MAX_TEXT
    assert isinstance(sight.invoke({"from_x": 1}), str)
    assert isinstance(walk.invoke({}), str)
    assert isinstance(walk.invoke({**payload, "extra": 1}), str)


def test_huge_ints_do_not_raise_through_invoke():
    capped = FixTools(PAPER, 1, max_calls=100)
    _, sight, walk = capped.tools
    payload = {"from_x": HUGE, "from_y": 5, "to_x": 1, "to_y": 1}
    for tool in (sight, walk):
        assert tool.invoke(payload).startswith("error: ")


def test_line_of_sight(tools):
    spawn_a, spawn_b = PAPER.markers.spawn_a, PAPER.markers.spawn_b
    same = tools.line_of_sight(*spawn_a, *spawn_a)
    assert json.loads(same) == {"visible": True}
    answers = {
        json.loads(tools.line_of_sight(*spawn_a, *p))["visible"]
        for p in ([75.0, 55.0], [2.0, 55.0], [75.0, 5.0], spawn_b)
    }
    assert answers == {True, False}  # the sketch has sight blockers


def test_line_of_sight_matches_the_rules_engine(tools):
    sight = Sight.from_layout(PAPER)
    for p in ([30.0, 30.0], [60.0, 10.0], [10.0, 50.0]):
        seen = json.loads(tools.line_of_sight(20.0, 20.0, *p))["visible"]
        assert seen == sight.visible((20.0, 20.0), (p[0], p[1]))


def test_walking_distance_is_at_least_the_straight_line(tools):
    spawn_a, objective = PAPER.markers.spawn_a, PAPER.markers.objective
    out = json.loads(tools.walking_distance(*spawn_a, *objective))
    straight = ((spawn_a[0] - objective[0]) ** 2 + (spawn_a[1] - objective[1]) ** 2) ** 0.5
    assert out["reachable"] is True and out["walk_m"] >= straight - 1
    back = json.loads(tools.walking_distance(*objective, *spawn_a))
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
    assert big.walking_distance(20, 15, 4, 15).startswith("error: from")
    assert big.line_of_sight(4, 15, 20, 15).startswith("error: to")
    assert json.loads(big.line_of_sight(4, 15, 36, 15)) == {"visible": False}
    assert json.loads(big.walking_distance(4, 15, 36, 15))["reachable"] is True


def test_cap_stops_every_tool_and_counts_errors():
    capped = FixTools(PAPER, 1, max_calls=3)
    assert capped.line_of_sight(5, 5, 6, 6).startswith("{")
    assert capped.walking_distance("a", 5, 6, 6).startswith("error: from must")  # counts
    capped.rule_check("[]")  # counts
    assert capped.calls == 3
    for out in (
        capped.line_of_sight(5, 5, 6, 6),
        capped.walking_distance(5, 5, 6, 6),
        capped.rule_check(js(MOVE_B)),
    ):
        assert "no more tool calls for this answer" in out
    assert capped.calls == 3


def test_through_the_langchain_interface():
    capped = FixTools(PAPER, 1, max_calls=2)
    rule_check, sight, _ = capped.tools
    assert json.loads(sight.invoke({"from_x": 5, "from_y": 5, "to_x": 6, "to_y": 6}))
    # wrong shapes become a short string, not an exception, and still use a call
    assert rule_check.invoke({"actions": 5}).startswith("error: ")
    assert "no more tool calls" in sight.invoke({"from_x": 5, "from_y": 5, "to_x": 6, "to_y": 6})
    assert capped.calls == 2
    assert "no more tool calls" in rule_check.invoke({})
