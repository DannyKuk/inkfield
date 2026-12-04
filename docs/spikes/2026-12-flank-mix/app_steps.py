"""Largest 0.25 m step, mean, steps of 3 points or more, range and v2 on the grid files."""

import json
import sys

STEPS = [-1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0]
for path in sys.argv[1:]:
    rows = [json.loads(line) for line in open(path)]
    g = {}
    for r in rows:
        _, dx, dy = r["name"].split()
        g[(float(dx), float(dy))] = 100 * r["share"]
    steps = []
    for dy in STEPS:
        for i in range(8):
            steps.append(abs(g[(STEPS[i + 1], dy)] - g[(STEPS[i], dy)]))
    for dx in STEPS:
        for i in range(8):
            steps.append(abs(g[(dx, STEPS[i + 1])] - g[(dx, STEPS[i])]))
    v = list(g.values())
    print(
        f"{path.rsplit('/', 1)[-1]}: {len(steps)} steps, largest {max(steps):.1f}, mean "
        f"{sum(steps) / len(steps):.1f}, >=3: {sum(s >= 3 for s in steps)}, range "
        f"{min(v):.1f}-{max(v):.1f}, v2 {g[(0.0, 0.0)]:.1f}"
    )
    print("| dy \\ dx | " + " | ".join(f"{d:+.2f}" for d in STEPS) + " |")
    for dy in STEPS:
        print(f"| {dy:+.2f} | " + " | ".join(f"{g[(dx, dy)]:.1f}" for dx in STEPS) + " |")
