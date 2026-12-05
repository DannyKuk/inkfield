"""The app's bots before and after #635, on the same seeds and 16 versions as `playtest.run`.

Rule main plays support's lane as main had it, rule branch as built. The output is ../play.py's, so
../summary.py and ../verdict.py read it; ../real_run.sh puts this folder first on the path."""

import argparse
import os
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from app.bots import sim
from app.bots.arena import Arena, placed
from app.bots.playtest import PLACEMENTS, nudged, placeable, round_seeds, version_count
from app.layout import Layout

RULES = ("main", "branch")
ROLES = ("rush", "support", "flank", "anchor")
WIN = {"A": 1, "B": -1, None: 0}
BUILT = sim.support_lanes


def today(arena: Arena, flanks: dict) -> dict:
    return {t: arena.lanes[t][1] for t in "AB"}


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
    a = one_arena(lay, k)
    idx = list(range(k, rounds, version_count(lay)))
    out = {
        r: {
            "win": np.zeros((2, len(idx)), np.int8),
            "t": np.zeros((2, len(idx))),
            "kills": [],
            "branch": Counter(),
        }
        for r in RULES
    }
    for h, seeds in enumerate(round_seeds(seed, rounds)):
        base = a.swapped() if h else a
        for j, i in enumerate(idx):
            for rule in RULES:
                sim.support_lanes = today if rule == "main" else BUILT
                res = sim.play_round(base, seeds[i])
                o = out[rule]
                o["win"][h, j] = WIN[res.winner]
                o["t"][h, j] = res.t
                o["kills"] += [(h, i, *kl.pos, ROLES.index(kl.role)) for kl in res.kills]
                flanks = sim.flank_lanes(base, seeds[i])
                sup = {t: base.lanes[t][1] for t in "AB"} if rule == "main" else BUILT(base, flanks)
                for t in "AB":
                    o["branch"]["with" if sup[t] is flanks[t] else "today"] += 1
    sim.support_lanes = BUILT
    for o in out.values():
        o["kills"] = np.array(o["kills"], dtype=np.float64).reshape(-1, 5)
    out["meta"] = {
        t: {"flank_apart": a.flank_apart[t], "mix": a.flank_mix[t] is not None} for t in "AB"
    }
    out["s"] = time.time() - t0
    return path, k, out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layouts", nargs="*", help="default: the five samples (run.sh sets MAPS)")
    p.add_argument("--rounds", type=int, default=4000)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--procs", type=int, default=8)
    p.add_argument("--out", required=True, help="folder for the raw rounds (.npz): not in the repo")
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
