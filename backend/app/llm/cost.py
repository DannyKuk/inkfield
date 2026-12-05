"""Cost of model calls: a row per call on the run, and a per-run budget cap."""

import sqlite3
import threading
import time
import tomllib
from collections.abc import Mapping
from contextlib import closing
from contextvars import ContextVar
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import httpx2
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
    seconds           REAL NOT NULL,
    error             TEXT,
    tag               TEXT,
    cached_tokens     INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0
)
"""
_LATER_COLUMNS = (
    ("tag", "TEXT"),
    ("cached_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("cache_write_tokens", "INTEGER NOT NULL DEFAULT 0"),
)
_LOCK = threading.Lock()  # one per process, so ledgers of the same run share it
_RUNNING: dict[tuple[str, str], dict[int, float]] = {}  # (db, run) -> running call -> reserve
_ticket_ids = iter(range(1, 1 << 62))
_STARTED: ContextVar[list[tuple[CostCallback, UUID]] | None] = ContextVar("_STARTED", default=None)


class BudgetExceeded(RuntimeError):
    """The run has spent, or reserved for running calls, its whole budget; no new call is made."""


class UnknownPrice(RuntimeError):
    """The model is not in the price file, so its cost could not be capped."""


@dataclass(frozen=True)
class Price:
    input: float = 0.0  # USD per million prompt tokens
    output: float = 0.0  # USD per million completion tokens
    per_call: float = 0.0  # flat USD per call (decision model)
    long_above: int = 0  # prompts over this many tokens use the `*_long` prices (0: no tier)
    input_long: float = 0.0
    output_long: float = 0.0
    cache_write: float | None = None  # USD per million tokens written to the cache; None: as input
    cache_read: float | None = None  # USD per million tokens read from the cache; None: as input
    cache_write_long: float | None = None
    cache_read_long: float | None = None


@dataclass(frozen=True)
class Call:
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    seconds: float
    error: str | None = None  # exception class of a failed call
    tag: str | None = None  # the part of the run that made it, e.g. a fix round
    cached_tokens: int = 0  # prompt tokens read from the provider's cache (part of prompt_tokens)
    cache_write_tokens: int = 0  # prompt tokens written to it (part of prompt_tokens)


def load_prices(path: Path = PRICES_FILE) -> dict[str, Price]:
    data = tomllib.loads(path.read_text())
    return {model: Price(**fields) for model, fields in data.get("models", {}).items()}


def load_reserve(path: Path = PRICES_FILE) -> float:
    """What a running call is assumed to cost (`call_reserve_usd` in the price file)."""
    return float(tomllib.loads(path.read_text())["call_reserve_usd"])


def price_of(
    model: str,
    prompt: int,
    completion: int,
    prices: Mapping[str, Price],
    cached: int = 0,
    cache_write: int = 0,
) -> float:
    """Cost of a call; `cached` and `cache_write` are parts of `prompt`."""
    try:
        p = prices[model]
    except KeyError:
        raise UnknownPrice(_no_price(model)) from None
    long = p.long_above and prompt > p.long_above
    rate_in, rate_out = (p.input_long, p.output_long) if long else (p.input, p.output)
    write, read = (p.cache_write_long, p.cache_read_long) if long else (p.cache_write, p.cache_read)
    write = rate_in if write is None else write
    read = rate_in if read is None else read
    plain = max(prompt - cached - cache_write, 0)
    total = plain * rate_in + cache_write * write + cached * read + completion * rate_out
    return p.per_call + total / 1_000_000


def settled_cost(
    prices: Mapping[str, Price],
    requested: str,
    prompt_tokens: int,
    completion_tokens: int,
    reported: float | None,
    answered: str | None,
    cached_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float:
    """The cost a finished call is saved with: the reported one, else the price file's, else 0."""
    if reported is not None:
        return reported
    name = answered if answered in prices else requested
    if name not in prices:
        return 0.0
    return price_of(
        name, prompt_tokens, completion_tokens, prices, cached_tokens, cache_write_tokens
    )


def requested_model(params: Mapping[str, Any] | None) -> str:
    """The model a call asked for, from LangChain's invocation params."""
    params = params or {}
    return params.get("model") or params.get("model_name") or "unknown"


def _no_price(model: str) -> str:
    return f"no price for model {model!r}: add it to {PRICES_FILE.name} before calling it"


class CallStore:
    """The `calls` table, in the same SQLite file as the runs table."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db, db:
            db.execute(SCHEMA)
            columns = {row[1] for row in db.execute("PRAGMA table_info(calls)")}
            for name, kind in _LATER_COLUMNS:  # a table made before calls had these
                if name in columns:
                    continue
                try:
                    db.execute(f"ALTER TABLE calls ADD COLUMN {name} {kind}")
                except sqlite3.OperationalError as err:  # another process added it first
                    if "duplicate column" not in str(err):
                        raise

    def _db(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self.path))

    def add(self, run_id: str, call: Call) -> None:
        with self._db() as db, db:
            db.execute(
                "INSERT INTO calls (run_id, at, model, prompt_tokens, completion_tokens, cost_usd,"
                " seconds, error, tag, cached_tokens, cache_write_tokens)"  # not-a-prompt: SQL
                " VALUES (?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, *_values(call)),
            )

    def calls(self, run_id: str) -> list[Call]:
        with self._db() as db:
            rows = db.execute(
                "SELECT model, prompt_tokens, completion_tokens, cost_usd, seconds, error, tag,"
                " cached_tokens, cache_write_tokens FROM calls WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        return [Call(*row) for row in rows]

    def total(self, run_id: str, tag: str | None = None) -> float:
        """The run's spend; with `tag`, only that tag's calls."""
        return self._one("SUM", run_id, tag)

    def dearest(self, run_id: str, tag: str | None = None) -> float:
        return self._one("MAX", run_id, tag)

    def _one(self, fn: str, run_id: str, tag: str | None) -> float:
        with self._db() as db:
            (value,) = db.execute(
                f"SELECT COALESCE({fn}(cost_usd), 0) FROM calls"
                " WHERE run_id = ? AND (? IS NULL OR tag = ?)",
                (run_id, tag, tag),
            ).fetchone()
        return value


def _values(call: Call) -> tuple[Any, ...]:
    return (
        call.model,
        call.prompt_tokens,
        call.completion_tokens,
        call.cost_usd,
        call.seconds,
        call.error,
        call.tag,
        call.cached_tokens,
        call.cache_write_tokens,
    )


class Ticket:
    """One running call: settle it with `finish` or `fail`, exactly once."""

    def __init__(
        self,
        ledger: RunLedger,
        model: str,
        free: bool,
        reserve: float,
        max_tokens: int | None = None,
    ) -> None:
        self.ledger, self.model, self.free, self.max_tokens = ledger, model, free, max_tokens
        self.id, self.reserve, self.started = next(_ticket_ids), reserve, time.monotonic()
        self.settled = False

    def finish(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float | None = None,
        model: str | None = None,
        cached_tokens: int = 0,
        cache_write_tokens: int = 0,
    ) -> Call:
        """Saves the call: the reported cost, else the price file's, else 0 for a free model."""
        cost_usd = settled_cost(
            self.ledger.prices,
            self.model,
            prompt_tokens,
            completion_tokens,
            cost_usd,
            model,
            cached_tokens,
            cache_write_tokens,
        )
        return self._settle(
            Call(
                model or self.model,
                prompt_tokens,
                completion_tokens,
                cost_usd,
                0,
                cached_tokens=cached_tokens,
                cache_write_tokens=cache_write_tokens,
            )
        )

    def fail(self, error: BaseException) -> Call:
        """Saves a call that raised, with the error class: cost 0 if no answer came, else the
        answer's billed cost, or the worst case when it can't be read."""
        prices, name = self.ledger.prices, self.model
        got = billed(error)
        if got is None:
            return self._settle(Call(name, 0, 0, 0.0, 0, type(error).__name__))
        prompt, completion, cost, cached, written = got
        if cost is None and name not in prices:
            cost = 0.0  # a free model
        elif cost is None and (prompt or completion):
            cost = price_of(name, prompt, completion, prices, cached, written)
        elif cost is None:
            worst = price_of(name, 0, self.max_tokens, prices) if self.max_tokens else 0.0
            cost = max(self.reserve, worst)
        call = Call(
            name,
            prompt,
            completion,
            cost,
            0,
            type(error).__name__,
            cached_tokens=cached,
            cache_write_tokens=written,
        )
        return self._settle(call)

    def _settle(self, call: Call) -> Call:
        call = replace(call, seconds=round(time.monotonic() - self.started, 3), tag=self.ledger.tag)
        with _LOCK:
            if self.settled:
                raise RuntimeError("this call is already recorded")
            self.settled = True
            _RUNNING[self.ledger.key].pop(self.id, None)
            self.ledger.store.add(self.ledger.run_id, call)
        return call


class RunLedger:
    """Records every call of one run and stops new ones once the budget is used up."""

    def __init__(
        self,
        store: CallStore,
        run_id: str,
        budget_usd: float,
        prices: Mapping[str, Price] | None = None,
        reserve_usd: float | None = None,
        tag: str | None = None,
    ) -> None:
        self.store, self.run_id, self.budget_usd, self.tag = store, run_id, budget_usd, tag
        self.reserve_usd = load_reserve() if reserve_usd is None else reserve_usd
        self.prices = load_prices() if prices is None else prices
        self.key = (str(store.path), run_id)

    @property
    def spent(self) -> float:
        return self.store.total(self.run_id)  # from the table, so a restart keeps the count

    def start(self, model: str, free: bool = False, max_tokens: int | None = None) -> Ticket:
        """Before a call: refuses an unpriced model or a spent budget, else reserves for it."""
        priced = model in self.prices
        if not priced and not free:
            raise UnknownPrice(_no_price(model))
        with _LOCK:
            running = _RUNNING.setdefault(self.key, {})
            spent, reserved = self.store.total(self.run_id), sum(running.values())
            if spent + reserved >= self.budget_usd:
                raise BudgetExceeded(self._message(spent, reserved))
            reserve = max(self.reserve_usd, self.store.dearest(self.run_id)) if priced else 0.0
            ticket = Ticket(self, model, free, reserve, max_tokens)
            running[ticket.id] = reserve
        return ticket

    def _message(self, spent: float, reserved: float) -> str:
        done = len(self.store.calls(self.run_id))
        why = (
            f"${spent:.4f} spent on {done} model calls"
            if spent >= self.budget_usd
            else f"${spent:.4f} spent and ${reserved:.4f} reserved for calls still running"
        )
        return (
            f"Run {self.run_id} stopped: its budget of ${self.budget_usd:.4f} is used up ({why}). "
            "Raise RUN_BUDGET_USD to let it continue."
        )


def billed(error: BaseException) -> tuple[int, int, float | None, int, int] | None:
    """(prompt, completion, cost or None, cached, written) of an answer that came and was billed
    although the client then raised on it (cut at the length limit, unreadable tool arguments);
    None if none."""
    usage = getattr(getattr(error, "completion", None), "usage", None)  # openai's finish errors
    if usage is not None and hasattr(usage, "model_dump"):
        return usage_from_body({"usage": usage.model_dump()})
    response = getattr(error, "response", None)  # LangChain puts the raw answer here
    if not isinstance(response, (httpx.Response, httpx2.Response)) or not response.is_success:
        return None
    try:
        body = response.json()
    except Exception:  # unread stream or not JSON: billed, cost unknown
        return (0, 0, None, 0, 0)
    return usage_from_body(body) if isinstance(body, Mapping) else (0, 0, None, 0, 0)


def usage_from_body(body: Mapping[str, Any]) -> tuple[int, int, float | None, int, int]:
    """(prompt tokens, completion tokens, reported cost, cached, written) from a body's `usage`,
    in OpenAI or Anthropic names; the prompt counts the cached and written tokens."""
    usage = body.get("usage") or {}
    read = int(usage.get("cache_read_input_tokens") or 0)
    written = int(usage.get("cache_creation_input_tokens") or 0)
    details = usage.get("prompt_tokens_details") or {}
    read = read or int(details.get("cached_tokens") or 0)
    prompt = int(usage.get("prompt_tokens") or 0) or (
        int(usage.get("input_tokens") or 0) + read + written
    )
    completion = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    return prompt, completion, usage.get("cost"), read, written


class CancelSafe:
    """Mixin for chat models: a call that is cancelled or cut short still settles its ticket."""

    # Here, not lower: a cancel can land after the start callbacks reserved, before LangChain's try.
    async def agenerate(self, *args, **kwargs):
        started: list[tuple[CostCallback, UUID]] = []
        token = _STARTED.set(started)
        try:
            return await super().agenerate(*args, **kwargs)  # type: ignore[misc]
        except BaseException as error:
            _abandon(started, error)
            raise
        finally:
            _STARTED.reset(token)

    async def astream(self, *args, **kwargs):
        started: list[tuple[CostCallback, UUID]] = []
        chunks = super().astream(*args, **kwargs)  # type: ignore[misc]
        try:
            while True:
                token = _STARTED.set(started)  # set per step: a generator must not leak it
                try:
                    chunk = await anext(chunks)
                except StopAsyncIteration:
                    return
                finally:
                    _STARTED.reset(token)
                yield chunk
        except BaseException as error:
            await chunks.aclose()
            _abandon(started, error)
            raise


def _abandon(started: list[tuple[CostCallback, UUID]], error: BaseException) -> None:
    """Fails the tickets of a call that ended in `error` and were not settled yet."""
    for callback, run_id in started:
        callback.on_llm_error(error, run_id=run_id)


class CostCallback(BaseCallbackHandler):
    """LangChain callback: reserves before each call, saves a row when it ends or fails."""

    raise_error = True  # so BudgetExceeded stops the call instead of being logged
    run_inline = True

    def __init__(self, ledger: RunLedger, free: bool = False) -> None:
        self.ledger, self.free = ledger, free
        self._running: dict[UUID, Ticket] = {}

    def on_chat_model_start(self, serialized, messages, *, run_id: UUID, **kwargs: Any) -> None:
        self._start(run_id, kwargs)

    def on_llm_start(self, serialized, prompts, *, run_id: UUID, **kwargs: Any) -> None:
        self._start(run_id, kwargs)

    def _start(self, run_id: UUID, kwargs: dict[str, Any]) -> None:
        params = kwargs.get("invocation_params") or {}
        model = requested_model(params)
        limit = params.get("max_tokens") or params.get("max_completion_tokens")
        limit = limit if isinstance(limit, int) and not isinstance(limit, bool) else None
        self._running[run_id] = self.ledger.start(model, free=self.free, max_tokens=limit)
        if (started := _STARTED.get()) is not None:
            started.append((self, run_id))

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        if ticket := self._running.pop(run_id, None):
            ticket.fail(error)

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        ticket = self._running.pop(run_id, None)
        if ticket is None:
            return
        ticket.finish(**usage_of(response))


def usage_of(response: LLMResult) -> dict[str, Any]:
    """The `Ticket.finish` arguments an answer carries: tokens, the reported cost, the model."""
    output = response.llm_output or {}
    usage = output.get("token_usage") or {}
    generations = [g for row in response.generations for g in row]
    infos = [g.generation_info or {} for g in generations]  # streamed answers carry it here
    metas = [getattr(g, "message", None) for g in generations]
    metas = [getattr(m, "usage_metadata", None) or {} for m in metas]
    cost = usage.get("cost")
    if cost is None:
        cost = next((i["cost"] for i in infos if i.get("cost") is not None), None)
    details = [m.get("input_token_details") or {} for m in metas]
    cached = sum(int(d.get("cache_read") or 0) for d in details)
    written = sum(
        int(d.get("cache_creation") or 0)
        + int(d.get("ephemeral_5m_input_tokens") or 0)
        + int(d.get("ephemeral_1h_input_tokens") or 0)
        for d in details
    )
    return {
        "prompt_tokens": sum(int(m.get("input_tokens") or 0) for m in metas)
        or int(usage.get("prompt_tokens") or 0),
        "completion_tokens": sum(int(m.get("output_tokens") or 0) for m in metas)
        or int(usage.get("completion_tokens") or 0),
        "cost_usd": cost,
        "model": output.get("model_name")
        or next((i["model_name"] for i in infos if "model_name" in i), None),
        "cached_tokens": cached,
        "cache_write_tokens": written,
    }


def ledger_for(run_id: str, settings: Settings | None = None, tag: str | None = None) -> RunLedger:
    """The ledger of a run, stored beside the runs table, capped by `RUN_BUDGET_USD`; its calls
    carry `tag`."""
    from app.agent.runs import RUNS_DB  # here, not at the top: the agent will import this module

    s = settings or get_settings()
    return RunLedger(CallStore(s.runs_dir / RUNS_DB), run_id, s.run_budget_usd, tag=tag)
