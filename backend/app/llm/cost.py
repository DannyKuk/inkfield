"""Cost of model calls: one row per call on the run, and a per-run budget cap.

LangChain models report through `CostCallback`; a plain HTTP client (the decision model) calls
`RunLedger.check()` before and `RunLedger.record()` after each call. The cap is checked before a
call, so a run can pass it by at most one call.
"""

import sqlite3
import time
import tomllib
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from app.settings import REPO_ROOT, Settings, get_settings

PRICES_FILE = REPO_ROOT / "config" / "model_prices.toml"
SCHEMA = """
-- # not-a-prompt: SQL
CREATE TABLE IF NOT EXISTS calls (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id            TEXT NOT NULL,
    at                TEXT NOT NULL,
    model             TEXT NOT NULL,
    prompt_tokens     INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    cost_usd          REAL NOT NULL,
    seconds           REAL NOT NULL
)
"""


class BudgetExceeded(RuntimeError):
    """The run has spent its budget; no further model call is made."""


class UnknownPrice(RuntimeError):
    """A call had no reported cost and its model is not in the price file."""


@dataclass(frozen=True)
class Price:
    input: float = 0.0  # USD per million prompt tokens
    output: float = 0.0  # USD per million completion tokens
    per_call: float = 0.0  # flat USD per call (decision model)


@dataclass(frozen=True)
class Call:
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    seconds: float


def load_prices(path: Path = PRICES_FILE) -> dict[str, Price]:
    data = tomllib.loads(path.read_text())
    return {model: Price(**fields) for model, fields in data.get("models", {}).items()}


def price_of(call_model: str, prompt: int, completion: int, prices: Mapping[str, Price]) -> float:
    try:
        p = prices[call_model]
    except KeyError:
        raise UnknownPrice(f"no price for model {call_model!r} in {PRICES_FILE.name}") from None
    return p.per_call + (prompt * p.input + completion * p.output) / 1_000_000


class CallStore:
    """The `calls` table, in the same SQLite file as the runs table."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(SCHEMA)

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self.path))

    def add(self, run_id: str, call: Call) -> None:
        with self._db() as db, db:
            db.execute(
                "INSERT INTO calls (run_id, at, model, prompt_tokens, completion_tokens, cost_usd,"
                " seconds) VALUES (?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), ?, ?, ?, ?, ?)",
                (run_id, *_values(call)),
            )

    def calls(self, run_id: str) -> list[Call]:
        with self._db() as db:
            rows = db.execute(
                "SELECT model, prompt_tokens, completion_tokens, cost_usd, seconds FROM calls"
                " WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        return [Call(*row) for row in rows]

    def total(self, run_id: str) -> float:
        with self._db() as db:
            (total,) = db.execute(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM calls WHERE run_id = ?", (run_id,)
            ).fetchone()
        return total


def _values(call: Call) -> tuple[Any, ...]:
    return (call.model, call.prompt_tokens, call.completion_tokens, call.cost_usd, call.seconds)


class RunLedger:
    """Records every call of one run and refuses new ones once the budget is spent."""

    def __init__(
        self,
        store: CallStore,
        run_id: str,
        budget_usd: float,
        prices: Mapping[str, Price] | None = None,
    ) -> None:
        self.store, self.run_id, self.budget_usd = store, run_id, budget_usd
        self.prices = load_prices() if prices is None else prices

    @property
    def spent(self) -> float:
        return self.store.total(self.run_id)  # from the table, so a restart keeps the count

    def check(self) -> None:
        spent = self.spent
        if spent >= self.budget_usd:
            raise BudgetExceeded(
                f"Run {self.run_id} stopped: its budget of ${self.budget_usd:.4f} is used up "
                f"(${spent:.4f} spent on {len(self.store.calls(self.run_id))} model calls). "
                "Raise RUN_BUDGET_USD to let it continue."
            )

    def record(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        seconds: float,
        cost_usd: float | None = None,
        free: bool = False,
    ) -> Call:
        """Saves one call: reported cost, else the price file, else 0 for a free (local) model."""
        unpriced = False
        if cost_usd is None:
            if model in self.prices:
                cost_usd = price_of(model, prompt_tokens, completion_tokens, self.prices)
            else:
                cost_usd, unpriced = 0.0, not free
        call = Call(model, prompt_tokens, completion_tokens, cost_usd, round(seconds, 3))
        self.store.add(self.run_id, call)  # saved even when unpriced: the call happened
        if unpriced:
            raise UnknownPrice(f"no price for model {model!r} in {PRICES_FILE.name}")
        return call


def usage_from_body(body: Mapping[str, Any]) -> tuple[int, int, float | None]:
    """(prompt tokens, completion tokens, reported cost) from a response body's `usage`."""
    usage = body.get("usage") or {}
    return (
        int(usage.get("prompt_tokens") or 0),
        int(usage.get("completion_tokens") or 0),
        usage.get("cost"),
    )


class CostCallback(BaseCallbackHandler):
    """LangChain callback: budget check before each call, one ledger row after it."""

    raise_error = True  # so BudgetExceeded stops the call instead of being logged
    run_inline = True

    def __init__(self, ledger: RunLedger, free: bool = False) -> None:
        self.ledger, self.free = ledger, free
        self._started: dict[UUID, tuple[float, str | None]] = {}

    def on_chat_model_start(self, serialized, messages, *, run_id: UUID, **kwargs: Any) -> None:
        self._start(run_id, kwargs)

    def on_llm_start(self, serialized, prompts, *, run_id: UUID, **kwargs: Any) -> None:
        self._start(run_id, kwargs)

    def _start(self, run_id: UUID, kwargs: dict[str, Any]) -> None:
        self.ledger.check()
        params = kwargs.get("invocation_params") or {}
        model = params.get("model") or params.get("model_name")
        self._started[run_id] = (time.monotonic(), model)

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._started.pop(run_id, None)

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        started, asked = self._started.pop(run_id, (time.monotonic(), None))
        seconds = time.monotonic() - started
        output = response.llm_output or {}
        usage = output.get("token_usage") or {}
        message = (
            getattr(response.generations[0][0], "message", None) if response.generations else None
        )
        meta = getattr(message, "usage_metadata", None) or {}
        self.ledger.record(
            model=output.get("model_name") or asked or "unknown",
            prompt_tokens=int(meta.get("input_tokens") or usage.get("prompt_tokens") or 0),
            completion_tokens=int(meta.get("output_tokens") or usage.get("completion_tokens") or 0),
            seconds=seconds,
            cost_usd=usage.get("cost"),
            free=self.free,
        )


def ledger_for(run_id: str, settings: Settings | None = None) -> RunLedger:
    """The ledger of a run, stored beside the runs table, capped by `RUN_BUDGET_USD`."""
    from app.agent.runs import RUNS_DB  # here, not at the top: the agent will import this module

    s = settings or get_settings()
    return RunLedger(CallStore(s.runs_dir / RUNS_DB), run_id, s.run_budget_usd)
