"""Recorded bot games for the whole-run tests: a result is read from a fixture, else played."""

import ast
import hashlib
import json
import os
import sys
import threading
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np
import scipy

from app.agent import playtest_stage
from app.bots import PlaytestResult
from app.fixes import rank
from app.fixes.config import load_config
from app.layout import Layout
from app.rules.base import check
from app.rules.config import DEFAULT_CONFIG_PATH

BACKEND = Path(__file__).resolve().parents[1]
PATH = Path(__file__).parent / "fixtures" / "bot_games.json"
RECORD_ENV = "BOT_GAMES"  # "record" saves the games a run had to play


def _module_file(name: str) -> Path | None:
    base = BACKEND.joinpath(*name.split("."))
    for path in (base.with_suffix(".py"), base / "__init__.py"):
        if path.is_file():
            return path
    return None


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
            names |= {f"{node.module}.{a.name}" for a in node.names}
    return {n for n in names if n.split(".")[0] == "app"}


def code_files() -> list[Path]:
    """The bots' modules and every `app` module they import, however deep, with their packages."""
    seen: dict[str, Path] = {}
    todo = ["app.bots"]
    while todo:
        name = todo.pop()
        parts = name.split(".")
        for i in range(1, len(parts) + 1):  # importing a module runs its packages too
            prefix = ".".join(parts[:i])
            path = _module_file(prefix)
            if path and prefix not in seen:
                seen[prefix] = path
                todo += _imports(path)
    return sorted(seen.values())


def fingerprint() -> str:
    """A hash of everything that can change a game's outcome except the layout and the seeds."""
    digest = hashlib.sha256()
    digest.update(f"{sys.version_info[:2]} {np.__version__} {scipy.__version__}".encode())
    for path in [*code_files(), DEFAULT_CONFIG_PATH]:
        digest.update(path.relative_to(BACKEND.parent).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def _layout_json(layout: dict[str, Any] | Layout) -> str:
    layout = layout if isinstance(layout, Layout) else Layout.model_validate(layout)
    return layout.model_dump_json()


def _result(data: dict[str, Any], *, tuples: bool) -> PlaytestResult:
    """A result as the path that played it makes one: the child's lines have lists, `run` tuples."""
    result = playtest_stage._from_dict(data)
    if not tuples:
        return result
    return result.__class__(
        **{
            **result.__dict__,
            "spawn_a_win_ci95": _pair(result.spawn_a_win_ci95),
            "normal": _side(result.normal),
            "swapped": _side(result.swapped),
        }
    )


def _pair(ci: Any) -> Any:
    return None if ci is None else tuple(ci)


def _side(side: Any) -> Any:
    return side.__class__(**{**side.__dict__, "a_win_ci95": _pair(side.a_win_ci95)})


class BotGames:
    """Finished games by map, rounds, seed and settings; valid for the code that played them."""

    def __init__(self, path: Path = PATH, record: bool | None = None):
        self.path = path
        self.record = os.environ.get(RECORD_ENV) == "record" if record is None else record
        self.code = fingerprint()
        self.settings = {"bots": load_config()["bots"]}
        self.hits = self.misses = 0
        self._lock = threading.Lock()
        self._new: dict[str, dict[str, Any]] = {}
        stored = self._read()
        self.stale = bool(stored) and stored.get("code") != self.code
        self._games: dict[str, dict[str, Any]] = {} if self.stale else stored.get("games", {})
        self._warned = False

    def _read(self) -> dict[str, Any]:
        try:
            return json.loads(self.path.read_text())
        except OSError, ValueError:
            return {}

    def key(self, layout_json: str, rounds: int, seed: int) -> str:
        blob = json.dumps([layout_json, rounds, seed, self.settings], sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:20]

    def get(self, layout_json: str, rounds: int, seed: int) -> dict[str, Any] | None:
        key = self.key(layout_json, rounds, seed)
        with self._lock:
            found = self._new.get(key) or self._games.get(key)
            self.hits += found is not None
            self.misses += found is None
        return found

    def put(self, layout_json: str, rounds: int, seed: int, result: PlaytestResult) -> None:
        with self._lock:
            self._new[self.key(layout_json, rounds, seed)] = result.to_dict()
            if not self.record and not self._warned:
                self._warned = True
                why = "the bots changed" if self.stale else "a game is not recorded"
                warnings.warn(
                    f"bot games played for real ({why}); refresh with {RECORD_ENV}=record "
                    "pytest -p no:xdist on the recorded runs",
                    stacklevel=2,
                )

    def save(self) -> None:
        """Writes the games played for real (record mode only), next to those already kept."""
        if not (self.record and self._new):
            return
        disk = self._read()
        kept = disk.get("games", {}) if disk.get("code") == self.code else {}
        games = {**self._games, **kept, **self._new}
        text = json.dumps(
            {"code": self.code, "games": games}, sort_keys=True, separators=(",", ":")
        )
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(text + "\n")
        os.replace(tmp, self.path)


def _patches(games: BotGames) -> list[Any]:
    real_batches = playtest_stage._play_batches
    real_play = rank.BotRound._play

    async def play_batches(layout, seeds, on_progress):
        text, rounds = _layout_json(layout), playtest_stage.ROUNDS_PER_BATCH
        found = [games.get(text, rounds, s) for s in seeds]
        missing = [s for s, f in zip(seeds, found, strict=True) if f is None]
        for i, f in enumerate(found):
            if f is not None:
                on_progress((i + 1) / len(seeds))
        played = iter(await real_batches(layout, missing, lambda _: None) if missing else [])
        out = []
        for seed, f in zip(seeds, found, strict=True):
            if f is None:
                result = next(played)
                games.put(text, rounds, seed, result)
                out.append(result)
            else:
                out.append(_result(f, tuples=False))
        return out

    def play(self, phase, layouts, seed, on_progress):
        texts = [_layout_json(lay) for lay in layouts]
        found = [games.get(t, self.rounds_per_side, seed) for t in texts]
        todo = [i for i, f in enumerate(found) if f is None]
        played = iter(real_play(self, phase, [layouts[i] for i in todo], seed, on_progress))
        out = []
        for lay, text, f in zip(layouts, texts, found, strict=True):
            if f is None:
                failing, result = next(played)
                games.put(text, self.rounds_per_side, seed, result)
            else:  # the rules still run for real: only the bots' play is read back
                failing, result = rank.failing_must(check(lay)), _result(f, tuples=True)
            out.append((failing, result))
        return out

    return [
        mock.patch.object(playtest_stage, "_play_batches", play_batches),
        mock.patch.object(rank.BotRound, "_play", play),
    ]


@contextmanager
def bot_games(path: Path = PATH, record: bool | None = None) -> Iterator[BotGames]:
    """Inside, the playtest stage and the fix round's bots read their games from the fixture."""
    games = BotGames(path, record)
    patches = _patches(games)
    for p in patches:
        p.start()
    try:
        yield games
    finally:
        for p in patches:
            p.stop()
        games.save()
