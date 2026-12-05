"""Cost tracking and the per-run budget cap. Providers are mocked; no network, no model."""

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from langchain_core.callbacks import AsyncCallbackHandler, BaseCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.tracers._streaming import _V2StreamingCallbackHandler

from app.agent import plain_errors
from app.agent.runs import PipelineRunner, RunStatus
from app.llm import make_llm, structured
from app.llm.claude_cli import ClaudeCliChat
from app.llm.cost import (
    BudgetExceeded,
    Call,
    CallStore,
    CostCallback,
    RunLedger,
    UnknownPrice,
    billed,
    ledger_for,
    load_prices,
    load_reserve,
    price_of,
    usage_from_body,
)
from app.llm.recording import Cassette, ReplayMiss, record_transport
from app.settings import Settings
from tests.test_llm_factory import Fix, settings

COST = 0.0001
LUNA = "openai/gpt-6-luna"


def completion(cost: float | None = COST) -> dict:
    usage = {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50}
    if cost is not None:
        usage["cost"] = cost
    message = {"role": "assistant", "content": '{"note": "ok"}'}
    return {
        "object": "chat.completion",
        "created": 0,
        "model": LUNA,
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        "usage": usage,
    }


def provider(cost: float | None = COST, delay: float = 0.0) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        time.sleep(delay)
        return httpx.Response(200, json=completion(cost))

    return httpx.MockTransport(handle)


def slow_async_provider(cost: float, delay: float = 0.05) -> httpx.MockTransport:
    async def handle(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(delay)
        return httpx.Response(200, json=completion(cost))

    return httpx.MockTransport(handle)


def sse(cost: float | None = COST) -> str:
    def chunk(choices: list, usage: dict | None = None) -> str:
        body = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": LUNA}
        body["choices"] = choices
        if usage:
            body["usage"] = usage
        return f"data: {json.dumps(body)}\n\n"

    delta = [{"index": 0, "delta": {"role": "assistant", "content": "hi"}, "finish_reason": None}]
    stop = [{"index": 0, "delta": {}, "finish_reason": "stop"}]
    usage = {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50}
    if cost is not None:
        usage["cost"] = cost
    return chunk(delta) + chunk(stop) + chunk([], usage) + "data: [DONE]\n\n"


def stream_provider(cost: float | None = COST) -> httpx.MockTransport:
    headers = {"content-type": "text/event-stream"}
    return httpx.MockTransport(lambda r: httpx.Response(200, headers=headers, content=sse(cost)))


def ledger(tmp_path: Path, budget: float = 1.0, run_id: str = "r1") -> RunLedger:
    return RunLedger(CallStore(tmp_path / "runs.sqlite"), run_id, budget, load_prices())


def live(led: RunLedger | None, sync=None, asynchronous=None, **kw):
    """A model on mocked transports (live mode, nothing recorded)."""
    clients = {}
    if sync is not None:
        clients["http_client"] = httpx.Client(transport=sync)
    if asynchronous is not None:
        clients["http_async_client"] = httpx.AsyncClient(transport=asynchronous)
    return make_llm(settings(model_mode="live"), ledger=led, **clients, **kw)


def record(folder: Path, *prompts: str) -> None:
    client = httpx.Client(transport=record_transport(Cassette(folder), provider()))
    llm = make_llm(
        settings(model_mode="record", recordings_dir=folder), ledger=None, http_client=client
    )
    for prompt in prompts:
        llm.invoke([HumanMessage(prompt)])


def replay_llm(folder: Path, led: RunLedger):
    return make_llm(settings(model_mode="replay", recordings_dir=folder), ledger=led)


def test_price_file_names_the_two_models():
    prices = load_prices()
    assert set(prices) >= {LUNA, "typesafe/jev-1.14"}
    luna = price_of(LUNA, 1_000_000, 1_000_000, prices)
    assert luna == pytest.approx(prices[LUNA].input + prices[LUNA].output)
    assert price_of("typesafe/jev-1.14", 4785, 0, prices) == pytest.approx(0.00020097)
    with pytest.raises(UnknownPrice):
        price_of("nobody/model", 1, 1, prices)


@pytest.mark.parametrize(
    "model", ["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
)
def test_anthropic_provider_finds_a_price_for_each_claude_id(tmp_path, model):
    led = ledger(tmp_path)
    llm = make_llm(settings(llm_provider="anthropic", model=model, model_mode="live"), ledger=led)
    params = llm._get_invocation_params()
    CostCallback(led).on_chat_model_start({}, [[]], run_id=uuid4(), invocation_params=params)
    assert price_of(model, 1_000_000, 0, load_prices()) > 0


def test_long_prompt_tier_applies_only_above_the_threshold():
    prices = load_prices()
    assert price_of("claude-haiku-5-5", 100_000, 1_000_000, prices) == pytest.approx(0.01 + 0.5)
    long = price_of("claude-haiku-5-5", 100_001, 1_000_000, prices)
    assert long == pytest.approx(0.0500005 + 2.5)


def test_ledger_is_a_required_keyword():
    with pytest.raises(TypeError, match="ledger"):
        make_llm(settings())  # type: ignore[call-arg]


def test_call_is_recorded_with_model_tokens_cost_and_seconds(tmp_path):
    led = ledger(tmp_path)
    live(led, sync=provider(delay=0.05)).invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert call.model == LUNA
    assert (call.prompt_tokens, call.completion_tokens) == (30, 20)
    assert call.cost_usd == COST
    assert call.seconds >= 0.04
    assert call.error is None
    assert led.spent == COST


def test_async_call_is_recorded(tmp_path):
    led = ledger(tmp_path)
    llm = live(led, asynchronous=slow_async_provider(COST, 0.02))
    asyncio.run(llm.ainvoke([HumanMessage("q")]))
    (call,) = led.store.calls("r1")
    assert (call.model, call.cost_usd, call.prompt_tokens) == (LUNA, COST, 30)
    assert call.seconds >= 0.01


def test_structured_call_is_recorded_and_replayed_calls_too(tmp_path):
    folder = tmp_path / "rec"
    client = httpx.Client(transport=record_transport(Cassette(folder), provider()))
    recorder = make_llm(
        settings(model_mode="record", recordings_dir=folder), ledger=None, http_client=client
    )
    structured(recorder, Fix).invoke([HumanMessage("s")])
    led = ledger(tmp_path)
    out = structured(replay_llm(folder, led), Fix).invoke([HumanMessage("s")])
    assert out["parsed"] == Fix(note="ok")
    assert [c.cost_usd for c in led.store.calls("r1")] == [COST]


def test_streamed_answer_keeps_the_reported_cost(tmp_path):
    led = ledger(tmp_path)
    llm = live(led, sync=stream_provider(0.0042), asynchronous=stream_provider(0.0042))
    assert "".join(c.content for c in llm.stream([HumanMessage("q")])) == "hi"

    async def collect():
        return [c async for c in llm.astream([HumanMessage("q")])]

    asyncio.run(collect())
    calls = led.store.calls("r1")
    assert [c.cost_usd for c in calls] == [0.0042, 0.0042]  # not the price-file estimate
    assert (calls[0].model, calls[0].prompt_tokens, calls[0].completion_tokens) == (LUNA, 30, 20)


def test_streamed_answer_without_reported_cost_is_priced_from_the_file(tmp_path):
    led = ledger(tmp_path)
    list(live(led, sync=stream_provider(None)).stream([HumanMessage("q")]))
    (call,) = led.store.calls("r1")
    assert call.cost_usd == pytest.approx(price_of(LUNA, 30, 20, load_prices()))


@pytest.mark.parametrize("status", [500, 401])
def test_failed_call_is_on_the_run_with_an_error_flag(tmp_path, status):
    led = ledger(tmp_path)
    failing = httpx.MockTransport(
        lambda r: httpx.Response(status, json={"error": {"message": "x"}})
    )
    with pytest.raises(Exception):  # noqa: B017 - the provider's own error type
        live(led, sync=failing).invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert call.model == LUNA
    assert call.error and call.cost_usd == 0 and call.seconds >= 0
    assert led.spent == 0


def test_a_replay_miss_is_a_failed_call_with_no_cost(tmp_path):
    led = ledger(tmp_path)
    with pytest.raises(ReplayMiss):
        replay_llm(tmp_path / "rec", led).invoke([HumanMessage("never recorded")])
    (call,) = led.store.calls("r1")
    assert (call.error, call.cost_usd) == ("ReplayMiss", 0)


def test_ticket_prices_from_the_file_unless_the_provider_reports(tmp_path):
    led = ledger(tmp_path)
    led.start(LUNA).finish(1_000_000, 0, cost_usd=0.5)
    led.start(LUNA).finish(1_000_000, 0)
    first, second = led.store.calls("r1")
    assert first.cost_usd == 0.5
    assert second.cost_usd == pytest.approx(load_prices()[LUNA].input)


def test_unknown_model_is_refused_before_the_call(tmp_path):
    led = ledger(tmp_path)
    sent = []
    transport = httpx.MockTransport(
        lambda r: sent.append(r) or httpx.Response(200, json=completion())
    )
    llm = make_llm(
        settings(model_mode="live", model="nobody/x"),
        ledger=led,
        http_client=httpx.Client(transport=transport),
    )
    for _ in range(3):  # repeated attempts never reach the provider, so none can be paid for
        with pytest.raises(UnknownPrice, match="nobody/x"):
            llm.invoke([HumanMessage("q")])
    assert sent == [] and led.store.calls("r1") == []


def test_local_models_are_free_even_when_not_in_the_price_file(tmp_path):
    led = ledger(tmp_path)
    cfg = settings(model_mode="live", llm_provider="lmstudio", model="local/x")
    body = {**completion(None), "model": "local/x"}
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    llm = make_llm(cfg, ledger=led, http_client=httpx.Client(transport=transport))
    llm.invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert (call.cost_usd, call.prompt_tokens) == (0, 30)


def test_budget_stops_the_run_with_a_clear_message(tmp_path):
    led = ledger(tmp_path, budget=COST * 1.5)
    llm = live(led, sync=provider())
    llm.invoke([HumanMessage("q")])  # spent 0.0001 of 0.00015: still allowed
    llm.invoke([HumanMessage("q")])  # spent 0.0002: used up
    with pytest.raises(BudgetExceeded) as caught:
        llm.invoke([HumanMessage("q")])
    message = str(caught.value)
    assert "r1" in message and "budget" in message and "RUN_BUDGET_USD" in message
    assert len(led.store.calls("r1")) == 2  # the refused call was neither made nor recorded


def test_budget_is_per_run_and_survives_a_restart(tmp_path):
    led = ledger(tmp_path, budget=COST)
    led.start(LUNA).finish(1, 1, cost_usd=COST)
    with pytest.raises(BudgetExceeded):
        led.start(LUNA)
    ledger(tmp_path, budget=COST, run_id="other").start(LUNA).fail(RuntimeError())
    with pytest.raises(BudgetExceeded):
        ledger(tmp_path, budget=COST).start(LUNA)  # a new ledger on the same file


def gather_calls(llm, n: int = 5) -> list:
    async def go():
        return await asyncio.gather(
            *(llm.ainvoke([HumanMessage(f"q{i}")]) for i in range(n)), return_exceptions=True
        )

    return asyncio.run(go())


def test_concurrent_async_calls_cannot_pass_a_tiny_budget_together(tmp_path):
    led = ledger(tmp_path, budget=COST / 2)
    results = gather_calls(live(led, asynchronous=slow_async_provider(COST)))
    refused = [r for r in results if isinstance(r, BudgetExceeded)]
    assert len(refused) == 4 and "reserved" in str(refused[0])
    assert len(led.store.calls("r1")) == 1


def test_concurrent_threads_cannot_pass_a_tiny_budget_together(tmp_path):
    led = ledger(tmp_path, budget=COST / 2)
    llm = live(led, sync=provider(delay=0.1))

    def call(i: int):
        try:
            return llm.invoke([HumanMessage(f"q{i}")])
        except BudgetExceeded as error:
            return error

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(call, range(8)))
    assert sum(isinstance(r, BudgetExceeded) for r in results) == 7
    assert len(led.store.calls("r1")) == 1


def test_concurrent_calls_pass_the_cap_by_at_most_one_call(tmp_path):
    cost, budget = 0.005, 0.012  # three calls fit in the reserve; they cost 0.015 together
    led = ledger(tmp_path, budget=budget)
    results = gather_calls(live(led, asynchronous=slow_async_provider(cost)))
    assert sum(isinstance(r, BudgetExceeded) for r in results) == 2
    assert led.spent == pytest.approx(0.015)
    assert led.spent < budget + cost


def test_a_cancelled_call_gets_a_row_and_releases_its_reserve(tmp_path):
    led = ledger(tmp_path, budget=COST / 2)
    llm = live(led, asynchronous=slow_async_provider(COST, delay=5))

    async def go():
        task = asyncio.create_task(llm.ainvoke([HumanMessage("q")]))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    (call,) = led.store.calls("r1")
    assert (call.error, call.cost_usd) == ("CancelledError", 0)
    led.start(LUNA).fail(RuntimeError())  # the reserve is free again: a new call may start


class Tap(BaseCallbackHandler):
    """A streaming callback handler, as LangGraph's `stream_mode="messages"` attaches."""

    def tap_output_aiter(self, run_id, output):
        return output

    def tap_output_iter(self, run_id, output):
        return output


class EventTap(BaseCallbackHandler, _V2StreamingCallbackHandler):
    """A handler that takes the protocol-event path of a streamed call."""


def stalling_stream(started: asyncio.Event) -> httpx.MockTransport:
    """Sends the first chunk of an answer, then stalls."""
    first = sse().split("\n\n")[0] + "\n\n"

    async def body():
        yield first.encode()
        started.set()
        await asyncio.sleep(5)
        yield b"data: [DONE]\n\n"

    async def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body())

    return httpx.MockTransport(handle)


@pytest.mark.parametrize(
    "how", ["streaming=True", "stream=True", "callback", "event callback", "astream"]
)
def test_a_call_cancelled_mid_stream_gets_a_row_and_releases_its_reserve(tmp_path, how):
    led = ledger(tmp_path, budget=COST / 2)

    async def drain(llm, q):
        return [c async for c in llm.astream(q)]

    async def go():
        started = asyncio.Event()
        kw = {"streaming": True} if how == "streaming=True" else {}
        llm = live(led, asynchronous=stalling_stream(started), **kw)
        q = [HumanMessage("q")]
        match how:
            case "stream=True":
                call = llm.ainvoke(q, stream=True)
            case "callback":
                call = llm.ainvoke(q, config={"callbacks": [Tap()]})
            case "event callback":
                call = llm.ainvoke(q, config={"callbacks": [EventTap()]})
            case "astream":
                call = drain(llm, q)
            case _:
                call = llm.ainvoke(q)
        task = asyncio.create_task(call)
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    (call,) = led.store.calls("r1")
    assert (call.error, call.cost_usd) == ("CancelledError", 0)
    led.start(LUNA).fail(RuntimeError())  # the reserve is free again: a new call may start


class SlowStart(AsyncCallbackHandler):
    """A callback whose start awaits, as tracing handlers can."""

    def __init__(self, entered: asyncio.Event) -> None:
        self.entered = entered

    async def on_chat_model_start(self, *args, **kwargs) -> None:
        self.entered.set()
        await asyncio.sleep(5)


def start_call(led: RunLedger, how: str, callbacks: list) -> asyncio.Task:
    """A call that never answers in time, started as a task."""
    q, config = [HumanMessage("q")], {"callbacks": callbacks}
    if how == "ainvoke":
        return asyncio.create_task(
            live(led, asynchronous=slow_async_provider(COST, delay=5)).ainvoke(q, config)
        )
    llm = live(led, asynchronous=stalling_stream(asyncio.Event()), streaming=True)
    if how == "streaming=True":
        return asyncio.create_task(llm.ainvoke(q, config))

    async def drain():
        return [c async for c in llm.astream(q, config)]

    return asyncio.create_task(drain())


def assert_settled(led: RunLedger) -> None:
    assert all(c.error == "CancelledError" for c in led.store.calls(led.run_id))
    led.start(LUNA).fail(RuntimeError())  # no reserve is left behind


@pytest.mark.parametrize("how", ["ainvoke", "streaming=True", "astream"])
def test_a_call_cancelled_while_its_start_callbacks_run_settles(tmp_path, how):
    led = ledger(tmp_path, budget=COST / 2)

    async def go():
        entered = asyncio.Event()
        task = start_call(led, how, [SlowStart(entered)])
        await entered.wait()  # the ticket is taken; another start handler is still running
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    (call,) = led.store.calls("r1")
    assert call.error == "CancelledError"
    assert_settled(led)


@pytest.mark.parametrize("slow_start", [False, True])
@pytest.mark.parametrize("how", ["ainvoke", "streaming=True", "astream"])
def test_a_call_cancelled_at_any_step_settles(tmp_path, how, slow_start):
    ledgers = [ledger(tmp_path, budget=COST / 2, run_id=f"r{n}") for n in range(12)]

    async def go():
        for steps, led in enumerate(ledgers):
            task = start_call(led, how, [SlowStart(asyncio.Event())] if slow_start else [])
            for _ in range(steps):
                await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(go())
    for led in ledgers:
        assert_settled(led)


def test_a_consumer_cancelled_between_chunks_settles_when_the_stream_closes(tmp_path):
    led = ledger(tmp_path, budget=COST / 2)

    async def go():
        stream = live(led, asynchronous=stalling_stream(asyncio.Event())).astream(
            [HumanMessage("q")]
        )
        got, hold = asyncio.Event(), asyncio.Event()

        async def consume():
            async for _ in stream:
                got.set()
                await hold.wait()  # cancelled here, outside the stream

        task = asyncio.create_task(consume())
        await got.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert led.store.calls("r1") == []  # the stream is still open
        await stream.aclose()  # what the async-generator finaliser does otherwise

    asyncio.run(go())
    (call,) = led.store.calls("r1")
    assert (call.error, call.cost_usd) == ("GeneratorExit", 0)
    led.start(LUNA).fail(RuntimeError())  # the reserve is free again


def test_a_finished_streaming_call_is_recorded_once(tmp_path):
    led = ledger(tmp_path)
    llm = live(led, asynchronous=stream_provider(0.0042), streaming=True)
    assert asyncio.run(llm.ainvoke([HumanMessage("q")])).content == "hi"
    (call,) = led.store.calls("r1")
    assert (call.cost_usd, call.error) == (0.0042, None)


def test_the_reserve_comes_from_the_price_file(tmp_path):
    assert ledger(tmp_path).reserve_usd == load_reserve() == 0.005
    tiny = RunLedger(CallStore(tmp_path / "t.sqlite"), "r", 1.0, load_prices(), reserve_usd=0.5)
    tiny.start(LUNA)
    tiny.start(LUNA)
    with pytest.raises(BudgetExceeded):
        tiny.start(LUNA)  # two running calls reserve 1.0 of 1.0


def test_plain_http_client_can_use_a_ticket(tmp_path):
    led = ledger(tmp_path)
    ticket = led.start("typesafe/jev-1.14")
    prompt, completion_tokens, cost, _, _ = usage_from_body(
        {"id": "x", "usage": {"prompt_tokens": 7, "completion_tokens": 0, "cost": 0.0004}}
    )
    ticket.finish(prompt, completion_tokens, cost_usd=cost)
    with pytest.raises(RuntimeError):
        ticket.finish(1, 1)  # settled once only
    (call,) = led.store.calls("r1")
    assert (call.model, call.prompt_tokens, call.cost_usd) == ("typesafe/jev-1.14", 7, 0.0004)
    assert usage_from_body({}) == (0, 0, None, 0, 0)
    led.start("typesafe/jev-1.14").fail(TimeoutError())
    assert led.store.calls("r1")[1].error == "TimeoutError"


def test_model_name_comes_from_the_request_when_the_result_has_none(tmp_path):
    led = ledger(tmp_path)
    cb = CostCallback(led)
    run = uuid4()
    cb.on_chat_model_start({}, [[]], run_id=run, invocation_params={"model": LUNA})
    usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    message = AIMessage("x", usage_metadata=usage)
    cb.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]), run_id=run)
    (call,) = led.store.calls("r1")
    assert (call.model, call.prompt_tokens, call.completion_tokens) == (LUNA, 10, 5)
    assert call.cost_usd > 0  # priced from the file


def test_claude_cli_tokens_are_recorded_at_no_cost(tmp_path):
    led = ledger(tmp_path)
    out = json.dumps({"result": "hi", "usage": {"input_tokens": 4, "output_tokens": 2}})
    llm = ClaudeCliChat(
        runner=lambda argv, stdin: out, model="m", callbacks=[CostCallback(led, free=True)]
    )
    llm.invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert (call.model, call.prompt_tokens, call.completion_tokens, call.cost_usd) == ("m", 4, 2, 0)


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
    assert run.error == plain_errors.BUDGET_SPENT
    assert [c.cost_usd for c in ledger_for(run_id, cfg).store.calls(run_id)] == [COST, COST]


def test_a_tagged_ledger_tags_its_calls_and_totals_by_tag(tmp_path):
    store = CallStore(tmp_path / "runs.sqlite")
    tagged = RunLedger(store, "r1", 1.0, load_prices(), tag="fix round 1")
    live(tagged, sync=provider()).invoke([HumanMessage("q")])
    live(ledger(tmp_path), sync=provider(cost=COST * 3)).invoke([HumanMessage("q")])
    assert [c.tag for c in store.calls("r1")] == ["fix round 1", None]
    assert store.total("r1", "fix round 1") == COST
    assert store.dearest("r1", "fix round 1") == COST
    assert store.total("r1") == pytest.approx(COST * 4)
    assert store.total("r1", "fix round 2") == 0


def test_a_calls_table_without_tags_gets_the_column(tmp_path):
    import sqlite3

    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE calls (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,"
            " at TEXT NOT NULL, model TEXT NOT NULL, prompt_tokens INTEGER NOT NULL,"
            " completion_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL, seconds REAL NOT NULL,"
            " error TEXT)"
        )
        db.execute("INSERT INTO calls VALUES (1, 'r', 'now', 'm', 1, 2, 0.5, 0.1, NULL)")
    db.close()
    store = CallStore(path)
    CallStore(path)  # a second open finds the column
    store.add("r", Call("m", 1, 1, 0.25, 0, tag="t"))
    assert [c.tag for c in store.calls("r")] == [None, "t"]
    assert (store.total("r"), store.total("r", "t")) == (0.75, 0.25)


def _raised_on(response: httpx.Response) -> Exception:
    error = ValueError("the client rejected the answer")
    error.response = response  # type: ignore[attr-defined]
    return error


def test_billed_reads_an_answer_the_client_rejected():
    body = {"usage": {"prompt_tokens": 3, "completion_tokens": 4, "cost": 0.03}}
    assert billed(_raised_on(httpx.Response(200, json=body))) == (3, 4, 0.03, 0, 0)
    assert billed(_raised_on(httpx.Response(200, content=b"<html>"))) == (0, 0, None, 0, 0)
    assert billed(_raised_on(httpx.Response(500, json=body))) is None  # no answer, no bill
    assert billed(TimeoutError()) is None


def test_a_failed_call_with_a_billed_answer_keeps_its_cost(tmp_path):
    led = ledger(tmp_path)
    body = {"usage": {"prompt_tokens": 3, "completion_tokens": 4, "cost": 0.03}}
    led.start(LUNA, max_tokens=20000).fail(_raised_on(httpx.Response(200, content=b"x")))
    led.start(LUNA).fail(_raised_on(httpx.Response(200, json=body)))
    led.start(LUNA).fail(TimeoutError())
    worst = price_of(LUNA, 0, 20000, load_prices())  # above the reserve
    assert worst > load_reserve()
    costs = [(c.cost_usd, c.prompt_tokens, c.error) for c in led.store.calls("r1")]
    assert costs == [(worst, 0, "ValueError"), (0.03, 3, "ValueError"), (0.0, 0, "TimeoutError")]
