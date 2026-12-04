"""Seconds for a fix round on a busy map: 2 calls of 3 spawn-B moves with their variants at 1000
per side, then 3 re-tests at 4000, on 8 workers; the bots' share apart. Runs whatever `app` is on
PYTHONPATH, so main and a branch can be timed alike."""

import sys
import time

from build_time import busy_band

from app.bots import run
from app.bots.playtest import placeable
from app.fixes import rank
from app.fixes.actions import parse_actions
from app.fixes.rank import BotRound
from app.rules.base import check

CALLS = (  # spawn B moved away from A, so rule 1 accepts every move
    ([72.0, 108.0], [74.0, 108.0], [73.0, 106.0]),
    ([75.0, 110.0], [76.0, 107.0], [72.0, 110.0]),
)
bots_s = 0.0


def move_b(to):
    return parse_actions(1, [{"action": "move_spawn", "spawn": "b", "to": to}])


def main() -> None:
    play = rank.BotRound._play

    def timed(self, *args, **kw):
        global bots_s
        t = time.perf_counter()
        try:
            return play(self, *args, **kw)
        finally:
            bots_s += time.perf_counter() - t

    rank.BotRound._play = timed
    layout = busy_band()
    rules = check(layout)
    base = run(layout, rounds=10, seed=0, workers=1)
    start = time.perf_counter()
    with BotRound(layout, 1, base, rules) as bots:
        refused = [r for call in CALLS for r in bots.test([move_b(p) for p in call]) if r]
        bots.retest()
    total = time.perf_counter() - start
    print(
        f"busy band, placeable={placeable(layout)}: {len(bots.options)} options "
        f"({len(refused)} proposals refused), "
        f"round {total:.1f} s, of it bots {bots_s:.1f} s",
        flush=True,
    )


if __name__ == "__main__":
    sys.exit(main())
