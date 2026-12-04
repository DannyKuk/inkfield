"""Prototype, not the app's bots: each round's flankers take one of 15 flank lanes, picked by the
round's seed, made with the flank cost's band (6-10 cells) and openness weight (0.5-1.5) varied."""

import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from app.bots.playtest import _halves, _summarise, arenas, round_seeds
from app.bots.sim import play_round
from app.layout import Layout

BANDS = (6, 7, 8, 9, 10)  # cells around the rush lane the flank avoids; the bots use 8
OPEN_WEIGHTS = (0.5, 1.0, 1.5)  # the bots use 1.0


def flank_lanes(a, team):
    base = np.ones((a.rows, a.cols))
    out = []
    for band in BANDS:
        near0 = np.zeros(a.blocked.shape, bool)
        for i in a.lanes[team][0].cells:
            y, x = divmod(i, a.cols)
            near0[max(0, y - band) : y + band + 1, max(0, x - band) : x + band + 1] = True
        for w in OPEN_WEIGHTS:
            out.append(a.descend(a.field(a.x, base + 4.0 * near0 + w * a.open), a.spawn[team]))
    return out


def play(args):
    path, x, rounds, seed = args
    layout = Layout.model_validate_json(open(path).read())
    lay = layout.model_copy(update={"markers": layout.markers.model_copy(update={"objective": tuple(x)})})
    played = arenas(lay)
    flanks = [{t: flank_lanes(a, t) for t in "AB"} for a in played]
    results = []
    for swapped, seeds in zip((False, True), round_seeds(seed, rounds), strict=True):
        for i, s in enumerate(seeds):
            k = i % len(played)
            a = played[k].swapped() if swapped else played[k]
            pick = random.Random(s + 1).randrange
            own = {"A": "B", "B": "A"} if swapped else {"A": "A", "B": "B"}
            a.lanes = {t: {**a.lanes[t], 2: flanks[k][own[t]][pick(len(BANDS) * len(OPEN_WEIGHTS))]} for t in "AB"}
            results.append(play_round(a, s))
    r = _summarise(lay, seed, *_halves(results, rounds))
    return list(x), r.spawn_a_win_rate, r.spawn_a_win_ci95


def main() -> None:
    path, points = sys.argv[1], json.loads(sys.argv[2])
    rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 4000
    with ProcessPoolExecutor(8) as ex:
        for x, share, ci in ex.map(play, [(path, p, rounds, 1250) for p in points]):
            print(json.dumps({"x": x, "pooled": share, "pooled_ci": ci}), flush=True)


if __name__ == "__main__":
    main()
