"""The 20 s median-round test's setting (as drawn, seed 0, 300 rounds a side) under each rule: median.py <layout>..."""

import copy
import random
import statistics
import sys

from play import RULES, lanes
from support import routes

from app.bots.arena import Arena
from app.bots.playtest import round_seeds
from app.bots.sim import play_round
from app.layout import Layout

for path in sys.argv[1:]:
    a = Arena(Layout.model_validate_json(open(path).read()))
    R = {t: routes(a, t) for t in "AB"}
    out = []
    for rule in RULES:
        ts = []
        for h, seeds in enumerate(round_seeds(0, 300)):
            base = a.swapped() if h else a
            own = {"A": "B", "B": "A"} if h else {"A": "A", "B": "B"}
            for s in seeds:
                rng = random.Random(s + 1)
                u = {"A": rng.random(), "B": rng.random()}
                a2 = copy.copy(base)
                a2.lanes = {}
                for t in "AB":
                    sup, fl, _ = lanes(rule, R[own[t]], u[t])
                    a2.lanes[t] = {**base.lanes[t], 1: sup, 2: fl}
                ts.append(play_round(a2, s).t)
        out.append(f"{rule} {statistics.median(ts):.2f} s")
    print(path.rsplit("/", 1)[-1], "|", ", ".join(out), flush=True)
