"""Step sizes between 0.25 m neighbours per T, on the grid and on the spread spike's row and column."""

import json
import statistics as st
import sys

CX, CY = 39.307, 33.093
ROW = [(i, -1) for i in range(0, 5)]  # dy = -0.25 m, dx 0 to +1 m
COL = [(3, j) for j in range(-4, 5)]  # dx = +0.75 m, dy -1 to +1 m


def key(x):
    return round((x[0] - CX) / 0.25), round((x[1] - CY) / 0.25)


def line_steps(by, cells):
    return [abs(by[b] - by[a]) for a, b in zip(cells, cells[1:]) if a in by and b in by]


def main() -> None:
    rows = [json.loads(line) for f in sys.argv[1:] for line in open(f)]
    for t in rows[0]["T"]:
        by = {key(r["x"]): 100 * r["T"][t]["pooled"] for r in rows}
        steps = []
        for (i, j), v in by.items():
            for n in ((i + 1, j), (i, j + 1)):
                if n in by:
                    steps.append(abs(by[n] - v))
        line = line_steps(by, ROW) + line_steps(by, COL)
        print(
            f"T={t}: {len(by)} points, {len(steps)} pairs; max {max(steps):.1f}, mean {st.mean(steps):.1f}, "
            f">=3: {sum(s >= 3 for s in steps)}; range {min(by.values()):.1f}-{max(by.values()):.1f}; "
            f"v2 {by.get((0, 0), float('nan')):.1f}"
            + (f"; row+column max {max(line):.1f}, mean {st.mean(line):.1f}, >=3: {sum(s >= 3 for s in line)} of {len(line)}" if line else "")
        )


if __name__ == "__main__":
    main()
