"""Append-only machine log of eval results."""

import datetime
import json
import math
import re
from pathlib import Path
from typing import Any

RESULTS_PATH = Path(__file__).resolve().parents[3] / "docs" / "evals" / "results.jsonl"

FIELDS = (
    "date",
    "commit",
    "eval",
    "run_id",
    "arm",
    "provider",
    "machine",
    "case",
    "metric",
    "value",
    "unit",
    "pass_bar",
    "passed",
    "cost_usd",
    "cached_tokens",
    "seconds",
    "prompt_versions",
    "command",
    "mode",
)
REQUIRED = ("date", "commit", "eval", "run_id", "arm", "metric", "value")
FLAGS = ("backfilled", "stale")
_STRINGS = (
    "commit",
    "eval",
    "run_id",
    "arm",
    "provider",
    "machine",
    "case",
    "metric",
    "unit",
    "pass_bar",
    "command",
    "mode",
)
_NUMBERS = ("value", "cost_usd", "cached_tokens", "seconds")
MODES = ("live", "replay")
PROVIDERS = ("openrouter", "anthropic", "claude-cli", "lmstudio")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class ResultError(ValueError):
    pass


def default_run_id(eval_name: str) -> str:
    """`<eval>-<date>-<time>`: a re-run on the same day is a new run, not a duplicate."""
    return f"{eval_name}-{datetime.datetime.now():%Y-%m-%d-%H%M%S}"


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def validate_result(row: dict[str, Any]) -> dict[str, Any]:
    """Return the row with every field present (None where unknown), or raise."""
    unknown = set(row) - set(FIELDS) - set(FLAGS)
    if unknown:
        raise ResultError(f"unknown fields: {sorted(unknown)}")
    missing = [f for f in REQUIRED if row.get(f) is None]
    if missing:
        raise ResultError(f"missing fields: {missing}")
    full: dict[str, Any] = {f: row.get(f) for f in FIELDS}
    if not isinstance(full["date"], str) or not _DATE.fullmatch(full["date"]):
        raise ResultError("date must be YYYY-MM-DD")
    for f in _STRINGS:
        if full[f] is not None and (not isinstance(full[f], str) or not full[f]):
            raise ResultError(f"{f} must be a non-empty string")
    if full["mode"] is not None and full["mode"] not in MODES:
        raise ResultError(f"mode must be one of {MODES}")
    if full["provider"] is not None and full["provider"] not in PROVIDERS:
        raise ResultError(f"provider must be one of {PROVIDERS}")
    for f in _NUMBERS:
        if full[f] is not None and not _number(full[f]):
            raise ResultError(f"{f} must be a number")
    if full["passed"] is not None and not isinstance(full["passed"], bool):
        raise ResultError("passed must be true or false")
    pv = full["prompt_versions"]
    if pv is not None and not (
        isinstance(pv, dict)
        and all(isinstance(k, str) and isinstance(v, str) for k, v in pv.items())
    ):
        raise ResultError("prompt_versions must map prompt name to version")
    for f in FLAGS:
        if f in row:
            if row[f] is not True:
                raise ResultError(f"{f} is only written as true")
            full[f] = True
    return full


def append_result(
    row: dict[str, Any], path: Path | None = None, *, unmoded: bool = False
) -> dict[str, Any]:
    """Validate and append one line; existing lines are never touched. A line needs its `mode`
    (live or replay) unless `unmoded`, which only the backfill of old runs sets."""
    full = validate_result(row)
    if full["mode"] is None and not unmoded:
        raise ResultError(f"mode is required: one of {MODES}")
    target = path or RESULTS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(full, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    return full


def read_results(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or RESULTS_PATH
    if not target.exists():
        return []
    lines = target.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]
