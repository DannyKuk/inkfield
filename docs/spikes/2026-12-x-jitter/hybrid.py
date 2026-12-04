"""Isolate the cause: play X=P's arenas with one lane kind taken from X=Q's arenas."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor

from app.bots.playtest import _halves, _jobs, _play_jobs, _summarise, arenas
from app.layout import Layout

KINDS = {"rush": (0,), "support": (1,), "flank": (2,), "hold": ("hold", "hold_to_x"), "all": (0, 1, 2, "hold", "hold_to_x")}


def at(layout, x):
    return layout.model_copy(update={"markers": layout.markers.model_copy(update={"objective": tuple(x)})})


def play(args):
    path, p, q, kind, rounds, seed = args
    layout = Layout.model_validate_json(open(path).read())
    lp, lq = at(layout, p), at(layout, q)
    ap, aq = arenas(lp), arenas(lq)
    if kind != "none":
        for a, b in zip(ap, aq):
            a.lanes = {t: {**a.lanes[t], **{k: b.lanes[t][k] for k in KINDS[kind]}} for t in "AB"}
    sw = [a.swapped() for a in ap]
    r = _summarise(lp, seed, *_halves(_play_jobs(ap, sw, _jobs(rounds, seed)), rounds))
    return kind, r.spawn_a_win_rate, r.spawn_a_win_ci95, r.normal.a_win_rate, 1 - r.swapped.a_win_rate


if __name__ == "__main__":
    path, p, q = sys.argv[1], json.loads(sys.argv[2]), json.loads(sys.argv[3])
    rounds = int(sys.argv[4]) if len(sys.argv) > 4 else 4000
    jobs = [(path, p, q, k, rounds, 1250) for k in ("none", "rush", "support", "flank", "hold", "all")]
    with ProcessPoolExecutor(6) as ex:
        for kind, pooled, ci, n, s in ex.map(play, jobs):
            print(f"X={p} with {kind:7s} lanes from X={q}: spawn_a {pooled*100:5.1f} % "
                  f"[{ci[0]*100:.1f}-{ci[1]*100:.1f}]  normal {n*100:5.1f}  swapped {s*100:5.1f}", flush=True)
