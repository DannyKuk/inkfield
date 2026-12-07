"""Precomputed grid: counts marker positions per map and runs the rules for every position of one map."""

import gzip
import json
import statistics
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path[:0] = [sys.argv[1], "."]
from app.layout import Layout
from app.rules.base import RuleContext

import bench

MARKERS = ["spawn_a", "spawn_b", "objective"]


def positions(layout_dict, step_m):
    """Cell centres on the map and walkable, every `step_m` (a multiple of the 0.5 m cell)."""
    ctx = RuleContext(Layout.model_validate(layout_dict))
    free = ctx.grid.walkable & ctx.on_map
    k = round(step_m / ctx.grid.cell_m)
    return [
        ctx.grid.centre_of((r, c))
        for r in range(0, free.shape[0], k)
        for c in range(0, free.shape[1], k)
        if free[r, c]
    ]


def one(args):
    layout, key, p = args
    moved = json.loads(json.dumps(layout))
    moved["markers"][key] = list(p)
    t = time.perf_counter()
    rules = bench._rules(moved)
    return key, p, rules, time.perf_counter() - t


def sizes(table):
    raw = json.dumps(table, separators=(",", ":")).encode()
    br = subprocess.run(
        ["brotli", "-c", "-q", "11"], input=raw, capture_output=True, check=True
    ).stdout
    return len(raw), len(gzip.compress(raw, 9)), len(br)


if __name__ == "__main__":
    layouts = json.loads(Path("layouts.json").read_text())
    counts = {}
    for name, layout in layouts.items():
        counts[name] = {s: len(positions(layout, s)) for s in (1.0, 0.5)}
        print(name, counts[name], flush=True)
    target = sys.argv[2]
    layout = layouts[target]
    jobs = [(layout, key, p) for key in MARKERS for p in positions(layout, 1.0)]
    t = time.perf_counter()
    with ProcessPoolExecutor(8) as pool:
        done = list(pool.map(one, jobs, chunksize=8))
    wall = time.perf_counter() - t
    times = [d[3] for d in done]
    full = {k: {} for k in MARKERS}
    compact = {k: {} for k in MARKERS}
    for key, p, rules, _ in done:
        at = f"{p[0]},{p[1]}"
        full[key][at] = rules
        compact[key][at] = [[r["passed"], r["value"]] for r in rules]
    print(
        json.dumps(
            {
                "map": target,
                "checks": len(done),
                "wall_s_8_procs": round(wall, 1),
                "cpu_s": round(sum(times), 1),
                "median_ms": round(statistics.median(times) * 1000),
                "max_ms": round(max(times) * 1000),
                "full_bytes_raw_gzip_brotli": sizes(full),
                "compact_bytes_raw_gzip_brotli": sizes(compact),
            }
        )
    )
    if len(sys.argv) > 3:
        Path(sys.argv[3]).mkdir(parents=True, exist_ok=True)
        Path(sys.argv[3], "grid-full.json").write_text(json.dumps(full, separators=(",", ":")))
        Path(sys.argv[3], "grid-compact.json").write_text(json.dumps(compact, separators=(",", ":")))
    Path("grid_counts.json").write_text(json.dumps(counts))
