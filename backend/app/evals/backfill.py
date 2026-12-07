"""One-off: add the earlier fix-run and fix-memory results to the log, once."""

from pathlib import Path
from typing import Any

from app.evals.results import append_result, read_results

LUNA = "openai/gpt-6-luna"
GOAL_BAR = "A 45-55% on all three shares and every must rule passes"
GAP_BAR = "gap <= 5 pp"
RUNS_COMMAND = "scripts/test.sh tests/test_fix_runs_recorded.py"
MEMORY_COMMAND = "cd backend && uv run python -m tests.eval_fix_memory run"

# case, rounds, goal met, final gap (pp), requests, cost; latest table
FIX_RUNS = (
    ("paper", 4, False, 2.4, 32, 0.023370),
    ("no_cover_on_a", 4, True, 2.1, 35, 0.024298),
    ("x_near_b", 2, True, 1.9, 17, 0.010205),
)

# case, memory arm, repeat, rounds to goal (never = 5), requests, paid, refusals; per-run table
FIX_MEMORY = (
    ("no_cover_on_b", "off", 1, 3, 16, 0.0138, 0),
    ("no_cover_on_b", "on", 1, 3, 15, 0.0035, 0),
    ("no_cover_on_b", "off", 2, 3, 25, 0.0181, 0),
    ("no_cover_on_b", "on", 2, 5, 34, 0.0160, 1),
    ("no_cover_on_b", "off", 3, 5, 34, 0.0273, 0),
    ("no_cover_on_b", "on", 3, 3, 15, 0.0023, 0),
    ("x_near_a", "off", 1, 2, 10, 0.0076, 3),
    ("x_near_a", "on", 1, 2, 12, 0.0073, 0),
    ("x_near_a", "off", 2, 2, 11, 0.0082, 3),
    ("x_near_a", "on", 2, 2, 12, 0.0072, 0),
    ("x_near_a", "off", 3, 2, 16, 0.0093, 0),
    ("x_near_a", "on", 3, 2, 8, 0.0064, 0),
)


def _base(date: str, commit: str, eval_name: str, run_id: str, arm: str, case: str) -> dict:
    return {
        "date": date,
        "commit": commit,
        "eval": eval_name,
        "run_id": run_id,
        "arm": arm,
        "provider": "openrouter",
        "case": case,
        "backfilled": True,
    }


def backfill_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for case, rounds, met, gap, requests, cost in FIX_RUNS:
        base = _base(
            "2026-12-04", "59a4a8eb", "fix-runs", f"fix-runs-2026-12-04-{case}", LUNA, case
        )
        base["command"] = RUNS_COMMAND
        rows += [
            {**base, "metric": "goal_met", "value": int(met), "unit": "bool", "pass_bar": GOAL_BAR,
             "passed": met, "cost_usd": cost},
            {**base, "metric": "gap", "value": gap, "unit": "pp", "pass_bar": GAP_BAR,
             "passed": gap <= 5},
            {**base, "metric": "rounds", "value": rounds, "unit": "rounds"},
            {**base, "metric": "requests", "value": requests, "unit": "requests"},
        ]  # fmt: skip
    for case, memory, rep, rounds, requests, cost, refusals in FIX_MEMORY:
        arm = f"{LUNA}, memory {memory}"
        run_id = f"fix-memory-2026-12-02-{case}-{memory}-{rep}"
        base = _base("2026-12-02", "df8424fd", "fix-memory", run_id, arm, case)
        base |= {"command": MEMORY_COMMAND, "stale": True}
        rows += [
            {**base, "metric": "rounds_to_goal", "value": rounds, "unit": "rounds",
             "pass_bar": "goal met within 4 rounds (never = 5)", "passed": rounds <= 4,
             "cost_usd": cost},
            {**base, "metric": "requests", "value": requests, "unit": "requests"},
            {**base, "metric": "refusals", "value": refusals, "unit": "refusals"},
        ]  # fmt: skip
    return rows


def backfill(path: Path | None = None) -> int:
    """Append the rows once; a log that already holds backfilled lines is left alone."""
    if any(r.get("backfilled") for r in read_results(path)):
        return 0
    rows = backfill_rows()
    for row in rows:
        append_result(row, path, unmoded=True)
    return len(rows)


if __name__ == "__main__":
    print(f"added {backfill()} lines")
