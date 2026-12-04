"""Likely range of the pooled share from its versions: plain and within-placement standard errors."""

import json
import statistics
import sys

GROUPS = 4  # version k plays at placement k % 4


def se_plain(v: list[float]) -> float:
    return statistics.stdev(v) / len(v) ** 0.5


def se_strat(v: list[float]) -> float | None:
    """Versions at the same placement compared only with each other: the placements are fixed."""
    groups = [v[g::GROUPS] for g in range(GROUPS)]
    if any(len(g) < 2 for g in groups):
        return None
    return sum(statistics.variance(g) / len(g) for g in groups) ** 0.5 / GROUPS


def main() -> None:
    print(
        "map          K  move  table  seeds       pooled  plain SE / range        within-placement SE / range"
    )
    for path in sys.argv[1:]:
        for line in open(path):
            r = json.loads(line)
            v = r["variants"]
            if len(v) < 8:
                continue
            p = r["pooled"]
            a, b = se_plain(v), se_strat(v)
            move = "none" if not r["spread"] else ("X" if r.get("only_x") else "XAB")
            seeds = (
                ",".join(map(str, r["seeds"]))
                if len(r["seeds"]) < 3
                else f"{r['seeds'][0]}-{r['seeds'][-1]}"
            )
            print(
                f"{r['map']:11} {r['k']:>2}  {move:4} {r.get('table', 647):>5}  {seeds:10} {100 * p:5.1f}"
                f"   {100 * a:4.2f}  {100 * (p - 1.96 * a):4.1f}-{100 * (p + 1.96 * a):4.1f}"
                f"          {100 * b:4.2f}  {100 * (p - 1.96 * b):4.1f}-{100 * (p + 1.96 * b):4.1f}"
            )


if __name__ == "__main__":
    main()
