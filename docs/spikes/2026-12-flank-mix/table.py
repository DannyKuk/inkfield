"""The grid sweep as a table for one T: spawn_a share by dx (columns) and dy (rows)."""

import json
import sys

from steps import key

t = sys.argv[1]
rows = [json.loads(line) for f in sys.argv[2:] for line in open(f)]
by = {key(r["x"]): 100 * r["T"][t]["pooled"] for r in rows}
print("| dy \\ dx | " + " | ".join(f"{i * 0.25:+.2f}" for i in range(-4, 5)) + " |")
print("|---" * 10 + "|")
for j in range(-4, 5):
    vals = [f"{by[(i, j)]:.1f}" if (i, j) in by else "" for i in range(-4, 5)]
    print(f"| {j * 0.25:+.2f} | " + " | ".join(vals) + " |")
