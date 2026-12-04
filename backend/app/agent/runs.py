"""Runs: the `runs` table and a thin driver around the graph. One process only (in-memory guard)."""

import asyncio
import logging
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import ExitStack, aclosing, asynccontextmanager, closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.agent.edit import kept_outside
from app.agent.graph import NodeHook, build_graph
from app.agent.history import EDITED, EventLog
from app.agent.plain_errors import plain_message
from app.agent.read_stage import ANSWER_CHECKS
from app.agent.state import LayoutVersion, PipelineState
from app.agent.trace import Outcome, StageLog, StageRun
from app.layout import Layout
from app.llm.cost import CallStore
from app.llm.tracing import run_tracing
from app.memory.service import FixMemory
from app.settings import Settings, get_settings

log = logging.getLogger(__name__)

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
    error           TEXT,
    fix_rounds      TEXT,
    model_mode      TEXT
)
"""


class RunStatus(StrEnum):
    QUEUED = "queued"  # row exists, graph not started
    RUNNING = "running"  # a driver in this process is running the graph
    WAITING = "waiting"  # paused on a question
    DONE = "done"
    STALLED = "stalled"  # stopped between stages without a question (crash): resume it
    FAILED = "failed"  # a node raised; `error` says what


class RunNotFound(LookupError):
    pass


class RunConflict(Exception):
    """The call does not fit the run's state (not waiting, stale interrupt id, already running)."""


class InvalidAnswer(ValueError):
    """The answer does not fit the question (not an option or "skip"); the run is unchanged."""


class NoChange(ValueError):
    """A done run's edit equals its newest version: a rerun would pay for fix rounds for nothing."""


EDITABLE = (RunStatus.DONE, RunStatus.FAILED, RunStatus.STALLED)


def refuse_edit(run: Run, versions: list[Any], base_version: int, busy: bool) -> None:
    """Raises `RunConflict` unless the run can take an edit made on `base_version` now."""
    if not versions:
        raise RunConflict("nothing to edit yet")
    if busy or run.status is RunStatus.RUNNING:
        raise RunConflict("the run is running")
    if run.status is RunStatus.WAITING:
        raise RunConflict("answer the fix-round question first")
    if run.status not in EDITABLE:
        raise RunConflict(f"run is {run.status}, it cannot take an edit")
    if base_version != versions[-1]["version"]:
        raise RunConflict("the map changed since you opened the editor")


def _check_answer(question: dict[str, Any], interrupt_id: str, answer: Any) -> None:
    if question["interrupt_id"] != interrupt_id:
        raise RunConflict("answer is for a question that is no longer pending")
    ids = [option["id"] for option in question["options"]]
    allowed = ids + [question[k] for k in ("skip", "stop", "retry") if question.get(k)]
    if (check := ANSWER_CHECKS.get(question.get("kind", ""))) and answer != question["skip"]:
        if not isinstance(answer, str):
            raise InvalidAnswer("the answer must be a string")
        try:
            check(question, answer)
        except ValueError as error:
            raise InvalidAnswer(str(error)) from None
    elif answer not in allowed:
        raise InvalidAnswer(f"answer must be one of {allowed}")


@dataclass(frozen=True)
class Run:
    id: str
    created: str
    updated: str
    status: RunStatus
    stage: str | None
    layout_versions: int  # count only; the layouts are in the checkpoint
    cost_usd: float  # the run's ledger total, so spend of a stage that failed counts too
    error: str | None
    question: dict[str, Any] | None = None  # set while waiting: {"interrupt_id", "round", ...}
    fix_rounds: str | None = None  # the settings the run started with; None before they were kept
    model_mode: str | None = None


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RunStore:
    """The `runs` table. One short-lived connection per call: no state, safe to share."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(SCHEMA)
            have = {row["name"] for row in db.execute("PRAGMA table_info(runs)")}
            for column in ("fix_rounds", "model_mode"):
                if column not in have:
                    try:
                        db.execute(f"ALTER TABLE runs ADD COLUMN {column} TEXT")  # not-a-prompt
                    except sqlite3.OperationalError as err:  # another process added it first
                        if "duplicate column" not in str(err):
                            raise

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(_connect(self.path))

    def create(
        self,
        run_id: str | None = None,
        fix_rounds: str | None = None,
        model_mode: str | None = None,
    ) -> Run:
        run_id = run_id or uuid.uuid4().hex[:12]
        stamp = now()
        with self._db() as db, db:
            db.execute(
                "INSERT INTO runs (id, created, updated, status, fix_rounds, model_mode)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, stamp, stamp, RunStatus.QUEUED, fix_rounds, model_mode),
            )
        return self.get(run_id)

    def update(self, run_id: str, **fields: Any) -> None:
        columns = {"status", "stage", "layout_versions", "cost_usd", "error"}
        if not fields.keys() <= columns:
            raise ValueError(f"unknown columns {sorted(fields.keys() - columns)}")
        sets = ", ".join(f"{name} = ?" for name in (*fields, "updated"))
        with self._db() as db, db:
            db.execute(f"UPDATE runs SET {sets} WHERE id = ?", (*fields.values(), now(), run_id))

    def update_if_unchanged(self, seen: Run, **fields: Any) -> bool:
        """Writes only while the row still holds what `seen` read; False when it moved on."""
        sets = ", ".join(f"{name} = ?" for name in (*fields, "updated"))
        with self._db() as db, db:
            cursor = db.execute(
                f"UPDATE runs SET {sets} WHERE id = ? AND status = ? AND stage IS ?"  # not-a-prompt
                " AND layout_versions = ? AND cost_usd = ? AND error IS ?",
                (
                    *fields.values(),
                    now(),
                    seen.id,
                    seen.status,
                    seen.stage,
                    seen.layout_versions,
                    seen.cost_usd,
                    seen.error,
                ),
            )
        return cursor.rowcount == 1

    def get(self, run_id: str) -> Run:
        with self._db() as db:
            row = db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise RunNotFound(run_id)
            run = _run(row)
            if run.fix_rounds is None:
                run = replace(run, fix_rounds=_old_fix_rounds(db, run_id))
        return run

    def list(self) -> list[Run]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM runs ORDER BY created DESC, rowid DESC").fetchall()
        return [_run(row) for row in rows]


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def _old_fix_rounds(db: sqlite3.Connection, run_id: str) -> str | None:
    """For an older run: luna if a fix call exists, stub if a fix round asked, else None."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if (
        "calls" in tables
        and db.execute(
            "SELECT 1 FROM calls WHERE run_id = ? AND tag LIKE 'fix round%'", (run_id,)
        ).fetchone()
    ):
        return "luna"
    if (
        "fix_calls" in tables
        and db.execute("SELECT 1 FROM fix_calls WHERE run_id = ?", (run_id,)).fetchone()
    ):
        return "luna"
    if (
        "run_events" in tables
        and db.execute(
            "SELECT 1 FROM run_events WHERE run_id = ? AND event = 'question'"
            ' AND data LIKE \'%"kind": "fix_round"%\'',
            (run_id,),
        ).fetchone()
    ):
        return "stub"
    return None


def _run(row: sqlite3.Row) -> Run:
    return Run(**{**dict(row), "status": RunStatus(row["status"])})


WRITE_TRIES = 5


async def _until_written(write: Callable[[], Any]) -> None:
    """`write` again after a SQLite error (a locked file); after the last try it is only logged."""
    for attempt in range(WRITE_TRIES):
        try:
            write()
            return
        except sqlite3.Error:
            if attempt == WRITE_TRIES - 1:
                log.exception("a write after a saved edit failed %s times", WRITE_TRIES)
                return
            await asyncio.sleep(0.05 * 2**attempt)


def _config(run_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": run_id}}  # run id = thread id


@dataclass
class _Running:
    """A stage the driver saw start, and where the run stood then."""

    stage: str
    round: int | None
    started: str
    clock: float
    spent: float


@dataclass
class _Where:
    """The fix round and the newest layout version, followed through the stream's updates."""

    round: int | None = None
    version: int | None = None

    def follow(self, update: Any) -> None:
        if not isinstance(update, dict):
            return
        if "round" in update:
            self.round = update["round"]
        if versions := update.get("layout_versions"):
            self.version = versions[-1]["version"]


class PipelineRunner:
    def __init__(
        self, graph: CompiledStateGraph, store: RunStore, settings: Settings | None = None
    ) -> None:
        self.graph = graph
        self.store = store
        self.settings = settings
        self.history = EventLog(store.path)  # every event `events()` yields, for late readers
        self.stages = StageLog(store.path)  # time and spend of every stage the driver ran
        self.calls = CallStore(store.path)  # the model calls of every run (the cost ledger)
        self._active: set[str] = set()  # runs with a driver in this process

    @classmethod
    @asynccontextmanager
    async def open(
        cls,
        settings: Settings | None = None,
        on_run: NodeHook | None = None,
        memory: FixMemory | None = None,
    ) -> AsyncIterator[PipelineRunner]:
        """Opens the runs table and the checkpointer in `<data_dir>/runs/`, compiles the graph."""
        settings = settings or get_settings()
        folder = settings.runs_dir
        store = RunStore(folder / RUNS_DB)
        async with AsyncSqliteSaver.from_conn_string(str(folder / CHECKPOINTS_DB)) as saver:
            graph = build_graph(saver, settings.run_files_dir, on_run, settings, memory)
            yield cls(graph, store, settings)

    def is_active(self, run_id: str) -> bool:
        """True while a driver in this process runs the graph for this run."""
        return run_id in self._active

    # -- reading ---------------------------------------------------------------------------
    async def state(self, run_id: str) -> dict[str, Any]:
        """The graph state of a run from its checkpoint (`{}` before the first stage)."""
        self.store.get(run_id)
        return (await self.graph.aget_state(_config(run_id))).values

    async def view(self, run_id: str) -> Run:
        """The run with its true status (from the checkpoint); the row is brought in line."""
        return (await self._truth(run_id))[0]

    async def _truth(self, run_id: str, running: bool | None = None) -> tuple[Run, Any]:
        """The run rebuilt from its checkpoint, and the snapshot it was built from.

        A write that loses to a concurrent one is redone from fresh reads, never forced.
        """
        for _ in range(3):
            active = run_id in self._active if running is None else running
            run, snap, settled = await self._rebuild(run_id, active)
            if settled:
                break
        return run, snap

    async def _rebuild(self, run_id: str, running: bool) -> tuple[Run, Any, bool]:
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
        if status is RunStatus.WAITING:  # the node that asks
            stage = next((t.name for t in snap.tasks if t.interrupts), "approve")
        versions = len(values.get("layout_versions", []))
        cost = self.calls.total(run_id)
        error = row.error if status is RunStatus.FAILED else None
        settled = True
        if (status, stage, versions, cost, error) != (
            row.status,
            row.stage,
            row.layout_versions,
            row.cost_usd,
            row.error,
        ):
            settled = self.store.update_if_unchanged(
                row,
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
            fix_rounds=row.fix_rounds,
            model_mode=row.model_mode,
        )
        return run, snap, settled

    async def reconcile(self) -> None:
        """At startup: rows left `running` by a crash become `stalled` (or `waiting`/`done`)."""
        for run in self.store.list():
            if run.status in (RunStatus.RUNNING, RunStatus.QUEUED):
                await self.view(run.id)

    # -- driving ---------------------------------------------------------------------------
    def create(
        self,
        sketch: str = "paper-sketch",
        layout: dict[str, Any] | None = None,
        upload: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """A new run: its row and the graph input. Nothing runs until `events(run_id, input)`."""
        graph_input: dict[str, Any] = {"sketch": sketch}
        if layout is not None:  # a drawn map: version 1, so the graph starts at the check
            first = {"version": 1, "stage": "drawn", "note": "Drawn", "layout": layout}
            graph_input |= {"layout_versions": [first], "round": 1, "approved": []}
        if upload is not None:
            graph_input["upload"] = upload
        kept = self.settings
        run = self.store.create(
            fix_rounds=kept and kept.fix_rounds, model_mode=kept and kept.model_mode
        )
        return run.id, graph_input

    async def events(
        self, run_id: str, graph_input: dict[str, Any] | Command | None
    ) -> AsyncIterator[tuple[str, Any]]:
        """Runs the graph until it pauses or finishes, yielding (event, data) as JSON-able dicts.

        Each event is stored in `history` before it is yielded. A `graph_input` that does not fit
        the run's state raises `RunConflict` or `InvalidAnswer` before anything runs.
        """
        if run_id in self._active:
            raise RunConflict("run is already running")
        self._active.add(run_id)  # no await since the check above: a double call cannot pass
        stage: str | None = None
        running: _Running | None = None
        where = _Where()
        tracing = ExitStack()
        try:
            run, snap = await self._truth(run_id, running=False)
            self._fits(run, snap, graph_input)
            self.store.update(run_id, status=RunStatus.RUNNING, error=None)
            where.follow(snap.values)
            if isinstance(graph_input, dict):
                where.follow(graph_input)
            traced = tracing.enter_context(run_tracing(self.settings or get_settings(), run_id))
            stream = self.graph.astream(
                graph_input,
                {**_config(run_id), **traced},
                stream_mode=["updates", "custom", "tasks"],
                durability="sync",  # checkpoint written before the next step: SIGKILL-safe
                version="v2",
            )
            async with aclosing(stream):  # a closed event stream waits for the running node
                async for part in stream:
                    if part["type"] == "tasks":
                        task = part["data"]
                        if "triggers" in task:  # a task's start; its result has no triggers
                            stage = task["name"]
                            running = self._start_stage(run_id, stage, where)
                            yield self._record(run_id, "stage_started", {"stage": stage})
                        elif running:  # its result: the node returned, asked or raised
                            outcome: Outcome = "done"
                            if task.get("error"):
                                outcome = "failed"
                            elif task.get("interrupts"):
                                outcome = "asked"
                            self._end_stage(run_id, running, where, outcome)
                            running = None
                    elif part["type"] == "custom":
                        yield self._record(run_id, "progress", part["data"])
                    else:
                        for node, update in part["data"].items():
                            if node == "__interrupt__":
                                continue
                            where.follow(update)
                            self.store.update(run_id, stage=node)
                            yield self._record(run_id, "stage_finished", {"stage": node})
        except RunConflict, InvalidAnswer, RunNotFound:
            raise  # refused before anything ran
        except Exception as error:
            if running:
                self._end_stage(run_id, running, where, "failed")
            log.exception("run %s failed in stage %s", run_id, stage)
            message = plain_message(error)
            self.store.update(run_id, status=RunStatus.FAILED, error=message)
            self._record(run_id, "error", {"stage": stage, "message": message})
            raise
        except BaseException:  # a cancel (shutdown) or a closed stream: the stage runs again later
            if running:
                try:
                    self._end_stage(run_id, running, where, "cancelled")
                except Exception:  # never in the way of the cancel
                    log.exception("could not trace the cancelled stage of run %s", run_id)
            raise
        finally:
            tracing.close()
            self._active.discard(run_id)
            self.history.wake_all()  # a cancel stores no event: followers look again, see no driver
        run = await self.view(run_id)
        if run.status is RunStatus.WAITING and run.question:
            yield self._record(run_id, "question", run.question)
        else:
            done = {"status": run.status.value, "cost_usd": run.cost_usd}
            yield self._record(run_id, "finished", done)

    def _start_stage(self, run_id: str, stage: str, where: _Where) -> _Running:
        started = datetime.now(UTC).isoformat(timespec="milliseconds")
        return _Running(stage, where.round, started, time.monotonic(), self.calls.total(run_id))

    def _end_stage(self, run_id: str, running: _Running, where: _Where, outcome: Outcome) -> None:
        row = StageRun(
            stage=running.stage,
            round=running.round,
            layout_version=where.version,
            started=running.started,
            seconds=round(time.monotonic() - running.clock, 3),
            cost_usd=self.calls.total(run_id) - running.spent,
            outcome=outcome,
        )
        self.stages.add(run_id, row)

    def _record(self, run_id: str, event: str, data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        self.history.append(run_id, event, data)
        return event, data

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

    async def check_edit(self, run_id: str, base_version: int, busy: bool) -> None:
        """Refuses an edit the run cannot take (`refuse_edit`); changes nothing."""
        run, snap = await self._truth(run_id)
        refuse_edit(run, snap.values.get("layout_versions", []), base_version, busy)

    async def save_edit(
        self,
        run_id: str,
        layout: dict[str, Any],
        base_version: int,
        on_written: Callable[[int], None] | None = None,
    ) -> int:
        """Stores an edit as a new version and points the graph at `check`; returns the version.

        Only while the run is claimed, so nothing runs in between: the checks run again here,
        and a refusal (`RunConflict`, `NoChange`) or a failed checkpoint write leaves the run as
        it was. Once the checkpoint holds the version the save has happened: `on_written` gets
        it, and a cancel waits until the row and the `edited` event are written too. The graph
        is not run.
        """
        run, snap = await self._truth(run_id)
        versions = snap.values.get("layout_versions", [])
        refuse_edit(run, versions, base_version, self.is_active(run_id))
        base = Layout.model_validate(versions[-1]["layout"])
        asked = Layout.model_validate(versions[0]["layout"])  # where the read asked its questions
        edited = await asyncio.to_thread(kept_outside, Layout.model_validate(layout), base, asked)
        new_layout = edited.model_dump(mode="json")
        if run.status is RunStatus.DONE and new_layout == base.model_dump(mode="json"):
            raise NoChange("the map is the same as the newest version")
        version = versions[-1]["version"] + 1
        new: LayoutVersion = {
            "version": version,
            "stage": "edit",
            "note": "Edited",
            "layout": new_layout,
        }
        update: PipelineState = {
            "layout_versions": [*versions, new],
            "round": 1,
            "fix_round": None,
            "fix_memory": None,  # an edit between a fix and its playtest: that fix is not stored
            "read_question": None,
            "read_again": False,
        }
        write = asyncio.ensure_future(self._write_edit(run_id, update, version, on_written))
        try:
            await asyncio.shield(write)
        except asyncio.CancelledError:
            while not write.done():  # half a save is never left behind
                try:
                    await asyncio.wait({write})
                except asyncio.CancelledError:
                    pass
            if not write.cancelled():
                write.exception()  # retrieved: a failed write is the caller's refusal
            raise
        return version

    async def _write_edit(
        self,
        run_id: str,
        update: PipelineState,
        version: int,
        on_written: Callable[[int], None] | None,
    ) -> None:
        # As if `read` had just made it: `next` becomes check, and a failed or pending node goes.
        await self.graph.aupdate_state(_config(run_id), update, as_node="read")
        if on_written:
            on_written(version)
        count = len(update["layout_versions"])
        await _until_written(
            lambda: self.store.update(
                run_id, status=RunStatus.STALLED, error=None, layout_versions=count
            )
        )
        await _until_written(lambda: self.history.append(run_id, EDITED, {"version": version}))

    def resume_input(self, run: Run, interrupt_id: str, answer: Any) -> Command:
        """The `Command` that answers one question; it carries the question's id."""
        if run.status is not RunStatus.WAITING or run.question is None:
            raise RunConflict(f"run is {run.status}, not waiting for an answer")
        _check_answer(run.question, interrupt_id, answer)
        return Command(resume={interrupt_id: answer})

    async def answer(self, run_id: str, interrupt_id: str, answer: Any) -> Run:
        """Answers the pending question and runs on to the next pause or the end."""
        command = self.resume_input(await self.view(run_id), interrupt_id, answer)
        return await self.run(run_id, command)
