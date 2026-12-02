"""What the graph calls: build a fix's record when it is applied, store it after the playtest.

Neither call ever raises: a memory problem is logged and the run goes on."""

import logging
import threading
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

from app.layout import Layout
from app.memory import lookup, record
from app.memory.embedder import Embedder, ModelMissing, OnnxBgeM3, cached_folder
from app.memory.problem import problem_of
from app.memory.store import FixStore
from app.settings import Settings

log = logging.getLogger(__name__)


class _Lazy:
    """The embedder, made at the first text it is asked to embed; a failed make turns memory off."""

    def __init__(self, make: Callable[[], Embedder], failed: Callable[[], None]) -> None:
        self._make, self._failed = make, failed
        self._made: Embedder | None = None
        self._lock = threading.Lock()  # runs share one memory: the model loads once

    def _embedder(self) -> Embedder:
        if self._made is None:
            with self._lock:
                if self._made is None:
                    try:
                        self._made = self._make()
                    except Exception:
                        self._failed()  # a model that does not load is not tried again
                        raise
        return self._made

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._embedder().embed(texts)


class FixMemory:
    """`embedder` makes the embedder on first use; without it the cached bge-m3 is used, and
    memory is off, with one log line, when the model was never fetched. `exclude_map_ids`: maps
    whose fixes a lookup never shows (the eval's own maps)."""

    def __init__(
        self,
        store_dir: Path | None,
        embedder: Callable[[], Embedder] | None = None,
        exclude_map_ids: Collection[str] = (),
    ) -> None:
        self.store_dir = store_dir
        self._make = embedder
        self.exclude_map_ids = frozenset(exclude_map_ids)
        self._store: FixStore | None = None
        self._off = store_dir is None
        self._said: set[str] = set()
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
            if self._off:
                return None
            if self._store is None and self.store_dir is not None:
                embedder = _Lazy(self._make or OnnxBgeM3, self._turn_off)
                self._store = FixStore(self.store_dir, embedder)
            return self._store

    def _turn_off(self) -> None:
        self._off = True

    def begin(self, **known: Any) -> dict[str, Any] | None:
        """The pending record of a card being applied (see `record.begin`); None when memory
        is off or the numbers could not be made."""
        try:
            return record.begin(**known) if self._ready() else None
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

    def similar(
        self,
        *,
        run_id: str,
        round_no: int,
        layout: Mapping[str, Any],
        check: Mapping[str, Any],
        playtest: Mapping[str, Any],
    ) -> list[str]:
        """The lines for the prompt: past fixes that fit this round's problem; [] when memory is
        off, the store is empty or anything fails (said in the log)."""
        try:
            if not self._ready() or self.store_dir is None or not self.store_dir.exists():
                return []
            if (store := self._open()) is None:
                return []
            problem = problem_of(Layout.model_validate(layout), check, playtest, round_no)
            found = lookup.pick(store, problem, round_no, run_id, self.exclude_map_ids)
        except Exception as error:
            reason = f"{type(error).__name__}: {error}"
            # The same reason on every round is said once
            level = logging.DEBUG if reason in self._said else logging.WARNING
            self._said.add(reason)
            log.log(level, "fix memory: no past fixes shown (%s)", reason)
            return []
        if found:
            log.info("fix memory: showing %s", ", ".join(r["id"] for r in found))
        return [lookup.shown_line(r) for r in found]
