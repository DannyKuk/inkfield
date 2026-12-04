"""Prototype, not the app's bots: flankers mix the cheapest flank route and its distinct alternative.

Each round is played under every pair of the two teams' flank choices once; a round's choice for
each team is a uniform draw from its own generator against the alternative's share, so any T reads
the same rounds, and neighbouring X points share the draws. With --spread the arenas are the 16
nudged versions of the spread prototype (its spread.py on PYTHONPATH)."""

import argparse
import copy
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from routes import SEPARATION_M, second_route, share

from app.bots.playtest import arenas, round_seeds
from app.bots.sim import play_round
from app.layout import Layout

WIN = {"A": 1, "B": -1, None: 0}


def at(layout: Layout, x) -> Layout:
    return layout.model_copy(update={"markers": layout.markers.model_copy(update={"objective": tuple(x)})})


def build(lay: Layout, spread: bool) -> list:
    if not spread:
        return arenas(lay)
    from spread import spread_arenas

    return spread_arenas(lay, 16, 0.5)[0]


def play(args) -> dict:
    path, x, rounds, seed, sep, ts, spread, keep = args
    t0 = time.time()
    lay = Layout.model_validate_json(open(path).read())
    if x is not None:
        lay = at(lay, x)
    played = build(lay, spread)
    t_built = time.time() - t0
    pairs = [{t: second_route(a, t, sep) for t in "AB"} for a in played]
    t_routes = time.time() - t0 - t_built
    n = len(played)
    # W[half, round, choice of the team in A's slot, choice of B's]: 1 A wins, -1 B wins, 0 draw
    W = np.zeros((2, rounds, 2, 2), np.int8)
    U = np.zeros((2, rounds, 2))
    deltas = np.full((2, rounds, 2), np.inf)
    for h, seeds in enumerate(round_seeds(seed, rounds)):
        for i, s in enumerate(seeds):
            k = i % n
            base = played[k].swapped() if h else played[k]
            own = {"A": "B", "B": "A"} if h else {"A": "A", "B": "B"}
            opts = {}
            for j, t in enumerate("AB"):
                pr = pairs[k][own[t]]
                opts[t] = [base.lanes[t][2]] if pr is None else [pr.best, pr.alt]
                if pr is not None:
                    deltas[h, i, j] = pr.delta
            rng = random.Random(s + 1)
            U[h, i] = rng.random(), rng.random()
            for oa, la in enumerate(opts["A"]):
                for ob, lb in enumerate(opts["B"]):
                    a2 = copy.copy(base)
                    a2.lanes = {"A": {**base.lanes["A"], 2: la}, "B": {**base.lanes["B"], 2: lb}}
                    w = WIN[play_round(a2, s).winner]
                    W[h, i, oa, ob] = w
                    if len(opts["B"]) == 1:
                        W[h, i, oa, 1] = w
                if len(opts["A"]) == 1:
                    W[h, i, 1] = W[h, i, 0]
    out = {"x": None if x is None else list(x), "spread": spread, "sep": sep, "rounds": rounds}
    out["T"] = {str(t): shares(W, U, deltas, t) for t in [0.0, *ts]}
    out["pairs"] = [
        {
            t: None
            if p is None
            else [round(p.best.length_m, 1), round(p.alt.length_m, 1), round(100 * p.delta, 2),
                  round(p.sep_m, 1), p.same_as_today]
            for t, p in pr.items()
        }
        for pr in pairs
    ]
    out["s"] = {"arenas": round(t_built, 1), "routes": round(t_routes, 2), "all": round(time.time() - t0, 1)}
    if keep:
        name = "x" if x is None else f"{x[0]:.3f}_{x[1]:.3f}"
        np.savez_compressed(Path(keep) / f"{name}{'-spread' if spread else ''}.npz", W=W, U=U, D=deltas)
    return out


def shares(W, U, D, t: float) -> dict:
    """Spawn_a side's share (pooled), and team A's share per arrangement, with this T."""
    p = np.zeros_like(D) if t == 0 else np.vectorize(lambda d: share(d, t) if np.isfinite(d) else 0.0)(D)
    pick = (U < p).astype(int)
    h, i = np.indices(pick.shape[:2])
    w = W[h, i, pick[..., 0], pick[..., 1]]
    a_side = (w[0] == 1).sum() + (w[1] == -1).sum()
    decided = (w != 0).sum()
    rate = lambda half: float((half == 1).sum() / max(1, (half != 0).sum()))  # noqa: E731
    return {"pooled": float(a_side / decided), "normal": rate(w[0]), "swapped": rate(w[1])}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layout")
    p.add_argument("--points", help="JSON list of [x, y]; default: X as drawn")
    p.add_argument("--rounds", type=int, default=4000)
    p.add_argument("--seed", type=int, default=1250)
    p.add_argument("--sep", type=float, default=SEPARATION_M)
    p.add_argument("--t", default="0.02,0.03,0.04,0.05,0.07,0.1")
    p.add_argument("--spread", action="store_true")
    p.add_argument("--procs", type=int, default=8)
    p.add_argument("--keep", help="folder for the raw outcomes (.npz)")
    a = p.parse_args()
    ts = [float(v) for v in a.t.split(",")]
    pts = json.loads(a.points) if a.points else [None]
    jobs = [(a.layout, pt, a.rounds, a.seed, a.sep, ts, a.spread, a.keep) for pt in pts]
    with ProcessPoolExecutor(min(a.procs, len(jobs))) as ex:
        for r in ex.map(play, jobs):
            print(json.dumps({"map": a.layout.rsplit("/", 1)[-1], **r}), flush=True)


if __name__ == "__main__":
    sys.exit(main())
