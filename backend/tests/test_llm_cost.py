"""Cost tracking and the per-run budget cap. Calls are replayed from fake recordings."""

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app.agent.runs import PipelineRunner, RunStatus
from app.llm import make_llm, structured
from app.llm.claude_cli import ClaudeCliChat
from app.llm.cost import (
    BudgetExceeded,
    CallStore,
    CostCallback,
    Price,
    RunLedger,
    UnknownPrice,
    ledger_for,
    load_prices,
    price_of,
    usage_from_body,
)
from app.llm.recording import Cassette, ReplayMiss, record_transport
from app.settings import Settings
from tests.test_llm_factory import Fix, settings

COST = 0.0001


def provider(cost: float | None = COST) -> httpx.MockTransport:
    usage = {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50}
    if cost is not None:
        usage["cost"] = cost
    message = {"role": "assistant", "content": '{"note": "ok"}'}
    body = {
        "object": "chat.completion",
        "created": 0,
        "model": "openai/gpt-6-luna",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        "usage": usage,
    }
    return httpx.MockTransport(lambda request: httpx.Response(200, json=body))


def record(folder: Path, *prompts: str, cost: float | None = COST) -> None:
    client = httpx.Client(transport=record_transport(Cassette(folder), provider(cost)))
    llm = make_llm(settings(model_mode="record", recordings_dir=folder), http_client=client)
    for prompt in prompts:
        llm.invoke([HumanMessage(prompt)])


def ledger(tmp_path: Path, budget: float = 1.0, run_id: str = "r1") -> RunLedger:
    return RunLedger(CallStore(tmp_path / "runs.sqlite"), run_id, budget, load_prices())


def replay_llm(folder: Path, led: RunLedger):
    return make_llm(settings(model_mode="replay", recordings_dir=folder), ledger=led)


def test_price_file_names_the_two_models():
    prices = load_prices()
    assert set(prices) >= {"openai/gpt-6-luna", "typesafe/jev-1.14"}
    luna = price_of("openai/gpt-6-luna", 1_000_000, 1_000_000, prices)
    assert luna == pytest.approx(
        prices["openai/gpt-6-luna"].input + prices["openai/gpt-6-luna"].output
    )
    assert price_of("typesafe/jev-1.14", 0, 0, prices) == prices["typesafe/jev-1.14"].per_call
    with pytest.raises(UnknownPrice):
        price_of("nobody/model", 1, 1, prices)


def test_call_is_recorded_with_model_tokens_cost_and_seconds(tmp_path):
    record(tmp_path / "rec", "q")
    led = ledger(tmp_path)
    replay_llm(tmp_path / "rec", led).invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert call.model == "openai/gpt-6-luna"
    assert (call.prompt_tokens, call.completion_tokens) == (30, 20)
    assert call.cost_usd == COST
    assert call.seconds >= 0
    assert led.spent == COST


def test_structured_call_is_recorded_too(tmp_path):
    folder = tmp_path / "rec"
    client = httpx.Client(transport=record_transport(Cassette(folder), provider()))
    recorder = make_llm(settings(model_mode="record", recordings_dir=folder), http_client=client)
    structured(recorder, Fix).invoke([HumanMessage("s")])
    led = ledger(tmp_path)
    out = structured(replay_llm(folder, led), Fix).invoke([HumanMessage("s")])
    assert out["parsed"] == Fix(note="ok")
    assert [c.cost_usd for c in led.store.calls("r1")] == [COST]


def test_a_replay_miss_bills_nothing(tmp_path):
    led = ledger(tmp_path)
    with pytest.raises(Exception) as caught:
        replay_llm(tmp_path / "rec", led).invoke([HumanMessage("never recorded")])
    assert any(isinstance(e, ReplayMiss) for e in chain(caught.value))
    assert led.store.calls("r1") == []


def chain(error):
    while error is not None:
        yield error
        error = error.__cause__ or error.__context__


def test_reported_cost_wins_over_the_price_file(tmp_path):
    led = ledger(tmp_path)
    led.record("openai/gpt-6-luna", 1_000_000, 0, 1.0, cost_usd=0.5)
    led.record("openai/gpt-6-luna", 1_000_000, 0, 1.0)  # no reported cost: priced from the file
    first, second = led.store.calls("r1")
    assert first.cost_usd == 0.5
    assert second.cost_usd == pytest.approx(load_prices()["openai/gpt-6-luna"].input)


def test_unknown_model_without_cost_fails_loudly_unless_free(tmp_path):
    led = ledger(tmp_path)
    with pytest.raises(UnknownPrice):
        led.record("local/x", 5, 5, 0.1)
    assert [c.model for c in led.store.calls("r1")] == ["local/x"]  # the call is still on the run
    assert led.record("local/y", 5, 5, 0.1, free=True).cost_usd == 0


def test_model_name_comes_from_the_request_when_the_result_has_none(tmp_path):
    # Anthropic results carry no model name in llm_output; the request's is used.
    led = ledger(tmp_path)
    cb = CostCallback(led)
    run = uuid4()
    cb.on_chat_model_start({}, [[]], run_id=run, invocation_params={"model": "openai/gpt-6-luna"})
    message = AIMessage(
        "x", usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    )
    cb.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]), run_id=run)
    (call,) = led.store.calls("r1")
    assert (call.model, call.prompt_tokens, call.completion_tokens) == ("openai/gpt-6-luna", 10, 5)
    assert call.cost_usd > 0  # priced from the file


def test_budget_stops_the_run_with_a_clear_message(tmp_path):
    record(tmp_path / "rec", "q")
    led = ledger(tmp_path, budget=COST * 1.5)
    llm = replay_llm(tmp_path / "rec", led)
    llm.invoke([HumanMessage("q")])  # spent 0.0001 of 0.00015: still allowed
    llm.invoke([HumanMessage("q")])  # spent 0.0002: used up
    with pytest.raises(BudgetExceeded) as caught:
        llm.invoke([HumanMessage("q")])
    message = str(caught.value)
    assert "r1" in message and "budget" in message and "RUN_BUDGET_USD" in message
    assert len(led.store.calls("r1")) == 2  # the refused call was neither made nor recorded


def test_budget_is_per_run_and_survives_a_restart(tmp_path):
    led = ledger(tmp_path, budget=COST)
    led.record("openai/gpt-6-luna", 1, 1, 0.1, cost_usd=COST)
    with pytest.raises(BudgetExceeded):
        led.check()
    ledger(tmp_path, budget=COST, run_id="other").check()  # another run: unaffected
    with pytest.raises(BudgetExceeded):
        ledger(tmp_path, budget=COST).check()  # a new ledger on the same file: still used up


def test_plain_http_client_can_use_the_ledger(tmp_path):
    led = ledger(tmp_path)
    led.check()
    body = {"id": "x", "usage": {"prompt_tokens": 7, "completion_tokens": 0, "cost": 0.0004}}
    prompt, completion, cost = usage_from_body(body)
    led.record("typesafe/jev-1.14", prompt, completion, 0.3, cost_usd=cost)
    assert len(led.store.calls("r1")) == 1
    assert led.spent == 0.0004
    assert usage_from_body({}) == (0, 0, None)


def test_claude_cli_tokens_are_recorded_at_no_cost(tmp_path):
    led = ledger(tmp_path)
    out = json.dumps({"result": "hi", "usage": {"input_tokens": 4, "output_tokens": 2}})
    llm = ClaudeCliChat(
        runner=lambda argv, stdin: out, model="m", callbacks=[CostCallback(led, free=True)]
    )
    llm.invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert (call.model, call.prompt_tokens, call.completion_tokens, call.cost_usd) == ("m", 4, 2, 0)


def test_price_dataclass_defaults_to_free():
    assert Price() == Price(0.0, 0.0, 0.0)


def test_a_run_that_overspends_fails_with_the_message_on_its_row(tmp_path):
    record(tmp_path / "rec", "q")
    cfg = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        recordings_dir=tmp_path / "rec",
        run_budget_usd=COST * 1.5,
    )

    def spend(node: str, run_id: str, round_no: int) -> None:
        make_llm(cfg, ledger=ledger_for(run_id, cfg)).invoke([HumanMessage("q")])

    async def go():
        async with PipelineRunner.open(cfg, on_run=spend) as runner:
            run_id, graph_input = runner.create()
            with pytest.raises(BudgetExceeded):
                await runner.run(run_id, graph_input)
            return run_id, await runner.view(run_id)

    run_id, run = asyncio.run(go())
    assert run.status is RunStatus.FAILED
    assert "BudgetExceeded" in run.error and "budget" in run.error
    assert [c.cost_usd for c in ledger_for(run_id, cfg).store.calls(run_id)] == [COST, COST]
