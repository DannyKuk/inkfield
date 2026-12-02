"""What the graph calls: build a fix's record when it is applied, store it after the playtest.

Neither call ever raises: a memory problem is logged and the run goes on."""

import logging
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from app.memory import record
from app.memory.embedder import Embedder, ModelMissing, OnnxBgeM3, cached_folder
from app.memory.store import FixStore
from app.settings import Settings

log = logging.getLogger(__name__)


class FixMemory:
    """`embedder` makes the embedder on first use; without it the cached bge-m3 is used, and
    memory is off, with one log line, when the model was never fetched."""

    def __init__(
        self,
        store_dir: Path | None,
        embedder: Callable[[], Embedder] | None = None,
    ) -> None:
        self.store_dir = store_dir
        self._make = embedder
        self._store: FixStore | None = None
        self._off = store_dir is None
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings: Settings) -> FixMemory:
        """On when the setting says so and the fix rounds are real (a stub card is no fix)."""
        on = settings.fix_memory == "on" and settings.fix_rounds == "luna"
        return cls(settings.fix_memory_dir if on else None)

    @property
    def enabled(self) -> bool:
        return not self._off

    def _ready(self) -> bool:
        """True when the model is there (a cheap check); else memory is off, said once."""
        with self._lock:
            if not self._off and self._make is None:
                try:
                    cached_folder()
                except ModelMissing as error:
                    log.warning("fix memory is off: %s (python -m scripts.fetch_bge_m3)", error)
                    self._off = True
            return not self._off

    def _open(self) -> FixStore | None:
        """The store, its embedder loaded on first use and kept."""
        with self._lock:
            if self._store is None and not self._off and self.store_dir is not None:
                try:
                    embedder = (self._make or OnnxBgeM3)()
                except Exception:
                    self._off = True  # a model that does not load is not tried again
                    raise
                self._store = FixStore(self.store_dir, embedder)
            return self._store

    def begin(self, **known: Any) -> dict[str, Any] | None:
        """The pending record of a card being applied (see `record.begin`); None when memory
        is off or the numbers could not be made."""
        if not self._ready():
            return None
        try:
            return record.begin(**known)
        except Exception as error:
            log.warning("fix memory: no record made (%s: %s)", type(error).__name__, error)
            return None

    def keep(
        self, pending: Mapping[str, Any], check: Mapping[str, Any], playtest: Mapping[str, Any]
    ) -> bool:
        """Stores the finished record; the id makes a second call replace, not add."""
        try:
            if (store := self._open()) is None:
                return False
            store.upsert(record.finish(pending, check, playtest))
        except Exception as error:
            log.warning(
                "fix memory: %s not stored (%s: %s)", pending.get("id"), type(error).__name__, error
            )
            return False
        log.info("fix memory: stored %s", pending["id"])
        return True
