"""LangSmith tracing: opt-in, one trace per graph pass tagged with the run id, nothing private sent.

The LangSmith client here talks to a fake session, so no test sends a trace.
"""

import asyncio
import json
import time
from pathlib import Path
from typing import Any, TypedDict

import httpx
import httpx2
import pytest
import requests
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from langsmith import Client
from langsmith.utils import get_env_var
from pydantic import SecretStr

from app.agent.graph import _to_the_end
from app.llm import make_llm, tracing
from app.llm.cost import Call, CallStore, ledger_for
from app.llm.decision import Choice, DecisionClient, Picture
from app.llm.recording import ReplayMiss
from app.llm.tracing import Scrubber, run_tracing, tracing_on
from app.main import create_app
from app.settings import Settings
from tests.test_llm_cost import COST, LUNA, provider

PAPER = Path(__file__).resolve().parents[2] / "docs" / "samples" / "paper-sketch.png"
LANGSMITH_KEY = "sk-test-FAKE-langsmith-0123"
OPENROUTER_KEY = "sk-test-FAKE-openrouter-4567"
PNG_START = "iVBORw0KGgo"  # a PNG file in base64


class Reply:
    status_code = 200
    text = "{}"
    content = b"{}"
    headers: dict[str, str] = {}

    def json(self) -> dict:
        return {}

    def raise_for_status(self) -> None:
        pass


class FakeSession(requests.Session):
    """Keeps every request LangSmith's client would have sent."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[tuple[str, dict[str, Any], str]] = []

    def request(self, method, url, **kwargs):  # type: ignore[override]
        raw = kwargs["data"].decode()
        self.sent.append((method, json.loads(raw), raw))
        return Reply()


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> FakeSession:
    """Every LangSmith client, ours or the environment's default, writes to this session."""
    fake = FakeSession()

    ours = tracing.ScrubbingClient

    def client(**kwargs: Any) -> Client:
        return ours(**kwargs, session=fake, auto_batch_tracing=False)

    def default(**kwargs: Any) -> Client:
        return Client(api_key="x", session=fake, auto_batch_tracing=False)

    monkeypatch.setattr(tracing, "ScrubbingClient", client)
    monkeypatch.setattr(tracing, "_CLIENTS", {})
    monkeypatch.setattr("langsmith.run_trees.get_cached_client", default)
    return fake


def settings(tmp_path: Path, **kwargs: Any) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        openrouter_api_key=SecretStr(OPENROUTER_KEY),
        **kwargs,
    )


def traced(tmp_path: Path, **kwargs: Any) -> Settings:
    key = SecretStr(LANGSMITH_KEY)
    return settings(tmp_path, langsmith_tracing=True, langsmith_api_key=key, **kwargs)


def names(session: FakeSession) -> list[str]:
    return [body["name"] for method, body, _ in session.sent if method == "POST"]


def finished(session: FakeSession, name: str) -> dict[str, Any]:
    """The last update of the named run."""
    (body,) = [b for m, b, _ in session.sent if m == "PATCH" and b.get("name") == name][-1:]
    return body


def read_to_first_question(client: TestClient) -> str:
    upload = {"image": ("paper-sketch.png", PAPER.read_bytes(), "image/png")}
    run_id = client.post("/runs", files=upload).json()["id"]
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if client.get(f"/runs/{run_id}").json()["status"] not in ("queued", "running"):
            return run_id
        time.sleep(0.05)
    raise AssertionError("run did not settle")


def test_tracing_is_off_by_default(tmp_path: Path) -> None:
    s = Settings(_env_file=None)
    assert s.langsmith_tracing is False and s.langsmith_api_key is None
    assert s.langsmith_project == "inkfield"
    assert not tracing_on(s)
    on = traced(tmp_path)
    assert tracing_on(on)
    assert LANGSMITH_KEY not in repr(on) and LANGSMITH_KEY not in on.model_dump_json()


def test_it_needs_both_the_switch_and_a_key(tmp_path: Path) -> None:
    assert not tracing_on(settings(tmp_path, langsmith_tracing=True))
    assert not tracing_on(settings(tmp_path, langsmith_api_key=SecretStr(LANGSMITH_KEY)))


def test_the_test_suite_never_traces_whatever_dot_env_says() -> None:
    assert not tracing_on(Settings())  # the real environment and .env, as the app would read them


@pytest.fixture
def env_tracing(monkeypatch: pytest.MonkeyPatch):
    """The shell asks for tracing; LangSmith caches environment reads, so the cache is cleared."""
    get_env_var.cache_clear()
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    yield
    monkeypatch.delenv("LANGCHAIN_TRACING_V2")
    get_env_var.cache_clear()


def test_a_replayed_run_sends_nothing_unless_tracing_is_on(
    tmp_path: Path, session: FakeSession, env_tracing: None
) -> None:
    for s in (settings(tmp_path), settings(tmp_path, langsmith_tracing=True)):
        with TestClient(create_app(s)) as client:
            read_to_first_question(client)
    assert session.sent == []


def test_the_environment_alone_does_trace_without_the_guard(
    tmp_path: Path, session: FakeSession, env_tracing: None
) -> None:
    """Proves the test above can fail: the same run, outside run_tracing's off switch."""
    node = RunnableLambda(lambda x: x, name="bare")
    node.invoke(1)
    assert names(session) == ["bare"]


def test_a_replayed_run_is_traced_with_its_nodes_and_jev_call(
    tmp_path: Path, session: FakeSession
) -> None:
    s = traced(tmp_path)
    with TestClient(create_app(s)) as client:
        run_id = read_to_first_question(client)
    (jev_row,) = CallStore(s.runs_dir / "runs.sqlite").calls(run_id)

    roots = [b for m, b, _ in session.sent if m == "POST" and b["name"] == "Inkfield run"]
    assert len(roots) == 1
    assert roots[0]["tags"] == [run_id]
    assert roots[0]["extra"]["metadata"]["thread_id"] == run_id
    assert {"read", "read_question"} <= set(names(session))
    ours = {b["session_name"] for _, b, _ in session.sent if "session_name" in b}
    assert ours <= {s.langsmith_project}

    jev = finished(session, "Jev decide")
    usage = jev["extra"]["metadata"]["usage_metadata"]
    assert jev["extra"]["metadata"]["cost_usd"] == pytest.approx(jev_row.cost_usd)
    assert usage["total_cost"] == pytest.approx(jev_row.cost_usd)
    assert (usage["input_tokens"], usage["output_tokens"]) == (
        jev_row.prompt_tokens,
        jev_row.completion_tokens,
    )
    assert jev_row.cost_usd > 0
    assert "[picture omitted]" in json.dumps(
        [b for m, b, _ in session.sent if m == "POST" and b["name"] == "Jev decide"]
    )


def test_nothing_private_is_in_a_trace(tmp_path: Path, session: FakeSession) -> None:
    with TestClient(create_app(traced(tmp_path))) as client:
        read_to_first_question(client)
    assert session.sent
    for _, _, raw in session.sent:
        assert "base64" not in raw and PNG_START not in raw  # the sketch's crops, any way written
        assert LANGSMITH_KEY not in raw and OPENROUTER_KEY not in raw
        assert str(Path.home()) not in raw  # tracebacks and the upload path


def test_a_luna_call_is_traced_with_the_cost_the_ledger_saved(
    tmp_path: Path, session: FakeSession
) -> None:
    for reported in (COST, None):  # the provider's cost, then the price file's
        s = traced(tmp_path / str(reported), model_mode="live")
        ledger = ledger_for(f"run-{reported}", s)
        llm = make_llm(s, ledger=ledger, http_client=httpx.Client(transport=provider(reported)))
        with run_tracing(s, ledger.run_id) as config:
            llm.invoke("hello", config=config)
        (row,) = ledger.store.calls(ledger.run_id)
        run = finished(session, "Inkfield run")
        meta = run["extra"]["metadata"]
        assert row.cost_usd > 0
        assert meta["cost_usd"] == pytest.approx(row.cost_usd)
        assert meta["usage_metadata"]["total_cost"] == pytest.approx(row.cost_usd)
        assert meta["usage_metadata"]["input_tokens"] == row.prompt_tokens
        assert run["tags"] == [ledger.run_id]


def test_a_luna_call_outside_a_traced_run_sends_nothing(
    tmp_path: Path, session: FakeSession
) -> None:
    s = settings(tmp_path, model_mode="live")
    llm = make_llm(s, ledger=None, http_client=httpx.Client(transport=provider()))
    with run_tracing(s, "run-x") as config:
        assert config == {}
        llm.invoke("hello", config=config)
    assert session.sent == []


def test_the_scrubber_drops_images_bytes_keys_and_the_home_path() -> None:
    scrub = Scrubber([OPENROUTER_KEY, "short"])
    home = str(Path.home())
    data = {
        "messages": [
            {"content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}
        ],
        "png": b"\x89PNG",
        "Authorization": f"Bearer {OPENROUTER_KEY}",
        "note": f"key {OPENROUTER_KEY} at {home}/data/up.png and short words",
        "tokens": {"prompt_tokens": 3},
        "raw": "QUJD" * 400,
        "state": [Picture(PAPER.read_bytes())],
    }
    out = scrub(data)
    assert out["messages"][0]["content"][0]["image_url"]["url"] == "[image omitted]"
    assert out["png"] == "[4 bytes omitted]"
    assert out["Authorization"] == "[key]"
    assert out["note"] == "key [key] at ~/data/up.png and short words"
    assert out["tokens"] == {"prompt_tokens": 3}
    assert out["raw"].startswith("[image omitted")
    assert out["state"] == ["[picture omitted]"]
    assert PNG_START not in json.dumps(out)


def test_note_call_outside_a_trace_does_nothing() -> None:
    tracing.note_call(Call(LUNA, 1, 1, 0.1, 0.1))


def _picture_state() -> list[Any]:
    return ["a sketch", Picture(PAPER.read_bytes())]


def _fail_jev(s: Settings, client: DecisionClient, error: type[Exception]) -> None:
    ask = {"q": Choice(instructions="?", options={"a": "A", "b": "B"})}
    node = RunnableLambda(lambda _: client.decide(_picture_state(), ask))
    with run_tracing(s, "run-fail") as config, pytest.raises(error):
        node.invoke({}, config=config)


def test_a_failing_jev_call_sends_no_path_key_or_image(
    tmp_path: Path, session: FakeSession
) -> None:
    folder = Path.home() / "inkfield-no-recordings"  # the miss names this folder in its error
    s = traced(tmp_path, model_mode="replay", recordings_dir=folder)
    _fail_jev(s, DecisionClient(s, ledger=None), ReplayMiss)

    def boom(request: httpx2.Request) -> httpx2.Response:
        raise RuntimeError(f"upstream said {OPENROUTER_KEY} data:image/png;base64,{PNG_START}AAAA")

    live = traced(tmp_path / "live", model_mode="live")
    mock = httpx2.MockTransport(boom)
    _fail_jev(live, DecisionClient(live, ledger=None, transport=mock), RuntimeError)

    errors = [b["error"] for _, b, _ in session.sent if b.get("error")]
    assert errors and any("~/inkfield-no-recordings" in e for e in errors)
    assert any("[key]" in e and "[image omitted]" in e for e in errors)
    for _, _, raw in session.sent:
        assert str(Path.home()) not in raw  # the traceback's file paths too
        assert OPENROUTER_KEY not in raw and LANGSMITH_KEY not in raw
        assert PNG_START not in raw and "base64" not in raw
    jev = json.dumps([b for _, b, _ in session.sent if b.get("name") == "Jev decide"])
    assert "[picture omitted]" in jev


class Pass(TypedDict):
    answer: str


def test_a_luna_call_in_a_node_thread_lands_in_the_runs_trace(
    tmp_path: Path, session: FakeSession
) -> None:
    s = traced(tmp_path, model_mode="live")
    ledger = ledger_for("run-node", s)
    llm = make_llm(s, ledger=ledger, http_client=httpx.Client(transport=provider()))

    async def node(state: Pass) -> Pass:  # as the fix stage: a worker thread, no config passed
        reply = await _to_the_end(lambda: llm.invoke("hello"))
        return {"answer": str(reply.content)}

    graph = StateGraph(Pass)
    graph.add_node("propose", node)
    graph.add_edge(START, "propose")
    graph.add_edge("propose", END)
    compiled = graph.compile()

    async def run() -> None:
        with run_tracing(s, ledger.run_id) as config:
            async for _ in compiled.astream({"answer": ""}, config):
                pass

    asyncio.run(run())
    (row,) = ledger.store.calls(ledger.run_id)
    posts = [b for m, b, _ in session.sent if m == "POST"]
    (root,) = [b for b in posts if b["name"] == "Inkfield run"]
    (luna,) = [b for b in posts if b["run_type"] == "llm"]
    assert [b for b in posts if b.get("parent_run_id") is None] == [root]
    assert luna["trace_id"] == root["trace_id"] and luna["id"] != root["id"]
    done = [b for m, b, _ in session.sent if m == "PATCH" and b["id"] == luna["id"]][-1]
    meta = done["extra"]["metadata"]
    assert row.cost_usd > 0
    assert meta["cost_usd"] == pytest.approx(row.cost_usd)
    assert meta["usage_metadata"]["input_tokens"] == row.prompt_tokens
    assert meta["usage_metadata"]["output_tokens"] == row.completion_tokens
