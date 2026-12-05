"""Rules and bots on each eval map and planted base, as the app plays them: a Markdown table.

    cd backend && uv run python -m scripts.measure_eval_maps [--rounds N] [names ...]

Bots: the playtest stage's own run (4 x 1000 rounds per side, seeds 0-3) unless --rounds plays a
quick N per side. "Outside 45-55" means the 95 % interval of spawn A's share lies outside 45-55 %.
"""

import argparse
import asyncio

from app.agent.check_stage import check_layout
from app.agent.playtest_stage import FAIR_BAND, playtest_layout
from app.bots import run
from scripts.make_eval_maps import MAPS, to_layout


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}"


def interval(ci) -> str:
    return "-" if not ci else f"{pct(ci[0])}-{pct(ci[1])}"


def play(layout, rounds: int | None) -> dict:
    if rounds:
        return run(layout, rounds=rounds, seed=0).to_dict()
    return asyncio.run(playtest_layout(layout.model_dump(mode="json"), 0, lambda _: None))


def row(name: str, layout, rounds: int | None) -> str:
    rules = check_layout(layout.model_dump(mode="json"))
    failing = [r for r in rules["rules"] if not r["passed"]]
    must = ", ".join(str(r["id"]) for r in failing if r["kind"] == "must") or "none"
    suggest = ", ".join(str(r["id"]) for r in failing if r["kind"] == "suggest") or "none"
    p = play(layout, rounds)
    ci = p["spawn_a_win_ci95"]
    outside = bool(ci) and (ci[1] < FAIR_BAND[0] or ci[0] > FAIR_BAND[1])
    return (
        f"| {name} | {must} | {suggest} | {pct(p['normal']['a_win_rate'])} "
        f"| {pct(p['swapped']['a_win_rate'])} | {pct(p['spawn_a_win_rate'])} | {interval(ci)} "
        f"| {'yes' if outside else 'no'} |"
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, help="a quick run of N rounds per side instead")
    ap.add_argument("names", nargs="*")
    args = ap.parse_args()
    print(
        "| Map | Must rules failing | Suggest rules failing | A as laid out % | A swapped % "
        "| Spawn A side % | 95 % interval | Outside 45-55 |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for m in MAPS:
        if args.names and m.name not in args.names:
            continue
        if m.base:
            print(row(f"{m.name} (base)", to_layout(m.base()), args.rounds), flush=True)
        print(row(m.name, to_layout(m.build()), args.rounds), flush=True)


if __name__ == "__main__":
    main()
