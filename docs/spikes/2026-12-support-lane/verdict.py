"""The app's verdict per rule: fair, and borderline as the playtest stage decides it (bars and likely range)."""

import re
import sys

from play import RULES
from summary import by_version

import numpy as np

from app.agent.playtest_stage import is_borderline, is_fair
from app.bots.playtest import likely_range, wilson


def side(w: np.ndarray) -> dict:
    a, b = int((w == 1).sum()), int((w == -1).sum())
    return {"a_win_rate": a / (a + b), "a_win_ci95": wilson(a, a + b)}


print("| Map | Rule | Normal A (95 %) | Swapped A (95 %) | Spawn_a side (likely) | Verdict |")
print("|---|---|---|---|---|---|")
for path in sys.argv[1:]:
    d = np.load(path)
    name = re.sub(r"\.npz$", "", path.rsplit("/", 1)[-1])
    for rule in RULES:
        w = d[f"{rule}_win"]
        share = ((w[0] == 1).sum() + (w[1] == -1).sum()) / (w != 0).sum()
        play = {
            "rounds": w.shape[1],
            "normal": side(w[0]),
            "swapped": side(w[1]),
            "spawn_a_win_rate": share,
            "spawn_a_likely": likely_range(share, by_version(w)),
        }
        verdict = ("fair" if is_fair(play) else "unfair") + (
            " (borderline)" if is_borderline(play) else ""
        )

        def bar(s):
            lo, hi = s["a_win_ci95"]
            return f"{100 * s['a_win_rate']:.1f} ({100 * lo:.1f}-{100 * hi:.1f})"

        lk = play["spawn_a_likely"]
        print(
            f"| {name} | {rule} | {bar(play['normal'])} | {bar(play['swapped'])} | "
            f"{100 * share:.1f} ({100 * lk[0]:.1f}-{100 * lk[1]:.1f}) | {verdict} |"
        )
