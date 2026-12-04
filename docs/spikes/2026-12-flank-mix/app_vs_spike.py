"""Production flank search vs the spike's routes.py on many arenas: same pick, costs, lane."""

import routes

from app.bots import flank
from app.bots.arena import Arena, placed
from app.bots.playtest import PLACEMENTS, arenas
from app.layout import Layout
from app.rules.grid import Grid

SPIKE = "../docs/spikes/2026-12-flank-mix/"
maps = {
    n: Layout.model_validate_json(open(p).read())
    for n, p in [
        ("digital", "tests/fixtures/digital-sketch.layout.json"),
        ("paper", "tests/fixtures/paper-sketch.layout.json"),
        ("whiteboard", "tests/fixtures/whiteboard-sketch.layout.json"),
        ("arena", "tests/fixtures/arena.layout.json"),
        ("v2", "tests/fixtures/walkthrough-round2.layout.json"),
        ("open-crate", SPIKE + "open-crate.layout.json"),
        ("one-door", SPIKE + "one-door.layout.json"),
        ("open-pillar", SPIKE + "open-pillar.layout.json"),
        ("one-door-pillar", SPIKE + "one-door-pillar.layout.json"),
    ]
}
v2 = maps["v2"]
maps["v3"] = v2.model_copy(
    update={"markers": v2.markers.model_copy(update={"objective": (39.90, 32.80)})}
)


def isl_of(a):
    full = [c for c in a.layout.covers if c.height == "full"]
    wf = Grid.from_layout(a.layout.model_copy(update={"covers": full})).blocked
    return flank.islands(
        flank.sight_blockers(a.blocked, Grid.from_layout(a.layout).blocked, wf), a.grid.cell_m
    )


bad = n = 0
for name, lay in maps.items():
    built = [Arena(placed(lay, off), offset=off) for off in PLACEMENTS] + arenas(lay)
    for k, a in enumerate(built):
        isl = isl_of(a)
        for team in "AB":
            ref = routes.second_route(a, team)
            m = a.flank_mix[team]
            cost = routes.flank_cost(a, team)
            s = flank.Search(a, team, cost, a.field(a.x, cost))
            unp = flank.second_route(s, isl, prune=False)
            pr = flank.second_route(s, isl, prune=True)
            n += 1
            same = (ref is None) == (m is None) == (unp is None) == (pr is None)
            if same and ref is not None:
                same = (
                    ref.alt.cells == m.alt.cells == unp.alt.cells == pr.alt.cells
                    and ref.island == m.island == unp.island == pr.island
                    and abs(ref.delta - m.delta) < 1e-12
                    and ref.best.cells == a.lanes[team][2].cells
                    and abs(ref.sep_m - pr.sep_m) < 1e-9
                )
            if not same:
                bad += 1
                print(
                    "MISMATCH",
                    name,
                    k,
                    team,
                    ref
                    and (
                        ref.island,
                        ref.delta,
                        ref.sep_m,
                        ref.best.cells == a.lanes[team][2].cells,
                    ),
                    m and (m.island, m.delta),
                    unp and (unp.island, unp.delta, unp.sep_m),
                    pr and (pr.island,),
                )
            elif k < 4:
                pick = "none"
                if m is not None:
                    pick = f"alt {m.alt.length_m:.1f} m {100 * m.delta:+.1f} %"
                    pick += f" share {100 * m.share:.0f} % island {m.island}"
                print(name, k, team, pick)
print(f"{n} arena-teams, {bad} mismatches")
