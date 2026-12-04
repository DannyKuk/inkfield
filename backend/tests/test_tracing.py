"""LangSmith tracing: opt-in, one trace per graph pass tagged with the run id, nothing private sent.

The LangSmith client here talks to a fake session, so no test sends a trace.
"""

import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import requests
from fastapi.testclient import TestClient
from langsmith import Client
from pydantic import SecretStr

from app.llm import make_llm, tracing
from app.llm.cost import Call, CallStore, ledger_for
from app.llm.tracing import Scrubber, run_tracing, tracing_on
from app.main import create_app
from app.settings import Settings
from tests.test_llm_cost import COST, LUNA, provider

PAPER = Path(__file__).resolve().parents[2] / "docs" / "samples" / "paper-sketch.png"
LANGSMITH_KEY = "sk-test-FAKE-langsmith-0123"
OPENROUTER_KEY = "sk-test-FAKE-openrouter-4567"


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

    def client(**kwargs: Any) -> Client:
        return Client(**kwargs, session=fake, auto_batch_tracing=False)

    monkeypatch.setattr(tracing, "Client", client)
    monkeypatch.setattr(tracing, "_CLIENTS", {})
    monkeypatch.setattr("langsmith.run_trees.get_cached_client", lambda **kw: client(api_key="x"))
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


def test_a_replayed_run_sends_nothing_unless_tracing_is_on(
    tmp_path: Path, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")  # the environment alone must not trace
    for s in (settings(tmp_path), settings(tmp_path, langsmith_tracing=True)):
        with TestClient(create_app(s)) as client:
            read_to_first_question(client)
    assert session.sent == []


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


def test_nothing_private_is_in_a_trace(tmp_path: Path, session: FakeSession) -> None:
    with TestClient(create_app(traced(tmp_path))) as client:
        read_to_first_question(client)
    assert session.sent
    for _, _, raw in session.sent:
        assert "base64" not in raw  # the sketch's crops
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
    }
    out = scrub(data)
    assert out["messages"][0]["content"][0]["image_url"]["url"] == "[image omitted]"
    assert out["png"] == "[4 bytes omitted]"
    assert out["Authorization"] == "[key]"
    assert out["note"] == "key [key] at ~/data/up.png and short words"
    assert out["tokens"] == {"prompt_tokens": 3}
    assert out["raw"].startswith("[image omitted")


def test_note_call_outside_a_trace_does_nothing() -> None:
    tracing.note_call(Call(LUNA, 1, 1, 0.1, 0.1))
