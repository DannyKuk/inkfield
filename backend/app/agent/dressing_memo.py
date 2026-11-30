"""The paid dressing of a run's layout version, kept so a scene built again does not pay twice."""

import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from app.settings import Settings, get_settings

log = logging.getLogger(__name__)

SCHEMA = """
-- # not-a-prompt: SQL
CREATE TABLE IF NOT EXISTS scene_dressings (
    run_id         TEXT NOT NULL,
    layout_version INTEGER NOT NULL,
    dressing       TEXT NOT NULL,
    PRIMARY KEY (run_id, layout_version)
)
"""


class DressingMemo:
    """The answer of one run's dressing for one layout version: `get` reads it, `put` keeps it."""

    def __init__(self, path: Path, run_id: str, layout_version: int) -> None:
        self.path, self.key = path, (run_id, layout_version)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db, db:
            db.execute(SCHEMA)

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self.path))

    def get(self) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute(
                "SELECT dressing FROM scene_dressings WHERE run_id = ? AND layout_version = ?",
                self.key,
            ).fetchone()
        if row is None:
            return None
        try:
            return json.loads(row[0])
        except ValueError:
            log.warning("stored scene dressing unreadable: asked again")
            return None

    def put(self, dressing: dict[str, Any]) -> None:
        with self._db() as db, db:
            db.execute(
                "INSERT OR REPLACE INTO scene_dressings (run_id, layout_version, dressing)"
                " VALUES (?, ?, ?)",
                (*self.key, json.dumps(dressing)),
            )


def memo_for(run_id: str, layout_version: int, settings: Settings | None = None) -> DressingMemo:
    """The memo beside the runs table and the run's ledger."""
    from app.agent.runs import RUNS_DB  # here, not at the top: the agent imports this module

    s = settings or get_settings()
    return DressingMemo(s.runs_dir / RUNS_DB, run_id, layout_version)
