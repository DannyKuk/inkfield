"""The first recorded proposer call, replayed from the recording. No model call."""

import json
from pathlib import Path

import pytest

from app.fixes.actions import ROUND_KINDS
from app.fixes.answer import RoundLimits
from app.fixes.propose import propose, round_tag
from app.layout import Layout
from app.llm.cost import ledger_for
from app.llm.recording import ReplayMiss
from app.rules.base import check
from tests.replay import replay_settings

FIXTURES = Path(__file__).parent / "fixtures"


# The tool call is a spot that breaks a limit and its reply now says so: re-record the call.
@pytest.mark.xfail(raises=ReplayMiss, strict=True, reason="needs the proposer call re-recorded")
def test_the_recorded_call_replays_with_two_requests_one_tool_call_and_three_proposals(tmp_path):
    paper = Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())
    report = {"passed": False, "rules": [r.to_dict() for r in check(paper)]}
    playtest = json.loads((FIXTURES / "pipeline" / "playtest.json").read_text())[0]
    settings = replay_settings(data_dir=tmp_path)
    out = propose(
        "record",
        1,
        paper,
        check=report,
        playtest=playtest,
        limits=RoundLimits(tool_calls=1),
        settings=settings,
    )
    assert out.stopped is None and out.notes == [] and out.refusals == []
    assert (out.model_calls, out.tool_calls, len(out.proposals)) == (2, 1, 3)
    assert out.cost_usd == pytest.approx(0.00408576)
    calls = ledger_for("record", settings).store.calls("record")
    assert [c.tag for c in calls] == [round_tag(1)] * 2
    assert sum(c.cost_usd for c in calls) == pytest.approx(0.00408576)
    kinds = {a.action for p in out.proposals for a in p.actions}
    assert kinds <= set(ROUND_KINDS[1])
