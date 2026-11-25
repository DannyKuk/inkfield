"""The pipeline graph with stub stages, its runs table and pause/resume (spike #3's pattern).

No model, bots or Blender run. The async tests are plain functions that call `asyncio.run`
(there is no async pytest plugin); every step opens the graph again on the same SQLite files,
the way a restarted server does.
"""

import asyncio
import sqlite3
from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from app.agent import stubs
from app.agent.graph import SKIP
from app.agent.runs import (
    PipelineRunner,
    RunConflict,
    RunNotFound,
    RunStatus,
    RunStore,
)
from app.layout import Layout
from app.settings import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


class Calls:
    """Counts node bodies (`on_run` hook): a node that runs again on resume shows up twice."""

    def __init__(self) -> None:
        self.nodes: Counter[str] = Counter()
        self.order: list[str] = []

    def __call__(self, node: str, run_id: str, round_no: int) -> None:
        self.nodes[node] += 1
        self.order.append(node)


def with_runner(
    settings: Settings,
    body: Callable[[PipelineRunner], Awaitable[Any]],
    calls: Calls | None = None,
) -> Any:
    """Opens the runner (a new saver and a newly compiled graph), runs `body`, closes it."""

    async def go() -> Any:
        async with PipelineRunner.open(settings, on_run=calls) as runner:
            return await body(runner)

    return asyncio.run(go())


def start_run(settings: Settings, calls: Calls | None = None, sketch: str = "paper-sketch"):
    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create(sketch)
        return await runner.run(run_id, graph_input)

    return with_runner(settings, body, calls)


def answer(settings: Settings, run_id: str, interrupt_id: str, value: str, calls=None):
    return with_runner(settings, lambda runner: runner.answer(run_id, interrupt_id, value), calls)


def test_full_flow_with_stub_stages(settings: Settings) -> None:
    calls = Calls()
    run = start_run(settings, calls)
    assert (run.status, run.stage) == (RunStatus.WAITING, "approve")
    assert calls.order == ["read", "check", "playtest", "propose_fixes", "approve"]
    assert run.question["round"] == 1
    assert [o["id"] for o in run.question["options"]] == ["move_spawn_b", "move_x"]

    run = answer(settings, run.id, run.question["interrupt_id"], "move_spawn_b", calls)
    assert (run.status, run.question["round"]) == (RunStatus.WAITING, 2)
    run = answer(settings, run.id, run.question["interrupt_id"], "move_x", calls)
    # Round 3's playtest is fair, so the run goes on to the scene.
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.nodes["playtest"] == 3  # once per round, never repeated by a resume
    assert calls.nodes["scene"] == 1

    state = with_runner(settings, lambda runner: runner.state(run.id))
    assert state["scene"] == stubs.build_scene(state["layout_versions"][-1]["layout"])
    assert state["playtest"]["fair"] is True
    assert [a["answer"] for a in state["approved"]] == ["move_spawn_b", "move_x"]
    assert state["cost_usd"] == 0.0
    assert [v["version"] for v in state["layout_versions"]] == [1, 2, 3]


def test_stubs_return_the_fixture_layout_and_never_change_it(settings: Settings) -> None:
    run = start_run(settings)
    run = answer(settings, run.id, run.question["interrupt_id"], "move_spawn_b")
    state = with_runner(settings, lambda runner: runner.state(run.id))
    first, second = state["layout_versions"]
    fixture = Layout.model_validate_json(
        (stubs.FIXTURES / "paper-sketch.layout.json").read_text()
    ).model_dump(mode="json")
    assert first["layout"] == fixture  # what was read stays as read
    assert (first["stage"], second["stage"]) == ("read", "apply")
    assert second["layout"]["markers"]["spawn_b"] != fixture["markers"]["spawn_b"]
    Layout.model_validate(second["layout"])  # a valid layout, still inside the map
    assert second["layout"]["walls"] == fixture["walls"]


def test_digital_sketch_is_the_other_sample(settings: Settings) -> None:
    run = start_run(settings, sketch="digital-sketch")
    state = with_runner(settings, lambda runner: runner.state(run.id))
    assert state["layout_versions"][0]["layout"] == stubs.sample_layout("digital-sketch")
    with pytest.raises(ValueError, match="unknown sample"):
        stubs.sample_layout("nope")


def test_skip_changes_nothing(settings: Settings) -> None:
    run = start_run(settings)
    run = answer(settings, run.id, run.question["interrupt_id"], SKIP)
    assert (run.status, run.layout_versions) == (RunStatus.WAITING, 1)


def test_pause_and_resume_survive_a_restart(settings: Settings) -> None:
    """Spike #3's check: the saver is closed in each pause and a new graph resumes the run."""
    calls = Calls()
    paused = start_run(settings, calls)  # first process: runs to the round 1 question, exits
    first_id = paused.question["interrupt_id"]

    def look(runner: PipelineRunner):
        return runner.view(paused.id)

    again = with_runner(settings, look, calls)  # second process: still the same question
    assert again.status is RunStatus.WAITING
    assert again.question == paused.question

    # A stale or wrong interrupt id is refused and nothing runs.
    with pytest.raises(RunConflict, match="no longer pending"):
        answer(settings, paused.id, "not-the-id", "move_x", calls)
    assert calls.nodes["apply"] == 0

    round2 = answer(settings, paused.id, first_id, "move_spawn_b", calls)  # third process
    assert round2.status is RunStatus.WAITING
    assert round2.question["round"] == 2
    assert round2.question["interrupt_id"] != first_id
    with pytest.raises(RunConflict, match="no longer pending"):
        answer(settings, paused.id, first_id, "move_x", calls)  # the round 1 id is dead now

    done = answer(settings, paused.id, round2.question["interrupt_id"], "move_x", calls)
    assert done.status is RunStatus.DONE
    with pytest.raises(RunConflict, match="not waiting"):
        answer(settings, paused.id, first_id, "move_x", calls)

    # The same side effects as the spike: playtest and apply once per round, approve runs
    # again on every resume (code above interrupt() repeats), so it is only asks and records.
    assert calls.nodes["read"] == 1
    assert calls.nodes["playtest"] == 3
    assert calls.nodes["apply"] == 2
    assert calls.nodes["approve"] == 4


def test_runs_table_mirrors_the_run(settings: Settings) -> None:
    run = start_run(settings)
    store = RunStore(settings.runs_dir / "runs.sqlite")
    row = store.get(run.id)
    assert row.status is RunStatus.WAITING
    assert row.stage == "approve"
    assert row.layout_versions == 1
    assert row.cost_usd == 0.0
    assert row.created and row.updated >= row.created

    answer(settings, run.id, run.question["interrupt_id"], "move_spawn_b")
    row = store.get(run.id)
    assert (row.status, row.layout_versions) == (RunStatus.WAITING, 2)

    other = start_run(settings)
    assert [r.id for r in store.list()] == [other.id, run.id]  # newest first
    with pytest.raises(RunNotFound):
        store.get("missing")
    with pytest.raises(ValueError, match="unknown columns"):
        store.update(run.id, nope=1)


def test_runs_table_has_the_agreed_columns(settings: Settings) -> None:
    RunStore(settings.runs_dir / "runs.sqlite")
    with sqlite3.connect(settings.runs_dir / "runs.sqlite") as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(runs)")]
    assert columns == [
        "id",
        "created",
        "updated",
        "status",
        "stage",
        "layout_versions",
        "cost_usd",
        "error",
    ]


def test_a_killed_run_is_stalled_not_running_forever(settings: Settings) -> None:
    """The row says `running` after a hard kill; the checkpoint decides what it really is."""
    run = start_run(settings)
    store = RunStore(settings.runs_dir / "runs.sqlite")
    store.update(run.id, status=RunStatus.RUNNING)  # what a SIGKILL during a stage leaves
    assert store.get(run.id).status is RunStatus.RUNNING

    async def body(runner: PipelineRunner) -> None:
        await runner.reconcile()

    with_runner(settings, body)
    assert store.get(run.id).status is RunStatus.WAITING


def test_a_failed_node_is_recorded_and_the_run_continues_from_its_checkpoint(
    settings: Settings,
) -> None:
    def boom(node: str, run_id: str, round_no: int) -> None:
        if node == "check":
            raise RuntimeError("rule engine crashed")

    ids: list[str] = []

    async def fail_once(runner: PipelineRunner) -> None:
        run_id, graph_input = runner.create()
        ids.append(run_id)
        with pytest.raises(RuntimeError, match="rule engine"):
            await runner.run(run_id, graph_input)
        failed = await runner.view(run_id)
        assert failed.status is RunStatus.FAILED
        assert "rule engine crashed" in failed.error

    with_runner(settings, fail_once, boom)
    run_id = ids[0]
    calls = Calls()
    assert with_runner(settings, lambda r: r.view(run_id)).status is RunStatus.FAILED
    resumed = with_runner(settings, lambda r: r.run(run_id, None), calls)  # from the checkpoint
    assert resumed.status is RunStatus.WAITING
    assert calls.nodes["read"] == 0  # read was checkpointed and is not repeated
    assert calls.order[0] == "check"


def test_one_driver_per_run(settings: Settings) -> None:
    async def body(runner: PipelineRunner) -> None:
        run_id, graph_input = runner.create()
        stream = runner.events(run_id, graph_input)
        await anext(stream)  # the first driver is now active
        with pytest.raises(RunConflict, match="already running"):
            await anext(runner.events(run_id, graph_input))
        assert (await runner.view(run_id)).status is RunStatus.RUNNING
        await stream.aclose()
        with pytest.raises(RunNotFound):
            await runner.view("missing")

    with_runner(settings, body)


def test_events_report_progress_then_the_question(settings: Settings) -> None:
    async def body(runner: PipelineRunner) -> list[tuple[str, Any]]:
        run_id, graph_input = runner.create()
        return [event async for event in runner.events(run_id, graph_input)]

    events = with_runner(settings, body)
    names = [name for name, _ in events]
    assert names[-1] == "question"
    assert {"progress", "stage_finished"} <= set(names)
    finished = [d["stage"] for n, d in events if n == "stage_finished"]
    assert finished == ["read", "check", "playtest", "propose_fixes"]  # approve is still open
    assert events[-1][1].status is RunStatus.WAITING


def test_run_files_live_under_the_data_dir(settings: Settings, tmp_path: Path) -> None:
    start_run(settings)
    assert settings.runs_dir == settings.data_dir / "runs"
    assert sorted(p.name for p in settings.runs_dir.iterdir() if p.suffix == ".sqlite") == [
        "checkpoints.sqlite",
        "runs.sqlite",
    ]
    assert tmp_path in settings.runs_dir.parents
