"""Win rate of a layout with X moved to given points: same settings as a fix round's re-test."""

import argparse
import json
import sys
import time

from app.bots.playtest import run
from app.layout import Layout


def play(layout: Layout, x, rounds: int, seed: int, workers: int) -> dict:
    lay = layout.model_copy(update={"markers": layout.markers.model_copy(update={"objective": x})})
    t = time.time()
    r = run(lay, rounds, seed, workers=workers)
    return {
        "x": list(x),
        "seed": seed,
        "rounds": r.rounds,
        "normal": r.normal.a_win_rate,
        "normal_ci": r.normal.a_win_ci95,
        "swapped": r.swapped.a_win_rate,
        "swapped_ci": r.swapped.a_win_ci95,
        "pooled": r.spawn_a_win_rate,
        "pooled_ci": r.spawn_a_win_ci95,
        "near_x": r.kills_near_x,
        "endings_n": r.normal.endings,
        "endings_s": r.swapped.endings,
        "draws": r.normal.draws + r.swapped.draws,
        "s": round(time.time() - t, 1),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layout")
    p.add_argument("--points", required=True, help="JSON list of [x, y]")
    p.add_argument("--seeds", default="1250")
    p.add_argument("--rounds", type=int, default=4000)
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    layout = Layout.model_validate_json(open(a.layout).read())
    for x in json.loads(a.points):
        for seed in [int(s) for s in a.seeds.split(",")]:
            print(json.dumps(play(layout, tuple(x), a.rounds, seed, a.workers)), flush=True)


if __name__ == "__main__":
    sys.exit(main())
