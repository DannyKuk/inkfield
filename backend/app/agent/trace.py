"""Each run's stage trace in `runs.sqlite`: one row per stage run, with its time and spend."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

SCHEMA = """
-- # not-a-prompt: SQL
CREATE TABLE IF NOT EXISTS run_stages (
    run_id         TEXT NOT NULL,
    id             INTEGER NOT NULL,
    stage          TEXT NOT NULL,
    round          INTEGER,
    layout_version INTEGER,
    started        TEXT NOT NULL,
    seconds        REAL NOT NULL,
    cost_usd       REAL NOT NULL,
    outcome        TEXT NOT NULL,
    PRIMARY KEY (run_id, id)
)
"""

Outcome = Literal["done", "asked", "failed", "cancelled"]


@dataclass(frozen=True)
class StageRun:
    stage: str
    round: int | None  # the fix round the stage ran in; None while reading
    layout_version: int | None  # the newest layout version when the stage ended
    started: str  # ISO 8601, UTC
    seconds: float
    cost_usd: float  # model spend on the run's ledger while the stage ran
    outcome: Outcome  # "asked" or "cancelled": it runs again after the answer or on resume


class StageLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(SCHEMA)

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self.path))

    def add(self, run_id: str, row: StageRun) -> None:
        with self._db() as db, db:
            (last,) = db.execute(
                "SELECT COALESCE(MAX(id), 0) FROM run_stages WHERE run_id = ?", (run_id,)
            ).fetchone()
            db.execute(
                "INSERT INTO run_stages (run_id, id, stage, round, layout_version, started,"
                " seconds, cost_usd, outcome) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    last + 1,
                    row.stage,
                    row.round,
                    row.layout_version,
                    row.started,
                    row.seconds,
                    row.cost_usd,
                    row.outcome,
                ),
            )

    def list(self, run_id: str) -> list[StageRun]:
        """The run's stages, oldest first."""
        with self._db() as db:
            rows = db.execute(
                "SELECT stage, round, layout_version, started, seconds, cost_usd, outcome"
                " FROM run_stages WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        return [StageRun(*row) for row in rows]
