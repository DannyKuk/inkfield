"""LLM factory: provider selection, structured output and tool binding. No network, no model."""

import json

import httpx
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.llm import ProviderRefused, bind_tools, make_llm, structured
from app.llm.claude_cli import ClaudeCliChat
from app.settings import Settings

KEYS = {"openrouter_api_key": "sk-test-FAKE-or", "anthropic_api_key": "sk-test-FAKE-an"}


def settings(**kw) -> Settings:
    return Settings(_env_file=None, **{**KEYS, **kw})


class Fix(BaseModel):
    note: str


@tool
def probe(x: int) -> int:
    """Probe."""
    return x


def test_openrouter_is_default():
    llm = make_llm(settings(), ledger=None)
    assert isinstance(llm, ChatOpenAI)
    assert llm.openai_api_base == "https://openrouter.ai/api/v1"
    assert llm.model_name == "openai/gpt-6-luna"
    assert not llm.use_responses_api


def test_openrouter_needs_key():
    with pytest.raises(ProviderRefused):
        make_llm(settings(openrouter_api_key=None, model_mode="live"), ledger=None)


def test_anthropic():
    llm = make_llm(
        settings(llm_provider="anthropic", model_mode="live", model="claude-x"), ledger=None
    )
    assert isinstance(llm, ChatAnthropic)


def test_lmstudio_uses_local_url():
    llm = make_llm(
        settings(llm_provider="lmstudio", lmstudio_base_url="http://h:1/v1"), ledger=None
    )
    assert isinstance(llm, ChatOpenAI)
    assert llm.openai_api_base == "http://h:1/v1"


def test_claude_cli_refused_in_production():
    with pytest.raises(ProviderRefused):
        make_llm(settings(llm_provider="claude-cli", app_env="production"), ledger=None)
    assert isinstance(make_llm(settings(llm_provider="claude-cli"), ledger=None), ClaudeCliChat)


def _capturing_client(bodies: list[dict], content: str) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        message = {"role": "assistant", "content": content}
        return httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            },
        )

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_lmstudio_sends_the_reasoning_effort_only_when_set():
    bodies: list[dict] = []
    client = _capturing_client(bodies, "ok")
    for effort in ("low", "high", "none", None):
        cfg = settings(llm_provider="lmstudio", lmstudio_reasoning_effort=effort)
        make_llm(cfg, http_client=client, ledger=None, max_tokens=8192).invoke([HumanMessage("q")])
    assert [b.get("reasoning_effort") for b in bodies] == ["low", "high", "none", None]
    assert bodies[0]["model"] == "openai/gpt-6-luna" and 8192 in bodies[0].values()


def test_openrouter_structured_and_tools_are_strict():
    bodies: list[dict] = []
    llm = make_llm(settings(), http_client=_capturing_client(bodies, '{"note": "ok"}'), ledger=None)
    out = structured(llm, Fix).invoke([HumanMessage("q")])
    assert out["parsed"] == Fix(note="ok")
    assert bodies[0]["response_format"]["json_schema"]["strict"] is True
    bind_tools(llm, [probe]).invoke([HumanMessage("q")])
    assert bodies[1]["tools"][0]["function"]["strict"] is True


def test_claude_cli_structured_with_fake_runner():
    calls = []

    def runner(argv, stdin):
        calls.append((argv, stdin))
        return json.dumps({"structured_output": {"note": "hi"}})

    llm = ClaudeCliChat(runner=runner)
    out = structured(llm, Fix).invoke([HumanMessage("q")])
    assert out["parsed"] == Fix(note="hi")
    assert "--json-schema" in calls[0][0]
    assert "q" in calls[0][1]
    with pytest.raises(NotImplementedError):
        bind_tools(llm, [probe])
