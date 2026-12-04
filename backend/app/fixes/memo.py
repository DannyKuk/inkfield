"""Answered proposer calls kept per run, pass, round, try and call, so a round run again reuses
them."""

import json
import logging
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from pydantic import ValidationError

from app.fixes.actions import ActionRefused, parse_actions, read_actions
from app.fixes.answer import Dropped, Proposal
from app.fixes.propose import Proposed
from app.settings import Settings, get_settings

log = logging.getLogger(__name__)

SCHEMA = """
-- # not-a-prompt: SQL
CREATE TABLE IF NOT EXISTS fix_calls (
    run_id   TEXT NOT NULL,
    pass     INTEGER NOT NULL DEFAULT 0,
    round    INTEGER NOT NULL,
    try      INTEGER NOT NULL,
    call     INTEGER NOT NULL,
    proposed TEXT NOT NULL,
    PRIMARY KEY (run_id, pass, round, try, call)
)
"""
# A table made before passes: its calls are all of pass 0 (no edit saved yet).
MIGRATE = (
    "ALTER TABLE fix_calls RENAME TO fix_calls_before_passes",
    SCHEMA,
    "INSERT INTO fix_calls (run_id, pass, round, try, call, proposed)"  # not-a-prompt: SQL
    " SELECT run_id, 0, round, try, call, proposed FROM fix_calls_before_passes",
    "DROP TABLE fix_calls_before_passes",
)


class CallMemo:
    """One try of one fix round in one pass: `get(call)` gives a stored answer, `put` stores one."""

    def __init__(
        self, path: Path, run_id: str, round_no: int, try_no: int, pass_no: int = 0
    ) -> None:
        self.path, self.key = path, (run_id, pass_no, round_no, try_no)
        self.round_no = round_no
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.isolation_level = None
            db.execute("BEGIN IMMEDIATE")  # the look and the change in one write lock
            try:
                columns = {row[1] for row in db.execute("PRAGMA table_info(fix_calls)")}
                for statement in MIGRATE if columns and "pass" not in columns else (SCHEMA,):
                    db.execute(statement)
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self.path))

    def get(self, call: int) -> Proposed | None:
        with self._db() as db:
            row = db.execute(
                "SELECT proposed FROM fix_calls WHERE run_id = ? AND pass = ? AND round = ?"
                " AND try = ? AND call = ?",
                (*self.key, call),
            ).fetchone()
        if row is None:
            return None
        try:
            return _load(json.loads(row[0]), self.round_no)
        except (ValueError, KeyError, TypeError, ActionRefused, ValidationError) as error:
            log.warning("stored proposer call %s unreadable (%s): asked again", call, error)
            return None

    def put(self, call: int, proposed: Proposed) -> None:
        data = asdict(proposed)
        data["proposals"] = [
            {
                "actions": [a.model_dump(mode="json", exclude_none=True) for a in p.actions],
                "rule_ids": p.rule_ids,
                "reason": p.reason,
            }
            for p in proposed.proposals
        ]
        data["dropped"] = [
            {
                "actions": [a.model_dump(mode="json", exclude_none=True) for a in d.actions],
                "code": d.code,
                "plain": d.plain,
            }
            for d in proposed.dropped
        ]
        with self._db() as db, db:
            db.execute(
                "INSERT OR REPLACE INTO fix_calls (run_id, pass, round, try, call, proposed)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (*self.key, call, json.dumps(data)),
            )


def _load(data: dict, round_no: int) -> Proposed:
    proposals = [
        Proposal(parse_actions(round_no, p["actions"]), p["rule_ids"], p["reason"])
        for p in data.pop("proposals")
    ]
    dropped = [
        Dropped(read_actions(d["actions"]), d["code"], d["plain"]) for d in data.pop("dropped", [])
    ]
    return Proposed(proposals=proposals, dropped=dropped, **data)


def memo_for(
    run_id: str,
    round_no: int,
    try_no: int,
    settings: Settings | None = None,
    pass_no: int = 0,
) -> CallMemo:
    """The memo of a fix round's try in a pass, beside the runs table and the run's ledger."""
    from app.agent.runs import RUNS_DB  # here, not at the top: the agent imports this module

    s = settings or get_settings()
    return CallMemo(s.runs_dir / RUNS_DB, run_id, round_no, try_no, pass_no)
