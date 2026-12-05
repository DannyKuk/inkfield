"""One call path, three providers: per-call choice, replay at $0, cache marks, cached tokens."""

import asyncio
import json
import sqlite3
from pathlib import Path

import httpx
import httpx2
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from app.llm import bind_tools, make_llm
from app.llm.cost import CallStore, RunLedger, billed, load_prices, price_of, usage_from_body
from app.llm.factory import ProviderRefused, join_user_messages
from app.llm.recording import Cassette, record_transport
from app.settings import Settings
from tests.test_llm_factory import settings

LUNA = "openai/gpt-6-luna"
HAIKU = "claude-haiku-5-5"
LOCAL = "local-model"


def openai_answer(model: str) -> dict:
    usage = {
        "prompt_tokens": 120,
        "completion_tokens": 8,
        "total_tokens": 128,
        "prompt_tokens_details": {"cached_tokens": 100},
    }
    message = {"role": "assistant", "content": "answer"}
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        "usage": usage,
    }


def claude_answer(blocks: list[dict] | None = None) -> dict:
    usage = {
        "input_tokens": 20,
        "output_tokens": 8,
        "cache_read_input_tokens": 100,
        "cache_creation_input_tokens": 0,
    }
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": HAIKU,
        "content": blocks or [{"type": "text", "text": "answer"}],
        "stop_reason": "tool_use" if blocks else "end_turn",
        "usage": usage,
    }


class Provider:
    """How to record and replay one provider against a canned answer."""

    def __init__(self, name: str, model: str, lib, answer) -> None:
        self.name, self.model, self.lib, self.answer = name, model, lib, answer

    def inner(self, bodies: list[dict]):
        def handle(request):
            bodies.append(json.loads(request.content))
            return self.lib.Response(200, json=self.answer(self.model))

        return self.lib.MockTransport(handle)

    def cfg(self, mode: str, folder: Path) -> Settings:
        return settings(
            llm_provider=self.name,
            model=self.model,
            model_mode=mode,
            recordings_dir=folder,
            **({"openrouter_api_key": None, "anthropic_api_key": None} if mode == "replay" else {}),
        )

    def recorder(self, folder: Path, bodies: list[dict]):
        transport = record_transport(Cassette(folder), self.inner(bodies), lib=self.lib)
        return make_llm(
            self.cfg("record", folder),
            ledger=None,
            http_client=self.lib.Client(transport=transport),
        )


PROVIDERS = [
    Provider("openrouter", LUNA, httpx, openai_answer),
    Provider("lmstudio", LOCAL, httpx, openai_answer),
    Provider("anthropic", HAIKU, httpx2, lambda model: claude_answer()),
]
PROVIDER_IDS = [p.name for p in PROVIDERS]


def ledger(tmp_path: Path) -> RunLedger:
    return RunLedger(CallStore(tmp_path / "calls.sqlite"), "r1", 1.0)


@pytest.mark.parametrize("p", PROVIDERS, ids=PROVIDER_IDS)
def test_replay_per_provider_for_zero_dollars(tmp_path, p):
    messages = [SystemMessage("rules"), HumanMessage("question")]
    bodies: list[dict] = []
    assert p.recorder(tmp_path, bodies).invoke(messages).content == "answer"
    assert len(bodies) == 1
    led = ledger(tmp_path)
    llm = make_llm(p.cfg("replay", tmp_path), ledger=led)  # no key, no network
    assert llm.invoke(messages).content == "answer"
    assert asyncio.run(llm.ainvoke(messages)).content == "answer"
    assert len(bodies) == 1  # replay did not reach the provider
    first, second = led.store.calls("r1")
    assert first.model == second.model == p.model
    assert first.cached_tokens == 100


def test_cached_tokens_are_logged_with_the_price_of_a_hit(tmp_path):
    p = PROVIDERS[2]
    p.recorder(tmp_path, []).invoke([HumanMessage("q")])
    led = ledger(tmp_path)
    make_llm(p.cfg("replay", tmp_path), ledger=led).invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert (call.prompt_tokens, call.cached_tokens, call.cache_write_tokens) == (120, 100, 0)
    assert call.cost_usd == pytest.approx((20 * 0.10 + 100 * 0.01 + 8 * 0.50) / 1_000_000)
    openrouter = PROVIDERS[0]
    openrouter.recorder(tmp_path / "or", []).invoke([HumanMessage("q")])
    led = ledger(tmp_path / "or")
    make_llm(openrouter.cfg("replay", tmp_path / "or"), ledger=led).invoke([HumanMessage("q")])
    assert led.store.calls("r1")[0].cached_tokens == 100


def test_local_model_is_free_and_logged(tmp_path):
    p = PROVIDERS[1]
    p.recorder(tmp_path, []).invoke([HumanMessage("q")])
    led = ledger(tmp_path)
    make_llm(p.cfg("replay", tmp_path), ledger=led).invoke([HumanMessage("q")])
    (call,) = led.store.calls("r1")
    assert (call.cost_usd, call.cached_tokens) == (0.0, 100)


def test_provider_and_model_are_chosen_per_call():
    base = settings(model_mode="live")  # openrouter, Luna
    claude = make_llm(base, ledger=None, provider="anthropic", model=HAIKU)
    assert isinstance(claude, ChatAnthropic) and claude.model == HAIKU
    local = make_llm(base, ledger=None, provider="lmstudio", model=LOCAL)
    assert isinstance(local, ChatOpenAI) and local.model_name == LOCAL
    luna = make_llm(base, ledger=None)
    assert luna.model_name == LUNA  # the settings are not changed by a call's choice
    assert base.llm_provider == "openrouter" and base.model == LUNA


def test_local_model_is_free_when_chosen_per_call(tmp_path):
    base = settings(model_mode="replay", recordings_dir=tmp_path)
    bodies: list[dict] = []
    PROVIDERS[1].recorder(tmp_path, bodies).invoke([HumanMessage("q")])
    led = ledger(tmp_path)
    make_llm(base, ledger=led, provider="lmstudio", model=LOCAL).invoke([HumanMessage("q")])
    assert led.store.calls("r1")[0].cost_usd == 0.0


def test_lmstudio_address_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("LMSTUDIO_BASE_URL", "http://studio.local:4321/v1")
    cfg = Settings(_env_file=None, llm_provider="lmstudio", model=LOCAL, model_mode="live")
    assert make_llm(cfg, ledger=None).openai_api_base == "http://studio.local:4321/v1"


def test_anthropic_request_marks_the_repeated_part_for_the_cache(tmp_path):
    bodies: list[dict] = []
    PROVIDERS[2].recorder(tmp_path, bodies).invoke([SystemMessage("rules"), HumanMessage("ask")])
    (body,) = bodies
    assert body["system"] == [
        {"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}
    ]
    (message,) = body["messages"]
    assert message["content"][-1]["cache_control"] == {"type": "ephemeral"}


def test_anthropic_marks_land_on_the_system_the_stable_part_and_the_round(tmp_path):
    bodies: list[dict] = []
    messages = [SystemMessage("rules"), HumanMessage("map"), HumanMessage("round")]
    PROVIDERS[2].recorder(tmp_path, bodies).invoke(messages)
    (body,) = bodies
    mark = {"type": "ephemeral"}
    assert body["system"][-1]["cache_control"] == mark
    (message,) = body["messages"]  # the two user messages arrive as one with two blocks
    stable, last = message["content"]
    assert (stable["text"], stable["cache_control"]) == ("map", mark)
    assert (last["text"], last["cache_control"]) == ("round", mark)
    assert json.dumps(body).count("cache_control") == 3 <= 4


def test_a_billed_answer_is_priced_from_its_tokens(tmp_path):
    prices = load_prices()
    anthropic_body = claude_answer()["usage"]
    assert usage_from_body({"usage": anthropic_body}) == (120, 8, None, 100, 0)
    written = {"input_tokens": 5, "output_tokens": 2, "cache_creation_input_tokens": 30}
    assert usage_from_body({"usage": written}) == (35, 2, None, 0, 30)
    openai_body = openai_answer(LUNA)["usage"]
    assert usage_from_body({"usage": {**openai_body, "cost": 0.5}}) == (120, 8, 0.5, 100, 0)
    cost = price_of(HAIKU, 120, 8, prices, 100, 0)
    assert cost == pytest.approx((20 * 0.10 + 100 * 0.01 + 8 * 0.50) / 1_000_000)
    for body, model, expected in [
        (claude_answer(), HAIKU, cost),
        (openai_answer(LUNA), LUNA, price_of(LUNA, 120, 8, prices, 100, 0)),
    ]:
        error = RuntimeError("cut")
        error.response = httpx.Response(200, json=body)  # type: ignore[attr-defined]
        led = ledger(tmp_path / model.replace("/", "_"))
        led.start(model, max_tokens=128_000).fail(error)
        (call,) = led.store.calls("r1")
        assert (call.prompt_tokens, call.completion_tokens) == (120, 8)
        assert call.cached_tokens == 100
        assert call.cost_usd == pytest.approx(expected)
        assert call.cost_usd < 0.001  # not the worst case of the token limit


def test_lmstudio_gets_one_user_message_in_place_of_two_in_a_row(tmp_path):
    messages = [SystemMessage("rules"), HumanMessage("map"), HumanMessage("round")]
    local, other = [], []
    PROVIDERS[1].recorder(tmp_path / "lm", local).invoke(messages)
    PROVIDERS[0].recorder(tmp_path / "or", other).invoke(messages)
    assert local[0]["messages"] == [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "map\n\nround"},
    ]
    assert [m["role"] for m in other[0]["messages"]] == ["system", "user", "user"]  # unchanged


def test_joining_leaves_other_turns_alone():
    image = {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}
    turns = [
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
        {"role": "user", "content": [{"type": "text", "text": "c"}]},
        {"role": "user", "content": "d"},
        image,
        {"role": "user", "content": "e"},
    ]
    assert join_user_messages(turns) == [
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
        {"role": "user", "content": "c\n\nd"},
        image,
        {"role": "user", "content": "e"},
    ]


@tool
def probe(x: int) -> int:
    """Probe."""
    return x


def test_anthropic_tool_turn_records_and_replays_with_ids_scrubbed(tmp_path):
    call = [{"type": "tool_use", "id": "toolu_RANDOM1", "name": "probe", "input": {"x": 2}}]
    answers = iter([claude_answer(call), claude_answer()])
    bodies: list[dict] = []

    def handle(request):
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=next(answers))

    p = PROVIDERS[2]
    transport = record_transport(Cassette(tmp_path), httpx2.MockTransport(handle), lib=httpx2)
    llm = make_llm(
        p.cfg("record", tmp_path), ledger=None, http_client=httpx2.Client(transport=transport)
    )
    messages = [SystemMessage("rules"), HumanMessage("go")]
    reply = bind_tools(llm, [probe]).invoke(messages)
    messages += [reply, ToolMessage("2", tool_call_id=reply.tool_calls[0]["id"])]
    assert bind_tools(llm, [probe]).invoke(messages).content == "answer"

    replay = bind_tools(make_llm(p.cfg("replay", tmp_path), ledger=None), [probe])
    again = replay.invoke(messages[:2])
    assert again.tool_calls[0]["name"] == "probe" and again.tool_calls[0]["args"] == {"x": 2}
    assert (
        replay.invoke(
            [*messages[:2], again, ToolMessage("2", tool_call_id=again.tool_calls[0]["id"])]
        ).content
        == "answer"
    )
    assert "toolu_RANDOM1" not in "".join(f.read_text() for f in tmp_path.rglob("*.json"))


def test_cache_prices_of_haiku():
    prices = load_prices()
    # 20 plain, 100 read, 30 written, 8 out
    cost = price_of(HAIKU, 150, 8, prices, cached=100, cache_write=30)
    assert cost == pytest.approx((20 * 0.10 + 100 * 0.01 + 30 * 0.125 + 8 * 0.50) / 1_000_000)
    long = price_of(HAIKU, 200_000, 0, prices, cached=100_000, cache_write=50_000)
    assert long == pytest.approx((50_000 * 0.50 + 100_000 * 0.05 + 50_000 * 0.625) / 1_000_000)
    assert price_of(HAIKU, 1000, 0, prices) == price_of(HAIKU, 1000, 0, prices, cached=0)
    luna = price_of(LUNA, 1000, 0, prices, cached=500)  # unpriced cache: charged as input
    assert luna == price_of(LUNA, 1000, 0, prices)


def test_a_calls_table_from_before_the_cache_columns_is_upgraded(tmp_path):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE calls (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,"
            " at TEXT NOT NULL, model TEXT NOT NULL, prompt_tokens INTEGER NOT NULL,"
            " completion_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL, seconds REAL NOT NULL,"
            " error TEXT, tag TEXT)"
        )
        db.execute("INSERT INTO calls VALUES (1, 'r', 'now', 'm', 1, 1, 0.1, 0.1, NULL, NULL)")
    store = CallStore(path)
    (old,) = store.calls("r")
    assert (old.cached_tokens, old.cache_write_tokens) == (0, 0)


def test_claude_cli_gets_the_model_chosen_per_call():
    base = settings(model_mode="live", llm_provider="claude-cli")
    assert make_llm(base, ledger=None, model="sonnet").model == "sonnet"
    assert make_llm(base, ledger=None).model is None  # MODEL is another provider's id


def test_an_unknown_provider_is_refused_not_returned_as_none():
    with pytest.raises(ProviderRefused, match="antropic"):
        make_llm(settings(model_mode="live"), ledger=None, provider="antropic")


@pytest.mark.parametrize("lib", [httpx, httpx2], ids=["httpx", "httpx2"])
def test_a_billed_answer_is_seen_from_either_http_library(lib):
    error = RuntimeError("cut")
    error.response = lib.Response(200, json=claude_answer())  # type: ignore[attr-defined]
    assert billed(error) == (120, 8, None, 100, 0)  # input 20 + cache read 100
    error.response = lib.Response(500, json={})  # type: ignore[attr-defined]
    assert billed(error) is None
