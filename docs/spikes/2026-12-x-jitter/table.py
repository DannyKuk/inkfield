"""The grid sweep as tables: spawn_a share, normal and swapped, by dx (columns) and dy (rows)."""
import json, sys
cx, cy = 39.307, 33.093
rows = [json.loads(l) for f in sys.argv[1:] for l in open(f)]
by = {(round((r["x"][0] - cx) / 0.25), round((r["x"][1] - cy) / 0.25)): r for r in rows}
for key, name in (("pooled", "spawn_a over both"), ("normal", "normal A"), ("swapped_a", "swapped: spawn_a side")):
    print(f"\n{name} (%), cols dx -1..+1 m, rows dy -1..+1 m (y down)")
    print("dy\\dx " + " ".join(f"{i*0.25:+6.2f}" for i in range(-4, 5)))
    for j in range(-4, 5):
        vals = []
        for i in range(-4, 5):
            r = by.get((i, j))
            v = None if r is None else (1 - r["swapped"] if key == "swapped_a" else r[key])
            vals.append("   -  " if v is None else f"{v*100:6.1f}")
        print(f"{j*0.25:+5.2f} " + " ".join(vals))
