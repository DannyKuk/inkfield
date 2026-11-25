"""Runs: the `runs` table and a thin driver around the graph, callable from plain Python.

The checkpoint is the truth: status is always rebuilt from it (`aget_state`). The `runs` row is
a mirror for listing runs without loading graph state, rewritten after every stage; a run that
was killed mid-stage keeps `running` in its row until `reconcile()` (or `view()`) fixes it.

The REST/SSE layer (#45, #46) wraps `PipelineRunner`: it runs `events()` in a background task and
keeps the event list; this module has no HTTP, no event bus and no background tasks of its own.
One process only: the "already running" guard lives in memory (docs/decisions/agent-runtime.md).
"""

import sqlite3
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.agent.graph import NodeHook, build_graph
from app.settings import Settings, get_settings

RUNS_DB = "runs.sqlite"
CHECKPOINTS_DB = "checkpoints.sqlite"
SCHEMA = """
-- # not-a-prompt: SQL
CREATE TABLE IF NOT EXISTS runs (
    id              TEXT PRIMARY KEY,
    created         TEXT NOT NULL,
    updated         TEXT NOT NULL,
    status          TEXT NOT NULL,
    stage           TEXT,
    layout_versions INTEGER NOT NULL DEFAULT 0,
    cost_usd        REAL NOT NULL DEFAULT 0,
    error           TEXT
)
"""


class RunStatus(StrEnum):
    QUEUED = "queued"  # row exists, graph not started
    RUNNING = "running"  # a driver in this process is running the graph
    WAITING = "waiting"  # paused on an approval question
    DONE = "done"
    STALLED = "stalled"  # stopped between stages without a question (crash): resume it
    FAILED = "failed"  # a node raised; `error` says what


class RunNotFound(LookupError):
    pass


class RunConflict(Exception):
    """The call does not fit the run's state (not waiting, stale interrupt id, already running)."""


class InvalidAnswer(ValueError):
    """The answer is not one of the question's options (or "skip"); the run is unchanged."""


def _check_answer(question: dict[str, Any], interrupt_id: str, answer: Any) -> None:
    if question["interrupt_id"] != interrupt_id:
        raise RunConflict("answer is for a question that is no longer pending")
    allowed = [option["id"] for option in question["options"]] + [question["skip"]]
    if answer not in allowed:
        raise InvalidAnswer(f"answer must be one of {allowed}")


@dataclass(frozen=True)
class Run:
    id: str
    created: str
    updated: str
    status: RunStatus
    stage: str | None
    layout_versions: int  # how many layouts the run holds (1 = as read); the layouts are in the
    cost_usd: float  # checkpoint, see `PipelineRunner.state()`
    error: str | None
    question: dict[str, Any] | None = None  # set while waiting: {"interrupt_id", "round", ...}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RunStore:
    """The `runs` table. One short-lived connection per call: no state, safe to share."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(SCHEMA)

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(_connect(self.path))

    def create(self, run_id: str | None = None) -> Run:
        run_id = run_id or uuid.uuid4().hex[:12]
        stamp = now()
        with self._db() as db, db:
            db.execute(
                "INSERT INTO runs (id, created, updated, status) VALUES (?, ?, ?, ?)",
                (run_id, stamp, stamp, RunStatus.QUEUED),
            )
        return self.get(run_id)

    def update(self, run_id: str, **fields: Any) -> None:
        columns = {"status", "stage", "layout_versions", "cost_usd", "error"}
        if not fields.keys() <= columns:
            raise ValueError(f"unknown columns {sorted(fields.keys() - columns)}")
        sets = ", ".join(f"{name} = ?" for name in (*fields, "updated"))
        with self._db() as db, db:
            db.execute(f"UPDATE runs SET {sets} WHERE id = ?", (*fields.values(), now(), run_id))

    def get(self, run_id: str) -> Run:
        with self._db() as db:
            row = db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise RunNotFound(run_id)
        return _run(row)

    def list(self) -> list[Run]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM runs ORDER BY created DESC, rowid DESC").fetchall()
        return [_run(row) for row in rows]


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def _run(row: sqlite3.Row) -> Run:
    return Run(**{**dict(row), "status": RunStatus(row["status"])})


def _config(run_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": run_id}}  # run id = thread id


class PipelineRunner:
    def __init__(self, graph: CompiledStateGraph, store: RunStore) -> None:
        self.graph = graph
        self.store = store
        self._active: set[str] = set()  # runs with a driver in this process

    @classmethod
    @asynccontextmanager
    async def open(
        cls, settings: Settings | None = None, on_run: NodeHook | None = None
    ) -> AsyncIterator[PipelineRunner]:
        """Opens the runs table and the checkpointer in `<data_dir>/runs/`, compiles the graph."""
        folder = (settings or get_settings()).runs_dir
        store = RunStore(folder / RUNS_DB)
        async with AsyncSqliteSaver.from_conn_string(str(folder / CHECKPOINTS_DB)) as saver:
            yield cls(build_graph(saver, on_run), store)

    # -- reading ---------------------------------------------------------------------------
    async def state(self, run_id: str) -> dict[str, Any]:
        """The graph state of a run from its checkpoint (`{}` before the first stage)."""
        self.store.get(run_id)
        return (await self.graph.aget_state(_config(run_id))).values

    async def view(self, run_id: str) -> Run:
        """The run with its true status (from the checkpoint); the row is brought in line."""
        return (await self._truth(run_id, running=run_id in self._active))[0]

    async def _truth(self, run_id: str, running: bool) -> tuple[Run, Any]:
        """The run rebuilt from its checkpoint, and the snapshot it was built from."""
        row = self.store.get(run_id)
        snap = await self.graph.aget_state(_config(run_id))
        values = snap.values
        question = None
        if running:
            status = RunStatus.RUNNING
        elif snap.interrupts:
            status = RunStatus.WAITING
            pending = snap.interrupts[0]
            question = {"interrupt_id": pending.id, **pending.value}
        elif snap.next:  # stopped between stages: a failed node, or a crash
            status = RunStatus.FAILED if row.status is RunStatus.FAILED else RunStatus.STALLED
        elif values:
            status = RunStatus.DONE
        else:
            status = RunStatus.FAILED if row.status is RunStatus.FAILED else RunStatus.QUEUED
        stage = row.stage
        if status is RunStatus.WAITING:
            stage = "approve"
        versions = len(values.get("layout_versions", []))
        cost = values.get("cost_usd", 0.0)
        error = row.error if status is RunStatus.FAILED else None
        if (status, stage, versions, cost, error) != (
            row.status,
            row.stage,
            row.layout_versions,
            row.cost_usd,
            row.error,
        ):
            self.store.update(
                run_id,
                status=status,
                stage=stage,
                layout_versions=versions,
                cost_usd=cost,
                error=error,
            )
        run = Run(
            id=run_id,
            created=row.created,
            updated=row.updated,
            status=status,
            stage=stage,
            layout_versions=versions,
            cost_usd=cost,
            error=error,
            question=question,
        )
        return run, snap

    async def reconcile(self) -> None:
        """At startup: rows left `running` by a crash become `stalled` (or `waiting`/`done`)."""
        for run in self.store.list():
            if run.status in (RunStatus.RUNNING, RunStatus.QUEUED):
                await self.view(run.id)

    # -- driving ---------------------------------------------------------------------------
    def create(self, sketch: str = "paper-sketch") -> tuple[str, dict[str, Any]]:
        """A new run: its row and the graph input. Nothing runs until `events(run_id, input)`."""
        return self.store.create().id, {"sketch": sketch}

    async def events(
        self, run_id: str, graph_input: dict[str, Any] | Command | None
    ) -> AsyncIterator[tuple[str, Any]]:
        """Runs the graph until it pauses or finishes, yielding (event, data).

        Events: `progress` (a node's own data), `stage_finished`, then `question` (the run
        waits) or `finished`. A node that raises marks the run `failed` and re-raises.

        `graph_input` must fit the run, checked here under the single-driver guard (so a late or
        double request cannot slip through between a check and the run): `create()`'s input
        only for a run that has not started, `resume_input()`'s Command only while the run waits
        on that very question, None only to continue a stalled or failed run. `RunConflict` or
        `InvalidAnswer` otherwise; nothing runs and the state is untouched.
        """
        if run_id in self._active:
            raise RunConflict("run is already running")
        self._active.add(run_id)  # no await since the check above: a double call cannot pass
        try:
            run, snap = await self._truth(run_id, running=False)
            self._fits(run, snap, graph_input)
            self.store.update(run_id, status=RunStatus.RUNNING, error=None)
            async for part in self.graph.astream(
                graph_input,
                _config(run_id),
                stream_mode=["updates", "custom"],
                durability="sync",  # checkpoint written before the next step: SIGKILL-safe
                version="v2",
            ):
                if part["type"] == "custom":
                    yield "progress", part["data"]
                    continue
                for node in part["data"]:
                    if node == "__interrupt__":
                        continue
                    self.store.update(run_id, stage=node)
                    yield "stage_finished", {"stage": node}
        except RunConflict, InvalidAnswer, RunNotFound:
            raise  # refused before anything ran
        except Exception as error:
            self.store.update(
                run_id, status=RunStatus.FAILED, error=f"{type(error).__name__}: {error}"
            )
            raise
        finally:
            self._active.discard(run_id)
        run = await self.view(run_id)
        yield ("question" if run.status is RunStatus.WAITING else "finished"), run

    @staticmethod
    def _fits(run: Run, snap: Any, graph_input: dict[str, Any] | Command | None) -> None:
        if isinstance(graph_input, Command):
            if run.status is not RunStatus.WAITING or run.question is None:
                raise RunConflict(f"run is {run.status}, not waiting for an answer")
            resume = graph_input.resume
            if not isinstance(resume, dict) or len(resume) != 1:
                raise RunConflict("an answer must name the question it answers")
            ((interrupt_id, answer),) = resume.items()
            _check_answer(run.question, interrupt_id, answer)
        elif graph_input is None:
            if run.status not in (RunStatus.STALLED, RunStatus.FAILED) or not snap.next:
                raise RunConflict(f"run is {run.status}, there is nothing to continue")
        elif snap.values:  # a start input would overwrite the run's layout versions
            raise RunConflict(f"run is {run.status}, it has already started")

    async def run(self, run_id: str, graph_input: dict[str, Any] | Command | None) -> Run:
        """`events()` consumed to the end; returns the run (waiting or done)."""
        async for _ in self.events(run_id, graph_input):
            pass
        return await self.view(run_id)

    def resume_input(self, run: Run, interrupt_id: str, answer: Any) -> Command:
        """The `Command` that answers one question. It carries the question's id, so it only
        works while the run still waits on that question (`events()` checks again)."""
        if run.status is not RunStatus.WAITING or run.question is None:
            raise RunConflict(f"run is {run.status}, not waiting for an answer")
        _check_answer(run.question, interrupt_id, answer)
        return Command(resume={interrupt_id: answer})

    async def answer(self, run_id: str, interrupt_id: str, answer: Any) -> Run:
        """Answers the pending question and runs on to the next pause or the end."""
        command = self.resume_input(await self.view(run_id), interrupt_id, answer)
        return await self.run(run_id, command)
