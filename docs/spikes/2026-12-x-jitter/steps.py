"""Step sizes between 0.25 m neighbours in the grid sweep (pooled spawn_a share, points)."""
import json, sys
import statistics as st
cx, cy = 39.307, 33.093
rows = [json.loads(l) for f in sys.argv[1:] for l in open(f)]
by = {(round((r["x"][0] - cx) / 0.25), round((r["x"][1] - cy) / 0.25)): r["pooled"] * 100 for r in rows}
steps = []
for (i, j), v in by.items():
    for n in ((i + 1, j), (i, j + 1)):
        if n in by:
            steps.append(abs(by[n] - v))
steps.sort()
print(f"{len(steps)} neighbour pairs; median {st.median(steps):.1f}, mean {st.mean(steps):.1f}, "
      f"max {max(steps):.1f}; >=3 pts: {sum(s >= 3 for s in steps)}; exactly 0: {sum(s < 0.05 for s in steps)}")
vals = list(by.values())
print(f"range {min(vals):.1f}-{max(vals):.1f}")
# 0.5 m and 1 m moves from the centre
c = by[(0, 0)]
for d in (2, 4):
    ring = [by[k] for k in by if max(abs(k[0]), abs(k[1])) == d]
    print(f"moves of {d*0.25} m (square ring) from centre {c:.1f}: {min(ring):.1f}-{max(ring):.1f}")
