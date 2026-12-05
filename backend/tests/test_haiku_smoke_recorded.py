"""The first live Haiku 5.5 fix-round call, replayed from its recording. No model call."""

import json
from pathlib import Path

import pytest

from app.fixes.answer import RoundLimits
from app.fixes.propose import propose, response_format
from app.layout import Layout
from app.llm import bind_tools, make_llm
from app.llm.cost import ledger_for
from app.rules.base import check
from tests.replay import replay_settings

FIXTURES = Path(__file__).parent / "fixtures"
HAIKU = {"llm_provider": "anthropic", "model": "claude-haiku-5-5", "anthropic_api_key": "sk-test"}


def test_the_recorded_haiku_call_replays_and_the_ledger_matches_the_provider_usage(tmp_path):
    paper = Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())
    report = {"passed": False, "rules": [r.to_dict() for r in check(paper)]}
    playtest = json.loads((FIXTURES / "pipeline" / "playtest.json").read_text())[0]
    settings = replay_settings(data_dir=tmp_path, **HAIKU)
    out = propose(
        "smoke",
        1,
        paper,
        check=report,
        playtest=playtest,
        limits=RoundLimits(tool_calls=0),
        settings=settings,
    )
    assert out.stopped is None and out.model_calls == 1 and len(out.proposals) == 3
    (call,) = ledger_for("smoke", settings).store.calls("smoke")
    assert (call.prompt_tokens, call.completion_tokens) == (5945, 7352)
    assert (call.cached_tokens, call.cache_write_tokens) == (0, 5941)
    # 4 input at $0.10, 5941 written at $0.125, 7352 output at $0.50 per million
    assert call.cost_usd == pytest.approx((4 * 0.10 + 5941 * 0.125 + 7352 * 0.50) / 1e6)


def test_anthropic_gets_a_none_tool_choice_and_the_bare_answer_schema(tmp_path):
    llm = make_llm(replay_settings(data_dir=tmp_path, **HAIKU), ledger=None)
    bound = bind_tools(llm, [], response_format=response_format(1), tool_choice="none")
    payload = llm._get_request_payload([], **bound.kwargs)  # type: ignore[attr-defined]
    assert payload["tool_choice"] == {"type": "none"}
    assert payload["output_config"]["format"]["schema"]["type"] == "object"
