"""Prototype, not the app's bots: each round played under every support rule, on the same seeds.

Rules: main (today), mix (the flank mix alone), and on top of the mix: with (support walks the
flankers' route), other (the flank route the flankers didn't take, else theirs), other-cap (the same,
only within MAX_DETOUR of rush), own (the cheapest route distinct from rush, within MAX_DETOUR), split
(support takes the alternative as often as the flankers do, never in the same round). Support's route
must be distinct from rush, else today's lane; with-all is with, without that test. Writes one .npz per
map: every round's winner, time and kills."""

import argparse
import copy
import os
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from routes import share
from support import routes

from app.bots.arena import Arena, placed
from app.bots.playtest import PLACEMENTS, nudged, placeable, round_seeds, version_count
from app.bots.sim import play_round
from app.layout import Layout

T = 0.07
MAX_DETOUR = 1.4  # a route this many times the rush lane's length at most
RULES = ("main", "mix", "with", "with-all", "other", "other-cap", "own", "split")
ROLES = ("rush", "support", "flank", "anchor")
WIN = {"A": 1, "B": -1, None: 0}


def lanes(rule: str, r, u: float) -> tuple:
    """(support lane, flank lane, branch) for one team in one round; u is the team's draw for the mix.

    A support route must be distinct from rush; when none is, support stays on today's lane."""
    if rule == "main":
        return r.careful, r.flank, "today"
    cap = MAX_DETOUR * r.rush.length_m
    if r.pair is None:
        f, f_ok, other, o_ok = r.flank, r.flank_distinct, None, False
    elif u < share(r.pair.delta, T):
        f, f_ok, other, o_ok = r.pair.alt, r.alt_distinct, r.pair.best, r.best_distinct
    else:
        f, f_ok, other, o_ok = r.pair.best, r.best_distinct, r.pair.alt, r.alt_distinct
    if rule == "mix":
        return r.careful, f, "today"
    if rule == "with-all":
        return f, f, "with"
    if rule == "split":
        if r.pair is None:
            picks = [(r.flank, r.flank_distinct, "with")]
        else:
            # one draw: u < p flankers on the alternative, p <= u < 2p support on it, else both on the best
            p = share(r.pair.delta, T)
            best, alt = (r.pair.best, r.best_distinct), (r.pair.alt, r.alt_distinct)
            first, second = (alt, best) if p <= u < 2 * p else (best, alt)
            picks = [
                (*first, "with" if first[0] is f else "other"),
                (*second, "with" if second[0] is f else "other"),
            ]
        for lane, ok, branch in picks:
            if ok:
                return lane, f, branch
        return r.careful, f, "today"
    if rule == "own":
        if r.own is not None and r.own.length_m <= cap:
            return r.own, f, "own"
        return r.careful, f, "today"
    if rule in ("other", "other-cap") and o_ok and (rule == "other" or other.length_m <= cap):
        return other, f, "other"
    if f_ok:
        return f, f, "with"
    return r.careful, f, "today"


def one_arena(lay: Layout, k: int) -> Arena:
    """Version k of `playtest.arenas`, built alone."""
    if not placeable(lay):
        return Arena(lay)
    off = PLACEMENTS[k % len(PLACEMENTS)]
    return Arena(placed(nudged(lay)[k], off), offset=off)


def play(args) -> tuple[str, int, dict]:
    path, k, rounds, seed = args
    t0 = time.time()
    lay = Layout.model_validate_json(open(path).read())
    n = version_count(lay)
    a = one_arena(lay, k)
    R = {t: routes(a, t) for t in "AB"}
    idx = list(range(k, rounds, n))
    out = {
        rule: {
            "win": np.zeros((2, len(idx)), np.int8),
            "t": np.zeros((2, len(idx))),
            "kills": [],
            "branch": Counter(),
        }
        for rule in RULES
    }
    for h, seeds in enumerate(round_seeds(seed, rounds)):
        base = a.swapped() if h else a
        own = {"A": "B", "B": "A"} if h else {"A": "A", "B": "B"}
        for j, i in enumerate(idx):
            s = seeds[i]
            rng = random.Random(s + 1)
            u = {"A": rng.random(), "B": rng.random()}
            for rule in RULES:
                a2 = copy.copy(base)
                a2.lanes = {}
                for t in "AB":
                    sup, fl, branch = lanes(rule, R[own[t]], u[t])
                    a2.lanes[t] = {**base.lanes[t], 1: sup, 2: fl}
                    out[rule]["branch"][branch] += 1
                res = play_round(a2, s)
                o = out[rule]
                o["win"][h, j] = WIN[res.winner]
                o["t"][h, j] = res.t
                o["kills"] += [(h, i, *kl.pos, ROLES.index(kl.role)) for kl in res.kills]
    meta = {
        t: {
            "rush": R[t].rush.length_m,
            "flank": R[t].flank.length_m,
            "alt": None if R[t].pair is None else R[t].pair.alt.length_m,
            "delta": None if R[t].pair is None else R[t].pair.delta,
            "own": None if R[t].own is None else R[t].own.length_m,
            "flank_distinct": R[t].flank_distinct,
            "best_distinct": R[t].best_distinct,
            "alt_distinct": R[t].alt_distinct,
        }
        for t in "AB"
    }
    for o in out.values():
        o["kills"] = np.array(o["kills"], dtype=np.float64).reshape(-1, 5)
    out["meta"] = meta
    out["s"] = time.time() - t0
    return path, k, out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layouts", nargs="*", help="default: the five samples (run.sh sets MAPS)")
    p.add_argument("--rounds", type=int, default=4000)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--procs", type=int, default=8)
    p.add_argument(
        "--out",
        required=True,
        help="folder for the raw rounds (.npz, several MB: keep it out of the repo)",
    )
    a = p.parse_args()
    paths = a.layouts or os.environ["MAPS"].split()
    jobs = []
    for path in paths:
        n = version_count(Layout.model_validate_json(open(path).read()))
        jobs += [(path, k, a.rounds, a.seed) for k in range(n)]
    got: dict[str, list] = {path: [] for path in paths}
    with ProcessPoolExecutor(a.procs) as ex:
        for path, k, out in ex.map(play, jobs):
            got[path].append((k, out))
            print(f"{path.rsplit('/', 1)[-1]} version {k}: {out['s']:.0f} s", flush=True)
    for path, parts in got.items():
        name = path.rsplit("/", 1)[-1].removesuffix(".layout.json")
        save = {"x": np.array(Layout.model_validate_json(open(path).read()).markers.objective)}
        for rule in RULES:
            save[f"{rule}_win"] = np.concatenate([o[rule]["win"] for _, o in parts], axis=1)
            save[f"{rule}_t"] = np.concatenate([o[rule]["t"] for _, o in parts], axis=1)
            save[f"{rule}_kills"] = np.concatenate([o[rule]["kills"] for _, o in parts])
            save[f"{rule}_branch"] = np.array(
                repr(dict(sum((o[rule]["branch"] for _, o in parts), Counter())))
            )
        save["meta"] = np.array(repr([(k, o["meta"]) for k, o in parts]))
        np.savez_compressed(Path(a.out) / f"{name}-r{a.rounds}-s{a.seed}.npz", **save)


if __name__ == "__main__":
    main()
