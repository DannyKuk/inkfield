"""Each run's event log in `runs.sqlite`, so a client can catch up; one process only."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

SCHEMA = """
-- # not-a-prompt: SQL
CREATE TABLE IF NOT EXISTS run_events (
    run_id  TEXT NOT NULL,
    id      INTEGER NOT NULL,
    event   TEXT NOT NULL,
    data    TEXT NOT NULL,
    created TEXT NOT NULL,
    PRIMARY KEY (run_id, id)
)
"""

# After one of these a run has nothing more to say until someone continues it.
TERMINAL = ("finished", "error")
EDITED = "edited"  # a saved edit: a new pass starts at check


class StoredEvent(NamedTuple):
    id: int
    event: str
    data: dict[str, Any]


class EventLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(SCHEMA)
        self._watchers: dict[str, set[asyncio.Event]] = {}

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self.path))

    def append(self, run_id: str, event: str, data: dict[str, Any]) -> int:
        """Stores one event and wakes the readers watching this run; returns its id."""
        stamp = datetime.now(UTC).isoformat(timespec="milliseconds")
        with self._db() as db, db:
            (last,) = db.execute(
                "SELECT COALESCE(MAX(id), 0) FROM run_events WHERE run_id = ?", (run_id,)
            ).fetchone()
            db.execute(
                "INSERT INTO run_events (run_id, id, event, data, created) VALUES (?, ?, ?, ?, ?)",
                (run_id, last + 1, event, json.dumps(data), stamp),
            )
        self.wake(run_id)
        return int(last) + 1

    def after(self, run_id: str, last_id: int = 0) -> list[StoredEvent]:
        """The events with an id above `last_id`, oldest first."""
        with self._db() as db:
            rows = db.execute(
                "SELECT id, event, data FROM run_events WHERE run_id = ? AND id > ? ORDER BY id",
                (run_id, last_id),
            ).fetchall()
        return [StoredEvent(i, event, json.loads(data)) for i, event, data in rows]

    def last(self, run_id: str) -> StoredEvent | None:
        """The newest event of the run, or None before the first."""
        with self._db() as db:
            row = db.execute(
                "SELECT id, event, data FROM run_events WHERE run_id = ? ORDER BY id DESC LIMIT 1",
                (run_id,),
            ).fetchone()
        return StoredEvent(row[0], row[1], json.loads(row[2])) if row else None

    def wake(self, run_id: str) -> None:
        """Wakes the readers of one run, e.g. when its driver ends without a new event."""
        for watcher in self._watchers.get(run_id, ()):
            watcher.set()

    def wake_all(self) -> None:
        """Wakes every reader, e.g. at shutdown so they can look at their stop flag."""
        for watchers in self._watchers.values():
            for watcher in watchers:
                watcher.set()

    @contextmanager
    def watch(self, run_id: str) -> Iterator[asyncio.Event]:
        """An event set by every `append` for the run: clear it, read `after`, then await it."""
        watcher = asyncio.Event()
        self._watchers.setdefault(run_id, set()).add(watcher)
        try:
            yield watcher
        finally:
            watchers = self._watchers[run_id]
            watchers.discard(watcher)
            if not watchers:
                del self._watchers[run_id]
