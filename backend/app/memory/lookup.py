"""Which past fixes the prompt shows: code filters and ranks, bge-m3 only breaks the last ties."""

import math
import re
from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Any

from app.memory.problem import f
from app.memory.store import FixStore

SHOWN = 3
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _fixed(record: Mapping[str, Any]) -> set[str]:
    return set(record["outcome"]["fixed_tags"])


def _key(record: Mapping[str, Any], now: set[str]) -> tuple[float, ...]:
    """Shared fixed tags, overlap of the whole problem's tags, misses cured, points of gap cured;
    smaller sorts first."""
    problem, outcome = record["problem"], record["outcome"]
    past = set(problem["tags"])
    return (
        -len(_fixed(record) & now),
        -round(len(past & now) / len(past | now), 6),
        -(outcome["misses_before"] - outcome["misses_after"]),
        -round(problem["gap"] - outcome["gap"], 1),
    )


def _cosine(a: list[float], b: list[float]) -> float:
    norm = math.hypot(*a) * math.hypot(*b)
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0.0


def ranked(
    store: FixStore, problem: Mapping[str, Any], records: list[dict[str, Any]]
) -> list[dict]:
    """The records that cured a cause the problem has, best first; the same order every time."""
    now = set(problem["tags"])
    found = [r for r in records if _fixed(r) & now]
    keys = {r["id"]: _key(r, now) for r in found}
    tied = len(set(keys.values())) < len(found)  # the embedding is only asked for to break a tie
    cosines: dict[str, float] = {}
    if tied:
        query = store.embedder.embed([problem["text"]])[0]
        vectors = store.vectors([r["id"] for r in found])
        cosines = {i: _cosine(query, v) for i, v in vectors.items()}

    def order(record: Mapping[str, Any]) -> tuple[Any, ...]:
        newer = -datetime.fromisoformat(record["stored_at"]).timestamp()
        cos = -round(cosines.get(record["id"], 0.0), 4)
        return (*keys[record["id"]], cos, newer, record["id"])

    return sorted(found, key=order)


def kind_of(record: Mapping[str, Any]) -> str:
    """The fix line without its numbers: the same moves, heights and places are one kind."""
    return NUMBER.sub("#", record["fix"]["text"])


def pick(
    store: FixStore,
    problem: Mapping[str, Any],
    round_no: int,
    run_id: str,
    exclude_map_ids: Collection[str] = (),
    limit: int = SHOWN,
) -> list[dict[str, Any]]:
    """The records to show for `problem`: fixes that helped in this round, from other runs, that
    cured a cause it has; the best of each kind, at most `limit`."""
    found = ranked(store, problem, store.helped(round_no, run_id, exclude_map_ids))
    best: dict[str, dict[str, Any]] = {}
    for record in found:
        best.setdefault(kind_of(record), record)
    return list(best.values())[:limit]


def _after(record: Mapping[str, Any]) -> str:
    problem, outcome = record["problem"], record["outcome"]
    pooled, loser = outcome["shares"]["pooled"], problem["losing_side"]
    if pooled is None:
        play = "no round was decided"
    elif loser:  # the side that lost before the fix, whatever it did after it
        play = f"the losing side won {f((pooled if loser == 'A' else 1 - pooled) * 100)}%"
    else:
        play = f"spawn A won {f(pooled * 100)}%"
    if outcome["band"] != "fair":
        play += f" ({outcome['band']})"
    failing = outcome["failing_must"]
    rules = "must rules still failing: " + ", ".join(f"rule {i}" for i in failing)
    return f"{play}; {rules if failing else 'no must rule failed'}"


def shown_line(record: Mapping[str, Any]) -> str:
    """One line for the prompt: the problem, the fix, what was measured after it."""
    return f"{record['problem']['text']} Fix: {record['fix']['text']}. After: {_after(record)}."
