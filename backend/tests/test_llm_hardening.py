"""LLM factory details: request body, kwargs merging, claude-cli lockdown. No network."""

import json
import subprocess

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.llm import ProviderRefused, bind_tools, make_llm
from app.llm.claude_cli import ClaudeCliChat, run_claude
from tests.test_llm_factory import Fix, _capturing_client, probe, settings


def test_openrouter_request_has_no_retries_and_asks_for_usage():
    bodies: list[dict] = []
    llm = make_llm(settings(), http_client=_capturing_client(bodies, "hi"), ledger=None)
    assert llm.max_retries == 0
    llm.invoke([HumanMessage("q")])
    assert bodies[0]["usage"] == {"include": True}


def test_kwargs_override_and_merge():
    llm = make_llm(settings(), max_retries=2, extra_body={"x": 1}, ledger=None)
    assert llm.max_retries == 2
    assert llm.extra_body == {"usage": {"include": True}, "x": 1}


def test_anthropic_model_id_and_missing_key():
    llm = make_llm(
        settings(llm_provider="anthropic", model_mode="live", model="claude-x"), ledger=None
    )
    assert llm.model == "claude-x"
    with pytest.raises(ProviderRefused):
        make_llm(
            settings(llm_provider="anthropic", model_mode="live", anthropic_api_key=None),
            ledger=None,
        )


def test_anthropic_model_override_wins_over_settings():
    llm = make_llm(
        settings(llm_provider="anthropic", model_mode="live", model="claude-x"),
        model="claude-y",
        ledger=None,
    )
    assert llm.model == "claude-y"


def test_bind_tools_with_response_format_shape():
    bodies: list[dict] = []
    llm = make_llm(settings(), http_client=_capturing_client(bodies, '{"note": "ok"}'), ledger=None)
    bind_tools(llm, [probe], response_format=Fix).invoke([HumanMessage("q")])
    assert bodies[0]["tools"][0]["function"]["strict"] is True
    assert bodies[0]["response_format"]["json_schema"]["strict"] is True


def test_claude_cli_argv_is_locked_down_and_system_goes_to_flag():
    seen = []

    def runner(argv, stdin):
        seen.append((argv, stdin))
        return json.dumps({"result": "ok"})

    ClaudeCliChat(runner=runner).invoke([SystemMessage("be brief"), HumanMessage("q")])
    argv, stdin = seen[0]
    assert argv[argv.index("--tools") + 1] == ""
    assert "--no-session-persistence" in argv
    assert "--strict-mcp-config" in argv
    assert "--mcp-config" not in argv
    assert argv[argv.index("--system-prompt") + 1] == "be brief"
    assert "be brief" not in stdin


def test_claude_cli_is_error_raises():
    llm = ClaudeCliChat(runner=lambda a, s: json.dumps({"is_error": True}))
    with pytest.raises(RuntimeError):
        llm.invoke([HumanMessage("q")])


def test_run_claude_strips_key_and_reports_failure(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-FAKE")
    monkeypatch.setenv("APP_ENV", "test")
    envs = []
    code = {"value": 0}

    def fake_run(argv, **kw):
        envs.append(kw["env"])
        return subprocess.CompletedProcess(argv, code["value"], stdout="out", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert run_claude(["claude"], "x") == "out"
    assert "ANTHROPIC_API_KEY" not in envs[0]
    code["value"] = 1
    with pytest.raises(RuntimeError):
        run_claude(["claude"], "x")


def test_run_claude_refuses_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError):
        run_claude(["claude"], "x")
