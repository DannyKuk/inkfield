"""Scene dressing: tool loop, placement check, ledger and budget, on fixed fake answers."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.layout import Layout
from app.llm.cost import Call, CostCallback, RunLedger, ledger_for
from app.llm.recording import ReplayMiss
from app.prompts import load_prompt
from app.scene.dressing import (
    BUDGET_USD,
    MAX_OUTPUT_TOKENS,
    MAX_PROPS,
    MAX_TURNS,
    TAG,
    dress,
    dressing_prompt,
    free_ground,
    load_config,
)
from app.scene.placement import Placement
from app.scene.props import PROPS
from app.scene.themes import THEMES
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate(json.loads((FIXTURES / "paper-sketch.layout.json").read_text()))
LUNA = "openai/gpt-6-luna"
TURN_COST = 0.001

BARREL = ("barrel", {"x": 70.0, "y": 30.0, "rotation_deg": 0.0, "radius": 0.4, "height": 0.9,
                     "variant": "plain"})  # fmt: skip
CRATE = ("crate", {"x": 74.0, "y": 30.0, "rotation_deg": 10.0, "size": 1.0, "variant": "banded"})
ON_FLOOR = ("crate", {"x": 30.0, "y": 20.0, "rotation_deg": 0.0, "size": 1.0, "variant": "plain"})
MOVED = ("crate", {"x": 74.0, "y": 55.0, "rotation_deg": 0.0, "size": 1.0, "variant": "stacked"})
LAMP = ("lamp", {"x": 75.0, "y": 5.0, "rotation_deg": 0.0, "height": 4.0, "variant": "post"})


class FakeLuna(BaseChatModel):
    """Scripted replies; records each request's bound kwargs and messages."""

    script: list[Any]  # AIMessage, or an Exception to raise
    cost: float = TURN_COST
    model: str = LUNA
    seen: list[tuple[dict[str, Any], list[BaseMessage]]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake-luna"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"model": self.model}

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=[t["name"] for t in tools], **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        reply = self.script[len(self.seen)]
        self.seen.append((kwargs, list(messages)))
        if isinstance(reply, Exception):
            raise reply
        usage = {"prompt_tokens": 3000, "completion_tokens": 800, "cost": self.cost}
        return ChatResult(
            generations=[ChatGeneration(message=reply)],
            llm_output={"token_usage": usage, "model_name": LUNA},
        )


def asks(*calls: tuple[str, Any], text: str = "") -> AIMessage:
    tool_calls = [
        {"name": name, "args": args, "id": f"call_{i}", "type": "tool_call"}
        for i, (name, args) in enumerate(calls, 1)
    ]
    return AIMessage(content=text, tool_calls=tool_calls)


@pytest.fixture(scope="module")
def placement() -> Placement:
    return Placement(PAPER, THEMES["industrial"])


@pytest.fixture
def cfg(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", openrouter_api_key="sk-test-FAKE")


def run(cfg: Settings, placement: Placement, script: list[Any], **kw: Any):
    fake = FakeLuna(script=script)

    def llm_for(ledger: RunLedger) -> BaseChatModel:
        return fake.model_copy(update={"callbacks": [CostCallback(ledger)]})

    out = dress("run-1", PAPER, settings=cfg, llm_for=llm_for, placement=placement, **kw)
    return out, fake


def tool_answers(messages: list[BaseMessage]) -> list[str]:
    return [m.content for m in messages if isinstance(m, ToolMessage)]


def test_numbers_are_config_and_the_prompt_loads():
    config = load_config()["dressing"]
    assert (MAX_TURNS, MAX_PROPS, BUDGET_USD, MAX_OUTPUT_TOKENS) == (
        config["max_turns"],
        config["max_props"],
        config["budget_usd"],
        config["max_output_tokens"],
    )
    assert load_prompt("scene_dressing").model == LUNA


def test_only_prop_tools_are_bound_with_the_output_bound(cfg, placement):
    out, fake = run(cfg, placement, [AIMessage(content="Nothing to add.")])
    kwargs, messages = fake.seen[0]
    assert kwargs["tools"] == list(PROPS) and kwargs["max_tokens"] == MAX_OUTPUT_TOKENS
    assert out.props == [] and out.refused == [] and out.stopped is None
    assert out.notes == ["Nothing to add."] and out.model_calls == 1


def test_allowed_props_are_kept_and_a_refused_one_is_reported_back_then_moved(cfg, placement):
    script = [asks(BARREL, ON_FLOOR, LAMP), asks(MOVED), AIMessage(content="Done.")]
    out, fake = run(cfg, placement, script)
    assert [p["name"] for p in out.props] == ["barrel", "lamp", "crate"]
    assert out.props[2]["params"] == MOVED[1]
    assert out.refused == [{"name": "crate", "params": ON_FLOOR[1], "reason": "walk_ground"}]
    second = tool_answers(fake.seen[1][1])
    assert second[0].startswith("placed: barrel at (70, 30)")
    assert second[1] == (
        "refused (walk_ground): It would stand on ground players walk on. Not placed."
    )
    assert second[2].startswith("placed: lamp")
    assert tool_answers(fake.seen[2][1])[-1].startswith("placed: crate at (74, 55) (3 of 24)")
    assert (out.model_calls, out.tool_calls, out.stopped) == (3, 4, None)


def test_every_kept_prop_passes_the_placement_check(cfg, placement):
    out, _ = run(cfg, placement, [asks(BARREL, ON_FLOOR, CRATE, MOVED, LAMP), AIMessage("ok")])
    assert len(out.props) == 4
    for prop in out.props:
        assert placement.check(prop["name"], prop["params"]).allowed


def test_a_prop_overlapping_an_earlier_one_is_refused(cfg, placement):
    close = ("crate", {**CRATE[1], "x": 71.5})  # 1.5 m from the barrel; reaches 0.97 + 1.23
    out, fake = run(cfg, placement, [asks(BARREL, close), AIMessage("ok")])
    assert [p["name"] for p in out.props] == ["barrel"]
    assert out.refused[0]["reason"] == "overlaps_prop"
    assert tool_answers(fake.seen[1][1])[1].startswith("refused (overlaps_prop)")


def test_bad_params_and_unknown_tools_answer_an_error_and_place_nothing(cfg, placement):
    too_big = ("crate", {**CRATE[1], "size": 3.0})
    extra = ("barrel", {**BARREL[1], "colour": "red"})
    negative = ("lamp", {**LAMP[1], "x": -1.0})
    script = [asks(too_big, extra, negative, ("wall", {"a": [0, 0], "b": [1, 1]})), AIMessage("")]
    out, fake = run(cfg, placement, script)
    assert out.props == []
    assert [r["reason"] for r in out.refused] == ["bad_params"] * 3 + ["unknown_tool"]
    answers = tool_answers(fake.seen[1][1])
    assert answers[0].startswith("error: not placed, size:")
    assert "colour" in answers[1] and answers[2].startswith("error: not placed, x:")
    assert answers[3].startswith("error: no such tool")
    assert all(len(a) <= 200 for a in answers)


def test_unreadable_arguments_are_answered_too(cfg, placement):
    bad = AIMessage(
        content="",
        invalid_tool_calls=[
            {"name": "crate", "args": "{x:", "id": "call_9", "error": "bad", "type": "invalid"}
        ],
    )
    out, fake = run(cfg, placement, [bad, AIMessage("ok")])
    assert out.refused == [{"name": "crate", "params": None, "reason": "bad_json"}]
    assert tool_answers(fake.seen[1][1]) == ["error: the arguments were not JSON"]


def test_props_past_the_cap_are_refused(cfg, placement):
    out, fake = run(cfg, placement, [asks(BARREL, MOVED), AIMessage("ok")], max_props=1)
    assert len(out.props) == 1 and out.refused[0]["reason"] == "too_many"
    assert tool_answers(fake.seen[1][1])[1] == "error: 1 props are placed already; stop placing"


def test_the_last_turn_is_checked_but_not_answered(cfg, placement):
    script = [asks(ON_FLOOR), asks(MOVED), asks(LAMP)]
    out, fake = run(cfg, placement, script, max_turns=2)
    assert len(fake.seen) == 2 and [p["name"] for p in out.props] == ["crate"]
    assert out.stopped is None and out.tool_calls == 2
    assert "You have 2 replies" in fake.seen[0][1][1].content


def test_spend_is_on_the_runs_ledger_under_the_dressing_tag(cfg, placement):
    out, _ = run(cfg, placement, [asks(BARREL), AIMessage("ok")])
    calls = ledger_for("run-1", cfg).store.calls("run-1")
    assert [c.tag for c in calls] == [TAG, TAG]
    assert out.cost_usd == pytest.approx(2 * TURN_COST)
    assert sum(c.cost_usd for c in calls) == pytest.approx(out.cost_usd)


def test_a_spent_budget_stops_before_the_next_request(cfg, placement):
    out, fake = run(cfg, placement, [asks(BARREL), asks(MOVED)], budget_usd=0.006)
    assert len(fake.seen) == 1 and out.model_calls == 1
    assert out.stopped is not None and "budget" in out.stopped
    assert [p["name"] for p in out.props] == ["barrel"]


def test_a_failed_request_stops_with_its_reason(cfg, placement):
    error = httpx.ConnectError("down")
    out, _ = run(cfg, placement, [asks(BARREL), error])
    assert out.stopped == "the model call failed (ConnectError)"
    assert [p["name"] for p in out.props] == ["barrel"] and out.model_calls == 2


def test_a_replay_miss_is_raised_not_hidden(cfg, placement):
    with pytest.raises(ReplayMiss):
        run(cfg, placement, [ReplayMiss("k", LUNA, FIXTURES)])


def test_the_layout_is_not_changed(cfg, placement):
    before = PAPER.model_dump()
    run(cfg, placement, [asks(BARREL, ON_FLOOR, LAMP), AIMessage("ok")])
    assert PAPER.model_dump() == before


def test_free_ground_rectangles_are_allowed_and_largest_first(placement):
    areas = free_ground(PAPER, placement, THEMES["industrial"])
    assert areas and len(areas) <= load_config()["hint"]["max_areas"]
    sizes = [(x1 - x0 + 2) * (y1 - y0 + 2) for x0, x1, y0, y1 in areas]
    assert sizes == sorted(sizes, reverse=True)
    probe = {"rotation_deg": 0.0, "radius": 0.2, "height": 0.6, "variant": "plain"}
    for x0, x1, y0, y1 in areas:
        for x, y in ((x0, y0), (x1, y1)):
            assert placement.check("barrel", {"x": x, "y": y, **probe}).allowed


def test_the_request_holds_the_map_and_the_free_ground(placement):
    th = THEMES["industrial"]
    system, request = dressing_prompt(PAPER, th, free_ground(PAPER, placement, th))
    assert "80 × 60 m" in system and "x 0 to 84 and y 0 to 64" in system
    assert "- (23.2, 11.7) to (52.1, 12.8)" in request
    assert "Spawn A (18.1, 25.9)" in request and "- x 64 to 82, y 0 to 62" in request


def test_refusals_in_the_last_reply_are_kept_in_the_result(cfg, placement):
    out, fake = run(cfg, placement, [asks(BARREL, ON_FLOOR)], max_turns=1)
    assert len(fake.seen) == 1 and [p["name"] for p in out.props] == ["barrel"]
    assert out.refused == [{"name": "crate", "params": ON_FLOOR[1], "reason": "walk_ground"}]


@pytest.mark.parametrize("where", ["llm_for", "bind_tools"])
def test_a_model_that_cannot_be_set_up_stops_without_a_call(cfg, placement, where):
    class NoTools(FakeLuna):
        def bind_tools(self, tools, **kwargs):
            raise NotImplementedError

    def llm_for(ledger: RunLedger) -> BaseChatModel:
        if where == "llm_for":
            raise RuntimeError("no key")
        return NoTools(script=[])

    out = dress("run-1", PAPER, settings=cfg, llm_for=llm_for, placement=placement)
    error = "RuntimeError" if where == "llm_for" else "NotImplementedError"
    assert out.stopped == f"the model could not be set up ({error})"
    assert (out.model_calls, out.props, out.cost_usd) == (0, [], 0)
    assert ledger_for("run-1", cfg).store.calls("run-1") == []


def test_the_runs_own_cap_stops_before_the_request_is_sent(tmp_path, placement):
    cfg = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        openrouter_api_key="sk-test-FAKE",
        run_budget_usd=0.01,
    )
    ledger_for("run-1", cfg).store.add("run-1", Call(LUNA, 1, 1, 0.01, 1.0, tag="fix round 1"))
    out, fake = run(cfg, placement, [asks(BARREL)])
    assert fake.seen == [] and out.model_calls == 0 and out.props == []
    assert out.stopped is not None and "budget" in out.stopped and out.cost_usd == 0
