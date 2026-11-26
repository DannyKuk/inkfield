"""The run's stage trace: each stage's layout version, time and model spend, and the run's total."""

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agent import read_stage
from app.agent.runs import RUNS_DB, PipelineRunner, RunStatus
from app.agent.trace import StageRun
from app.llm.cost import BudgetExceeded, CallStore, ledger_for
from app.settings import Settings
from tests.test_pipeline import answer, start_run, with_runner


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def trace(settings: Settings, run_id: str) -> list[StageRun]:
    return with_runner(settings, lambda runner: _stages(runner, run_id))


async def _stages(runner: PipelineRunner, run_id: str) -> list[StageRun]:
    return runner.stages.list(run_id)


def test_every_stage_run_is_traced_with_its_layout_version_and_round(settings: Settings) -> None:
    run = start_run(settings)
    run = answer(settings, run.id, run.question["interrupt_id"], "move_spawn_b")
    run = answer(settings, run.id, run.question["interrupt_id"], "move_x")
    assert run.status is RunStatus.DONE

    rows = trace(settings, run.id)
    fix_round = ["check", "playtest", "propose_fixes", "approve", "approve", "apply"]
    assert [r.stage for r in rows] == ["read", *fix_round, *fix_round, "check", "playtest", "scene"]
    assert [(r.stage, r.outcome) for r in rows if r.outcome != "done"] == [("approve", "asked")] * 2
    assert [(r.round, r.layout_version) for r in rows] == [
        (None, 1),  # read made version 1
        *[(1, 1)] * 5,
        (1, 2),  # apply made version 2 from the round 1 answer
        *[(2, 2)] * 5,
        (2, 3),
        (3, 3),  # check, playtest and scene of round 3 all worked on version 3
        (3, 3),
        (3, 3),
    ]
    starts = [datetime.fromisoformat(r.started) for r in rows]
    assert starts == sorted(starts)
    assert all(r.seconds >= 0 and r.cost_usd == 0 for r in rows)


def test_a_failed_stage_is_traced(settings: Settings) -> None:
    def boom(node: str, run_id: str, round_no: int) -> None:
        if node == "check":
            raise RuntimeError("rule engine crashed")

    async def body(runner: PipelineRunner) -> str:
        run_id, graph_input = runner.create()
        with pytest.raises(RuntimeError):
            await runner.run(run_id, graph_input)
        return run_id

    run_id = with_runner(settings, body, boom)
    rows = trace(settings, run_id)
    assert [(r.stage, r.outcome, r.layout_version) for r in rows] == [
        ("read", "done", 1),
        ("check", "failed", 1),
    ]


def test_a_run_stopped_by_its_budget_shows_what_it_spent(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A stage that pays for a call and then fails reports nothing to the state: the ledger does."""
    spent = 0.002

    def client(run_id: str, settings: Settings) -> SimpleNamespace:
        return SimpleNamespace(ledger=ledger_for(run_id, settings))

    def pays_then_stops(image, memo, answers, make_client):
        ledger = make_client().ledger
        ledger.start("typesafe/jev-1.14", free=True).finish(1000, 10, cost_usd=spent)
        raise BudgetExceeded("its budget is used up")

    async def no_reading(image: Path) -> None:
        return None

    monkeypatch.setattr(read_stage, "decision_client", client)
    monkeypatch.setattr(read_stage, "read_image", no_reading)
    monkeypatch.setattr(read_stage, "read_upload", pays_then_stops)
    upload = tmp_path / "sketch.png"
    upload.write_bytes(b"not read")

    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create(upload=str(upload))
        with pytest.raises(BudgetExceeded):
            await runner.run(run_id, graph_input)
        return await runner.view(run_id), await runner.state(run_id), runner.history.after(run_id)

    run, state, events = with_runner(settings, body)
    assert run.status is RunStatus.FAILED
    assert state.get("cost_usd", 0.0) == 0.0  # the graph never heard of the call
    assert run.cost_usd == pytest.approx(spent)
    assert CallStore(settings.runs_dir / RUNS_DB).total(run.id) == pytest.approx(spent)
    (row,) = trace(settings, run.id)
    assert (row.stage, row.outcome, row.cost_usd) == ("read", "failed", pytest.approx(spent))
    assert events[-1].event == "error"
