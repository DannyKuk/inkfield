"""Flank routes at two X points: length, and the flank cost of each route to the same X.

For each placement and team, in the arena of each X: the chosen route's cost (the flank field at the
spawn), the walked lane's own cost (a few % above: `descend` is greedy), and the cheapest route through the cell
of the other X's flank lane farthest from this one, so both costs are to the same X."""
import json
import sys

import numpy as np

from app.bots.playtest import arenas
from app.layout import Layout


def at(layout, x):
    return layout.model_copy(update={"markers": layout.markers.model_copy(update={"objective": tuple(x)})})


def flank_cost(a, team):
    near0 = np.zeros(a.blocked.shape, bool)
    for i in a.lanes[team][0].cells:
        y, x = divmod(i, a.cols)
        near0[max(0, y - 8) : y + 9, max(0, x - 8) : x + 9] = True
    return 1.0 + 4.0 * near0 + 1.0 * a.open


def walked(a, lane, cost):
    """A lane's cost as the field counts it: from X outward, each step at the cell it enters."""
    c = cost.ravel()
    return sum(
        float(np.hypot(*np.subtract(a.xy(p), a.xy(q)))) * c[p]
        for p, q in zip(lane.cells, lane.cells[1:])
    )


def apart(lane, own):
    """The cell of `lane` farthest from every cell of `own`: a point only the other route passes."""
    mine = np.array(own.xy)
    far = [float(np.min(np.hypot(*(mine - np.array(xy)).T))) for xy in lane.xy]
    return lane.cells[int(np.argmax(far))]


def main():
    layout = Layout.model_validate_json(open(sys.argv[1]).read())
    p, q = (tuple(json.loads(s)) for s in sys.argv[2:4])
    ars = {p: arenas(at(layout, p)), q: arenas(at(layout, q))}
    for k in range(4):
        for team in "AB":
            print(f"placement {k} team {team}")
            for x, other in ((p, q), (q, p)):
                a, b = ars[x][k], ars[other][k]
                cost = flank_cost(a, team)
                f = a.field(a.x, cost)
                spawn = a.spawn[team]
                lane = a.lanes[team][2]
                w = divmod(apart(b.lanes[team][2], lane), a.cols)
                via = a.field(w, cost)[spawn] + f[w]
                wx, wy = a.drawn(a.xy(w))
                print(f"  X={x}: lane {lane.length_m:.1f} m, field {f[spawn]:.1f}, lane walked "
                      f"{walked(a, lane, cost):.1f}; via the other X's route (via ({wx:.0f},{wy:.0f})) "
                      f"{via:.1f}: margin {100 * (via - f[spawn]) / f[spawn]:.1f} %")


if __name__ == "__main__":
    main()
