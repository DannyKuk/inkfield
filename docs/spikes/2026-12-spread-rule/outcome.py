"""Each K=16 run under the drafted rule: fair on three shares, borderline by the range or the bars."""

import json
import math
import statistics
import sys
from collections import Counter

BAND = (0.45, 0.55)


def wilson(p: float, n: int, z: float = 1.96) -> tuple[float, float]:
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def se(v: list[float]) -> float:
    """Each version compared only with the others at its placement."""
    g = [v[i::4] for i in range(4)]
    return sum(statistics.variance(x) / len(x) for x in g) ** 0.5 / 4


def holds_edge(lo: float, hi: float) -> bool:
    return any(lo <= e <= hi for e in BAND)


def inside(x: float) -> bool:
    return BAND[0] <= x <= BAND[1]


def outcome(r: dict) -> tuple[str, tuple[float, float]]:
    shares = {"normal": r["normal"], "swapped": r["swapped"]}
    fair = all(inside(x) for x in (*shares.values(), r["pooled"]))
    n = r["rounds"] * len(r["seeds"])  # draws are under 1%
    bars = {a: holds_edge(*wilson(x, n)) for a, x in shares.items()}
    if fair:
        bar_flag = any(bars.values())
    else:
        out = [bars[a] for a, x in shares.items() if not inside(x)]
        bar_flag = bool(out) and all(out)
    s = se(r["variants"])
    rng = (r["pooled"] - 1.96 * s, r["pooled"] + 1.96 * s)
    border = bar_flag or holds_edge(*rng)
    far = any(abs(x - 0.5) > 0.15 for x in (*shares.values(), r["pooled"]))
    name = ("fair" if fair else "far" if far else "unfair") + (" borderline" if border else "")
    return name, rng


def main() -> None:
    counts: dict[str, Counter] = {}
    for path in sys.argv[1:]:
        for line in open(path):
            r = json.loads(line)
            if not r["spread"] or r.get("only_x") or r["k"] != 16:
                continue
            name, (lo, hi) = outcome(r)
            counts.setdefault(r["map"], Counter())[name] += 1
            print(
                f"{r['map']:12} table {r.get('table', 647):>3} seeds {r['seeds'][0]:>4}"
                f"  {100 * r['pooled']:5.1f} ({100 * lo:4.1f}-{100 * hi:4.1f})"
                f"  bars {100 * r['normal']:4.1f} / {100 * r['swapped']:4.1f}  {name}"
            )
    for m, c in counts.items():
        print(m, dict(c))


if __name__ == "__main__":
    main()
