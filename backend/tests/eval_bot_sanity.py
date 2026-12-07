"""The bot-sanity eval: symmetric maps should play 50 +/- 5 %, planted imbalances should not.

    cd backend && uv run python -m tests.eval_bot_sanity [--maps NAME ...] [--run-id ID] [--no-log]

Each map is played as the app plays it (the playtest stage: 4 x 1000 rounds per side, seeds 0-3)
and every share goes to the log as it finishes, so a long sweep can be split with `--maps`.
"""

import argparse
import asyncio
import datetime
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agent.playtest_stage import BATCHES, FAIR_BAND, ROUNDS_PER_BATCH, playtest_layout
from app.evals.results import append_result, default_run_id
from app.layout import Layout
from scripts.make_eval_maps import MAPS, to_layout
from tests.eval_rule_cases import commit, machine
from tests.fix_runs import FIXTURES
from tests.test_bots_sim import mirrored

EVAL = "bot-sanity"
ARM = f"bots-{BATCHES}x{ROUNDS_PER_BATCH}"
COMMAND = "cd backend && uv run python -m tests.eval_bot_sanity"
MIRRORED_BAR = "all three shares within 45-55 %"
PLANTED_BAR = "95 % interval of the spawn A side's share outside 45-55 %"
SHARES = (
    ("share_as_laid_out", lambda r: r["normal"]["a_win_rate"], lambda r: r["normal"]["a_win_ci95"]),
    ("share_swapped", lambda r: r["swapped"]["a_win_rate"], lambda r: r["swapped"]["a_win_ci95"]),
    ("share_spawn_a", lambda r: r["spawn_a_win_rate"], lambda r: r["spawn_a_win_ci95"]),
)


@dataclass(frozen=True)
class Case:
    name: str
    kind: str  # "mirrored" (symmetric by construction) or "planted" (one known imbalance)
    layout: Callable[[], Layout]
    says: str


def fair(m) -> Case:
    """A hand-drawn map's symmetric version: the map itself, or the base of a planted one."""
    name = f"{m.name}-base" if m.base else m.name
    return Case(name, "mirrored", lambda: to_layout((m.base or m.build)()), f"{m.title}, fair")


def fixture(name: str, says: str) -> Case:
    path = FIXTURES / f"{name}.layout.json"
    return Case(name, "planted", lambda: Layout.model_validate_json(path.read_text()), says)


def eval_maps() -> list[Case]:
    out = [Case("mirrored-arena", "mirrored", mirrored, "the bots' own mirrored test map")]
    out += [fair(m) for m in MAPS]
    out += [
        Case(m.name, "planted", lambda m=m: to_layout(m.build()), m.planted) for m in MAPS if m.base
    ]
    out += [
        fixture("planted-no-cover-a", "no cover on A's side"),
        fixture("planted-x-near-b", "X beside B"),
    ]
    return out


CASES = eval_maps()


def in_band(share: float | None) -> bool:
    return share is not None and FAIR_BAND[0] <= share <= FAIR_BAND[1]


def outside_band(ci: list[float] | tuple[float, float] | None) -> bool:
    return bool(ci) and (ci[1] < FAIR_BAND[0] or ci[0] > FAIR_BAND[1])  # type: ignore[index]


def rows(case: Case, result: dict[str, Any], run_id: str, seconds: float, sha: str) -> list[dict]:
    base = {
        "date": datetime.date.today().isoformat(),
        "commit": sha,
        "eval": EVAL,
        "run_id": run_id,
        "arm": ARM,
        "machine": machine(),
        "case": case.name,
        "unit": "%",
        "pass_bar": MIRRORED_BAR if case.kind == "mirrored" else PLANTED_BAR,
        "seconds": round(seconds, 1),
        "command": COMMAND,
        "mode": "replay",
    }
    out = []
    for metric, share, interval in SHARES:
        value, ci = share(result), interval(result)
        if value is None:
            continue
        if case.kind == "mirrored":
            passed = in_band(value)
        else:
            passed = outside_band(ci) if metric == "share_spawn_a" else None
        out.append({**base, "metric": metric, "value": round(100 * value, 2), "passed": passed})
        if ci:
            for end, v in zip(("low", "high"), ci, strict=True):
                out.append({**base, "metric": f"{metric}_ci95_{end}", "value": round(100 * v, 2),
                            "pass_bar": None, "passed": None})  # fmt: skip
    return out


def failure_row(case: Case, run_id: str, seconds: float, sha: str, why: str) -> dict:
    return {
        "date": datetime.date.today().isoformat(),
        "commit": sha,
        "eval": EVAL,
        "run_id": run_id,
        "arm": ARM,
        "machine": machine(),
        "case": case.name,
        "metric": "run_failed",
        "value": 1,
        "unit": "bool",
        "pass_bar": MIRRORED_BAR if case.kind == "mirrored" else PLANTED_BAR,
        "passed": False,
        "seconds": round(seconds, 1),
        "command": f"{COMMAND} --maps {case.name} ({why})",
        "mode": "replay",
    }


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}"


def line(case: Case, result: dict[str, Any]) -> str:
    ci = result["spawn_a_win_ci95"]
    ok = (
        all(in_band(s(result)) for _, s, _ in SHARES)
        if case.kind == "mirrored"
        else outside_band(ci)
    )
    return (
        f"| {case.name} | {case.kind} | {pct(result['normal']['a_win_rate'])} "
        f"| {pct(result['swapped']['a_win_rate'])} | {pct(result['spawn_a_win_rate'])} "
        f"| {pct(ci[0]) + '-' + pct(ci[1]) if ci else '-'} | {'met' if ok else 'FAILED'} |"
    )


def play(case: Case) -> dict[str, Any]:
    return asyncio.run(playtest_layout(case.layout().model_dump(mode="json"), 0, lambda _: None))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--maps", nargs="*", help="case names (default: all)")
    ap.add_argument("--list", action="store_true", help="print the case names and stop")
    ap.add_argument("--run-id", default=default_run_id(EVAL), help="default: eval, date, time")
    ap.add_argument("--no-log", action="store_true", help="print the table, write no lines")
    args = ap.parse_args(argv)
    if args.list:
        print("\n".join(f"{c.name}  {c.kind}  {c.says}" for c in CASES))
        return 0
    names = {c.name for c in CASES}
    if unknown := set(args.maps or ()) - names:
        print(f"unknown cases: {sorted(unknown)}", file=sys.stderr)
        return 2
    chosen = [c for c in CASES if not args.maps or c.name in args.maps]
    sha = commit()
    print("| Case | Kind | A as laid out % | A swapped % | Spawn A side % | 95 % interval | Bar |")
    print("|---|---|---|---|---|---|---|")
    failed = False
    for case in chosen:
        started = time.monotonic()
        try:
            result = play(case)
        except Exception as error:  # a failed run is a logged result too
            seconds = time.monotonic() - started
            print(
                f"| {case.name} | {case.kind} | run failed: {type(error).__name__} | | | | FAILED |"
            )
            if not args.no_log:
                append_result(failure_row(case, args.run_id, seconds, sha, type(error).__name__))
            failed = True
            continue
        seconds = time.monotonic() - started
        print(line(case, result), flush=True)
        if not args.no_log:
            for row in rows(case, result, args.run_id, seconds, sha):
                append_result(row)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
