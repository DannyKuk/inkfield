"""The run's stage trace: each stage's layout version, time and model spend, and the run's total."""

import asyncio
import logging
import threading
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent import read_stage
from app.agent.runs import RUNS_DB, PipelineRunner, RunStatus
from app.agent.trace import StageRun
from app.llm.cost import BudgetExceeded, CallStore, ledger_for
from app.main import create_app
from app.settings import Settings
from tests.test_api_events import sample_layout
from tests.test_api_results import finish, start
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
    run = answer(settings, run.id, run.question["interrupt_id"], "stop")
    assert run.status is RunStatus.DONE

    rows = trace(settings, run.id)
    ask = ["check", "playtest", "propose_fixes", "approve", "approve"]
    assert [r.stage for r in rows] == ["read", *ask, "apply", *ask, "apply", *ask, "scene"]
    assert [(r.stage, r.outcome) for r in rows if r.outcome != "done"] == [("approve", "asked")] * 3
    assert [(r.round, r.layout_version) for r in rows] == [
        (None, 1),  # read made version 1
        *[(1, 1)] * 5,
        (1, 2),  # apply made version 2 from the round 1 answer
        *[(2, 2)] * 5,
        (2, 3),
        *[(3, 3)] * 5,  # round 3 worked on version 3; stopping builds the scene from it
        (3, 3),
    ]
    starts = [datetime.fromisoformat(r.started) for r in rows]
    assert starts == sorted(starts)
    assert all(r.seconds >= 0 and r.cost_usd == 0 for r in rows)


def test_a_drawn_run_traces_its_first_check_at_round_1_and_version_1(settings: Settings) -> None:
    async def body(runner: PipelineRunner) -> str:
        run_id, graph_input = runner.create(layout=sample_layout())
        await runner.run(run_id, graph_input)
        return run_id

    run_id = with_runner(settings, body)
    rows = trace(settings, run_id)
    assert [r.stage for r in rows][:3] == ["check", "playtest", "propose_fixes"]  # no read
    assert [(r.round, r.layout_version) for r in rows[:3]] == [(1, 1)] * 3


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

    async def no_reading(image: Path) -> Any:
        return SimpleNamespace(image=None)  # a reading with no picture to keep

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


def test_a_cancelled_stage_is_traced_with_what_it_spent(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    spent, run_ids, paid = 0.003, [], asyncio.Event()

    async def pays_then_hangs(layout, round_no, on_progress):
        ledger_for(run_ids[0], settings).start("luna", free=True).finish(1000, 10, cost_usd=spent)
        paid.set()
        await asyncio.Event().wait()  # the bots "playing" until the cancel

    monkeypatch.setattr("app.agent.playtest_stage.playtest_layout", pays_then_hangs)

    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create()
        run_ids.append(run_id)
        task = asyncio.create_task(runner.run(run_id, graph_input))
        await paid.wait()
        task.cancel()  # what the server's shutdown does to a driver
        with pytest.raises(asyncio.CancelledError):
            await task
        return await runner.view(run_id), runner.stages.list(run_id)

    run, rows = with_runner(settings, body)
    assert run.status is RunStatus.STALLED
    assert [(r.stage, r.outcome) for r in rows] == [
        ("read", "done"),
        ("check", "done"),
        ("playtest", "cancelled"),
    ]
    assert rows[-1].cost_usd == pytest.approx(spent)
    assert sum(r.cost_usd for r in rows) == pytest.approx(run.cost_usd)


JEV_SPENT = 0.0004


@pytest.fixture
def slow_jev(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> Iterator[SimpleNamespace]:
    """An upload whose read pass blocks in a Jev call until `release`; a parked read releases it."""
    jev = SimpleNamespace(
        in_call=threading.Event(), release=threading.Event(), booked=threading.Event()
    )

    def client(run_id: str, settings: Settings) -> SimpleNamespace:
        return SimpleNamespace(ledger=ledger_for(run_id, settings))

    def slow_jev_call(image, memo, answers, make_client):
        ticket = make_client().ledger.start("typesafe/jev-1.14", free=True)
        jev.in_call.set()
        jev.release.wait()
        ticket.finish(1000, 10, cost_usd=JEV_SPENT)
        jev.booked.set()
        return read_stage.ReadResult(None, None, {}, JEV_SPENT, again=True)

    async def no_reading(image: Path) -> Any:
        return SimpleNamespace(image=None)  # a reading with no picture to keep

    class Parked(logging.Handler):  # the node says when it waits for the call after a cancel
        def emit(self, record: logging.LogRecord) -> None:
            jev.release.set()

    monkeypatch.setattr(read_stage, "decision_client", client)
    monkeypatch.setattr(read_stage, "read_image", no_reading)
    monkeypatch.setattr(read_stage, "read_upload", slow_jev_call)
    jev.upload = tmp_path / "sketch.png"
    jev.upload.write_bytes(b"not read")
    parked = Parked(logging.INFO)
    caplog.set_level(logging.INFO, logger="app.agent.graph")
    logging.getLogger("app.agent.graph").addHandler(parked)
    try:
        yield jev
    finally:
        jev.release.set()  # never leave the thread waiting: closing the loop joins it
        logging.getLogger("app.agent.graph").removeHandler(parked)


def assert_late_call_in_the_read(run, rows: list[StageRun]) -> None:
    assert run.status is RunStatus.STALLED
    assert [(r.stage, r.outcome) for r in rows] == [("read", "cancelled")]
    assert run.cost_usd == pytest.approx(JEV_SPENT)
    assert sum(r.cost_usd for r in rows) == pytest.approx(run.cost_usd)


def test_a_jev_call_that_ends_after_the_cancel_counts_in_the_cancelled_read(
    settings: Settings, slow_jev: SimpleNamespace
) -> None:
    """Jev's call runs in a thread a cancel cannot stop: its cost still lands in the read's row."""

    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create(upload=str(slow_jev.upload))
        task = asyncio.create_task(runner.run(run_id, graph_input))
        task.add_done_callback(lambda _: slow_jev.release.set())  # the cancel went on without it
        try:
            assert await asyncio.to_thread(slow_jev.in_call.wait, 30)  # bounds: fail, never hang
            task.cancel()  # what the server's shutdown does to a driver
            assert await asyncio.to_thread(slow_jev.booked.wait, 30)
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            slow_jev.release.set()
        return await runner.view(run_id), runner.stages.list(run_id)

    assert_late_call_in_the_read(*with_runner(settings, body))


def test_a_jev_call_that_ends_after_the_event_stream_closed_counts_in_the_read(
    settings: Settings, slow_jev: SimpleNamespace
) -> None:
    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create(upload=str(slow_jev.upload))
        events = runner.events(run_id, graph_input)
        try:
            async for event, _data in events:
                if event == "progress":  # the read has started
                    break
            assert await asyncio.to_thread(slow_jev.in_call.wait, 30)
            closing = asyncio.create_task(events.aclose())  # what a closed event stream does
            closing.add_done_callback(lambda _: slow_jev.release.set())
            assert await asyncio.to_thread(slow_jev.booked.wait, 30)
            await closing
        finally:
            slow_jev.release.set()
        return await runner.view(run_id), runner.stages.list(run_id)

    assert_late_call_in_the_read(*with_runner(settings, body))


def test_a_scene_built_before_it_kept_its_layout_version_is_still_served(settings) -> None:
    """Older checkpoints have no `layout_version` in the scene: it is the newest version."""
    with TestClient(create_app(settings)) as client:
        run_id, run = start(client)
        assert finish(client, run_id, run)["status"] == "done"
        runner = client.app.state.runner
        real = runner.state

        async def old_shape(run_id: str):
            state = await real(run_id)
            scene = {k: v for k, v in state["scene"].items() if k != "layout_version"}
            return {**state, "scene": scene}

        runner.state = old_shape
        scene = client.get(f"/runs/{run_id}/scene")
        runner.state = real
    assert scene.status_code == 200
    assert scene.json()["layout_version"] == 1  # every answer was "skip"
