"""Every island's other-side route per placement and team, and which one the rule picks."""

import argparse
import json
import time

import numpy as np
import routes
from routes import SEPARATION_M, candidates, islands, label_islands, second_route, share

from app.bots.playtest import arenas
from app.layout import Layout


def at(layout: Layout, x) -> Layout:
    return layout.model_copy(update={"markers": layout.markers.model_copy(update={"objective": tuple(x)})})


def describe(a, isl_id) -> str:
    """An island as its box on the drawing."""
    lab, _ = label_islands(a)
    rr, cc = np.nonzero(lab == isl_id)
    (x0, y0), (x1, y1) = a.drawn(a.xy((rr.min(), cc.min()))), a.drawn(a.xy((rr.max(), cc.max())))
    return f"x {x0:.0f}-{x1:.0f}, y {y0:.0f}-{y1:.0f}"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layout")
    p.add_argument("--x", help="JSON [x, y]")
    p.add_argument("--sep", type=float, default=SEPARATION_M)
    p.add_argument("--t", type=float, default=0.04)
    p.add_argument("--all", action="store_true", help="list every island's route, not only the pick")
    p.add_argument("--low", action="store_true", help="count low cover as islands too")
    p.add_argument("--min-island", type=float, default=routes.MIN_ISLAND_M)
    a = p.parse_args()
    routes.COUNT_LOW = a.low
    layout = Layout.model_validate_json(open(a.layout).read())
    if a.x:
        layout = at(layout, json.loads(a.x))
    for k, ar in enumerate(arenas(layout)):
        for team in "AB":
            t0 = time.time()
            today = ar.lanes[team][2]
            pick = second_route(ar, team, a.sep, a.min_island)
            sizes = sorted(round(i.size_m, 1) for i in islands(ar))
            head = f"placement {k} team {team}: today {today.length_m:.1f} m, islands {sizes} m"
            if pick is None:
                print(f"{head}: no distinct alternative ({time.time() - t0:.1f} s)")
            else:
                print(
                    f"{head}: best {pick.best.length_m:.1f} m (today's lane: {pick.same_as_today}), "
                    f"alt {pick.alt.length_m:.1f} m round island {describe(ar, pick.island)}, "
                    f"{100 * pick.delta:+.1f} %, apart {pick.sep_m:.1f} m ({pick.at_island_m:.1f} m at the island), share {100 * share(pick.delta, a.t):.0f} % "
                    f"at T={a.t} ({time.time() - t0:.1f} s)"
                )
            if a.all:
                for c in sorted(candidates(ar, team, a.min_island), key=lambda c: c.alt_cost):
                    print(
                        f"    island {describe(ar, c.island)}: alt {c.alt.length_m:.1f} m, "
                        f"{100 * c.delta:+.1f} %, apart {c.sep_m:.1f} m ({c.at_island_m:.1f} m at the island)"
                    )


if __name__ == "__main__":
    main()
