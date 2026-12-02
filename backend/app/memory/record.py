"""One record per approved card: the problem before, the fix in words, what was measured after."""

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from app.fixes.actions import parse_actions
from app.fixes.outcome import goal_misses
from app.fixes.rank import IMPROVE_POINTS, improves
from app.fixes.rank import gap as play_gap
from app.layout import Layout
from app.memory.fix_text import action_kinds, fix_line
from app.memory.problem import EPS, SIDE_TAGS, Roles, band, problem_of, shares


def record_id(run_id: str, pass_no: int, round_no: int) -> str:
    return f"{run_id}:{pass_no}:{round_no}"


def map_id(first_layout: Mapping[str, Any]) -> str:
    """SHA-256 of the as-drawn layout as canonical JSON."""
    canonical = Layout.model_validate(first_layout).model_dump(mode="json")
    text = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _failing_musts(check: Mapping[str, Any]) -> list[int]:
    return [r["id"] for r in check["rules"] if r["kind"] == "must" and not r["passed"]]


def _misses(check: Mapping[str, Any], playtest: Mapping[str, Any]) -> int:
    return goal_misses(len(_failing_musts(check)), playtest)


def begin(
    *,
    run_id: str,
    pass_no: int,
    round_no: int,
    first_layout: Mapping[str, Any],
    layout: Mapping[str, Any],
    check: Mapping[str, Any],
    playtest: Mapping[str, Any],
    card: Mapping[str, Any],
    version: int,
) -> dict[str, Any]:
    """What is known when the card is applied: the round's numbers before the fix, with the card.

    Plain JSON, kept in the graph state until the playtest after the fix has run."""
    before = Layout.model_validate(layout)
    problem = problem_of(before, check, playtest, round_no)
    problem["misses"] = _misses(check, playtest)
    actions = parse_actions(round_no, card["actions"])
    fix = {
        "kinds": action_kinds(actions),
        "text": fix_line(before, actions, check, Roles(problem["losing_side"])),
        "cost": card["cost"],
        "actions": card["actions"],
        "retest": {k: card[k]["a_win_rate"] for k in ("normal", "swapped")},
    }
    return {
        "id": record_id(run_id, pass_no, round_no),
        "run_id": run_id,
        "map_id": map_id(first_layout),
        "pass": pass_no,
        "round": round_no,
        "map_size_m": list(before.size_m),
        "version": version,  # the layout version the fix made: the playtest must be of it
        "problem": problem,
        "fix": fix,
    }


def finish(
    pending: Mapping[str, Any],
    check: Mapping[str, Any],
    playtest: Mapping[str, Any],
    now: datetime | None = None,
) -> dict[str, Any]:
    """The record: `pending` with the check and playtest of the map after the fix."""
    problem = pending["problem"]
    gap_after, misses_after = round(play_gap(playtest), 6), _misses(check, playtest)
    still = set(_failing_musts(check))
    fixed = [t for t in problem["tags"] if t.startswith("rule_") and int(t[5:]) not in still]
    if problem["gap"] - gap_after >= IMPROVE_POINTS - EPS:
        fixed += [t for t in problem["tags"] if t in SIDE_TAGS]
    after = SimpleNamespace(misses=misses_after, gap=gap_after, cost=0.0)
    return {
        **{k: v for k, v in pending.items() if k != "version"},
        "stored_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "outcome": {
            "failing_must": sorted(still),
            "shares": shares(playtest),
            "gap": gap_after,
            "band": band(playtest),
            "misses_before": problem["misses"],
            "misses_after": misses_after,
            "fixed_tags": fixed,
            "helped": improves(after, problem["misses"], problem["gap"]),
            "goal_met": misses_after == 0,
        },
    }
