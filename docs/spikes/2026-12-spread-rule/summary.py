"""Tables from results/matrix.jsonl: one line per run, spawn_a side's share in %."""

import json
import sys


def band(r: dict, z: float = 2.0) -> tuple[float, float]:
    """Pooled ± z × the spread left after the dice's own noise is taken out."""
    return r["pooled"] - z * r["between_sd"], r["pooled"] + z * r["between_sd"]


def shrunk(r: dict) -> tuple[float, float]:
    """Min-max of the variants, each pulled toward the pooled share by as much as the dice explain."""
    b, n = r["between_sd"] ** 2, r["noise_sd"] ** 2
    f = b / (b + n) if b + n else 0.0
    v = [r["pooled"] + f * (s - r["pooled"]) for s in r["variants"]]
    return min(v), max(v)


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "results/matrix.jsonl"
    print(
        "map        seeds          K  move   table  pooled  min-max      2sd band     shrunk     between noise stayed  s"
    )
    for line in open(path):
        r = json.loads(line)
        move = "none" if not r["spread"] else ("X" if r.get("only_x") else "X+A+B")
        lo, hi = band(r)
        slo, shi = shrunk(r)
        seeds = (
            ",".join(map(str, r["seeds"]))
            if len(r["seeds"]) < 3
            else f"{r['seeds'][0]}-{r['seeds'][-1]}"
        )
        print(
            f"{r['map']:10} {seeds:>9}x{r['rounds']:<5} {r['k']:>2} {move:6} {r.get('table', 647):>5}"
            f"  {100 * r['pooled']:5.1f}  {100 * r['min']:4.1f}-{100 * r['max']:4.1f}"
            f"  {100 * lo:4.1f}-{100 * hi:4.1f}  {100 * slo:4.1f}-{100 * shi:4.1f}   {100 * r['between_sd']:4.1f}  {100 * r['noise_sd']:4.1f}"
            f"  {r['stayed']:>3}  {r['s']:4.1f}"
        )


if __name__ == "__main__":
    main()
