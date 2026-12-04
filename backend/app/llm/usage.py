"""What the `calls` table says was spent: totals and groupings, plus a ledger for scripts."""

import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.llm.cost import SCHEMA, CallStore, RunLedger
from app.settings import Settings, get_settings

SCRIPT_KINDS = ("eval", "dev")  # run ids `<kind>-<name>` are scripts; every other id is an app run
REFUSED = ("JevRefused", "ContentFilterFinishReasonError")  # error classes that are refusals
MAX_LATEST = 200

_SOURCE = "CASE WHEN run_id LIKE 'eval-%' OR run_id LIKE 'dev-%' THEN 'script' ELSE 'app' END"
_REFUSED = "error IN (" + ", ".join(f"'{name}'" for name in REFUSED) + ")"
_SUMS = (
    "COUNT(*), COALESCE(SUM(prompt_tokens), 0), COALESCE(SUM(completion_tokens), 0),"
    " COALESCE(SUM(cost_usd), 0), COALESCE(SUM(seconds), 0),"
    f" COALESCE(SUM(error IS NOT NULL), 0), COALESCE(SUM({_REFUSED}), 0)"
)
_SUM_NAMES = (
    "calls", "prompt_tokens", "completion_tokens", "cost_usd", "seconds", "failed", "refused"
)  # fmt: skip


class Totals(BaseModel):
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0
    failed: int = 0  # calls that raised, refused ones included
    refused: int = 0


class Group(Totals):
    key: str


class RunGroup(Totals):
    run_id: str
    tag: str | None
    source: str
    first: str
    last: str


class ErrorGroup(BaseModel):
    error: str
    calls: int
    cost_usd: float
    refused: bool


class LatestCall(BaseModel):
    at: str
    run_id: str
    tag: str | None
    source: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    seconds: float
    error: str | None


class UsageReport(BaseModel):
    """Counts and money only: the table holds no prompt, answer or key to show."""

    totals: Totals
    by_source: list[Group]
    by_day: list[Group]  # UTC days, oldest first
    by_model: list[Group]  # dearest first
    by_run: list[RunGroup]  # newest first
    by_error: list[ErrorGroup]
    latest: list[LatestCall]


def usage_report(db_path: Path, latest: int = 50) -> UsageReport:
    """The report of the runs database; an absent file or table reads as no calls."""
    if db_path.exists():
        with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as db:
            try:
                return _read(db, latest)
            except sqlite3.OperationalError as err:
                if "no such table" not in str(err):
                    raise
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(SCHEMA)
        return _read(db, latest)


def _read(db: sqlite3.Connection, latest: int) -> UsageReport:
    columns = {row[1] for row in db.execute("PRAGMA table_info(calls)")}
    tag = "tag" if "tag" in columns else "NULL"  # a table made before calls had a tag
    totals = db.execute(f"SELECT {_SUMS} FROM calls").fetchone()
    runs = db.execute(
        f"SELECT run_id, {tag}, {_SOURCE}, MIN(at), MAX(at), {_SUMS} FROM calls"
        f" GROUP BY run_id, {tag} ORDER BY MAX(id) DESC LIMIT 200"
    ).fetchall()
    errors = db.execute(
        f"SELECT error, COUNT(*), COALESCE(SUM(cost_usd), 0), MAX({_REFUSED}) FROM calls"
        " WHERE error IS NOT NULL GROUP BY error ORDER BY COUNT(*) DESC"
    ).fetchall()
    last = db.execute(
        f"SELECT at, run_id, {tag}, {_SOURCE}, model, prompt_tokens, completion_tokens, cost_usd,"
        " seconds, error FROM calls ORDER BY id DESC LIMIT ?",
        (max(0, min(latest, MAX_LATEST)),),
    ).fetchall()
    return UsageReport(
        totals=Totals(**_sums(totals)),
        by_source=_groups(db, _SOURCE, "key"),
        by_day=_groups(db, "substr(at, 1, 10)", "key"),
        by_model=_groups(db, "model", "SUM(cost_usd) DESC, key"),
        by_run=[
            RunGroup(run_id=r[0], tag=r[1], source=r[2], first=r[3], last=r[4], **_sums(r[5:]))
            for r in runs
        ],
        by_error=[
            ErrorGroup(error=e[0], calls=e[1], cost_usd=e[2], refused=bool(e[3])) for e in errors
        ],
        latest=[
            LatestCall(
                at=r[0],
                run_id=r[1],
                tag=r[2],
                source=r[3],
                model=r[4],
                prompt_tokens=r[5],
                completion_tokens=r[6],
                cost_usd=r[7],
                seconds=r[8],
                error=r[9],
            )  # fmt: skip
            for r in last
        ],
    )


def _groups(db: sqlite3.Connection, key: str, order: str) -> list[Group]:
    rows = db.execute(f"SELECT {key} AS key, {_SUMS} FROM calls GROUP BY key ORDER BY {order}")
    return [Group(key=str(r[0]), **_sums(r[1:])) for r in rows.fetchall()]


def _sums(row: tuple[Any, ...]) -> dict[str, Any]:
    return dict(zip(_SUM_NAMES, row, strict=True))


def script_ledger(
    name: str,
    kind: str = "eval",
    settings: Settings | None = None,
    budget_usd: float | None = None,
) -> RunLedger:
    """A ledger for one script run, logged as `<kind>-<name>-<stamp>` each run has the full cap."""
    if kind not in SCRIPT_KINDS:
        raise ValueError(f"kind must be one of {SCRIPT_KINDS}")
    from app.agent.runs import RUNS_DB  # not at the top: the agent loads this package too

    s = settings or get_settings()
    stamp = f"{datetime.now(UTC):%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    cap = s.run_budget_usd if budget_usd is None else budget_usd
    return RunLedger(CallStore(s.runs_dir / RUNS_DB), f"{kind}-{name}-{stamp}", cap)
