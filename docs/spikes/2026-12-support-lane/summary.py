"""Per map and rule: top spot, top 2 spots, kills near X, effective spots, spawn_a share, round time."""

import argparse
import ast
import math
import re
import sys

import numpy as np
from play import RULES, ROLES
from scipy.ndimage import convolve

from app.bots.playtest import VERSIONS, likely_range

NEAR_X_M = 8.0
BIN_M = 0.5


def by_version(w: np.ndarray) -> list[list[int]] | None:
    """[spawn_a side wins, decided] per version: play.py stores version k's pairs as block k."""
    if w.shape[1] % VERSIONS:
        return None
    out = []
    for blk in np.split(w, VERSIONS, axis=1):
        out.append([int((blk[0] == 1).sum() + (blk[1] == -1).sum()), int((blk != 0).sum())])
    return out


def spots(xy: np.ndarray, radius: float, k: int = 2) -> list[float]:
    """Shares of kills in the k busiest circles, taken greedily (a kill counts once)."""
    if not len(xy):
        return [0.0] * k
    ij = np.floor(xy / BIN_M).astype(int)
    hist = np.zeros(ij.max(axis=0) + 1)
    np.add.at(hist, (ij[:, 0], ij[:, 1]), 1)
    r = int(round(radius / BIN_M))
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
    disk = (xx**2 + yy**2 <= r * r).astype(float)
    out = []
    for _ in range(k):
        c = convolve(hist, disk, mode="constant")
        i, j = np.unravel_index(int(c.argmax()), c.shape)
        out.append(float(c[i, j]) / len(xy))
        ii, jj = np.ogrid[: hist.shape[0], : hist.shape[1]]
        hist[(ii - i) ** 2 + (jj - j) ** 2 <= r * r] = 0
    return out


def effective(xy: np.ndarray, cell: float = 4.0) -> float:
    """e to the entropy of kills over cell-sized squares: how many equally used spots it is worth."""
    _, n = np.unique(np.floor(xy / cell).astype(int), axis=0, return_counts=True)
    p = n / n.sum()
    return float(math.exp(-(p * np.log(p)).sum()))


def row(d, rule: str, x: np.ndarray, radius: float) -> dict:
    w, t, k = d[f"{rule}_win"], d[f"{rule}_t"], d[f"{rule}_kills"]
    a_side = (w[0] == 1).sum() + (w[1] == -1).sum()
    decided = (w != 0).sum()
    share = a_side / decided
    xy = k[:, 2:4]
    top = spots(xy, radius)
    roles = {r: float((k[:, 4] == i).mean()) for i, r in enumerate(ROLES)}
    return {
        "rule": rule,
        "top1": top[0],
        "top2": sum(top),
        "near_x": float((np.hypot(*(xy - x).T) <= NEAR_X_M).mean()),
        "eff": effective(xy),
        "share": share,
        "se": math.sqrt(share * (1 - share) / decided),
        "likely": likely_range(share, by_version(w)),
        "normal": float((w[0] == 1).sum() / (w[0] != 0).sum()),
        "swapped": float((w[1] == 1).sum() / (w[1] != 0).sum()),
        "t_mean": float(t.mean()),
        "t_median": float(np.median(t)),
        "draws": float((w == 0).mean()),
        "roles": roles,
        "kills": len(k),
        "branch": ast.literal_eval(str(d[f"{rule}_branch"])) if f"{rule}_branch" in d else {},
    }


def br(counts: dict) -> str:
    n = sum(counts.values())
    return ", ".join(
        f"{k} {100 * v / n:.0f}%" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])
    )


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("npz", nargs="+")
    p.add_argument("--radius", type=float, default=2.0, help="spot circle radius, m")
    a = p.parse_args()
    print(f"spot circles of {2 * a.radius:g} m across; share = spawn_a side, pooled")
    print(
        "| Map | Rule | Top spot | Top 2 | Within 8 m of X | Effective spots | Spawn_a side | Normal A / swapped A | Round mean / median | Deaths rush / support / flank / anchor | Support's branch (team-rounds) |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for path in a.npz:
        d = np.load(path)
        name = re.sub(r"-r\d+-s\d+\.npz$", "", path.rsplit("/", 1)[-1])
        for rule in RULES:
            if f"{rule}_win" not in d:
                continue
            r = row(d, rule, d["x"], a.radius)
            lk = (
                "-"
                if r["likely"] is None
                else f"{100 * r['likely'][0]:.1f}-{100 * r['likely'][1]:.1f}"
            )
            ro = " / ".join(f"{100 * r['roles'][x]:.0f}" for x in ROLES)
            print(
                f"| {name} | {rule} | {100 * r['top1']:.0f}% | {100 * r['top2']:.0f}% | {100 * r['near_x']:.0f}% | "
                f"{r['eff']:.1f} | {100 * r['share']:.1f}% (±{196 * r['se']:.1f}; likely {lk}) | "
                f"{100 * r['normal']:.1f} / {100 * r['swapped']:.1f} | {r['t_mean']:.1f} / {r['t_median']:.1f} s | {ro} | {br(r['branch'])} |"
            )
    sys.stdout.flush()


if __name__ == "__main__":
    main()
