"""How often a third distinct route costs within a margin of the second (a step the mix keeps)."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor

from routes import SEPARATION_M, candidates, separation

from app.bots.playtest import arenas
from app.layout import Layout

MARGIN = 0.03


def count(args):
    path, x = args
    lay = Layout.model_validate_json(open(path).read())
    lay = lay.model_copy(update={"markers": lay.markers.model_copy(update={"objective": tuple(x)})})
    out = []
    for k, a in enumerate(arenas(lay)):
        for team in "AB":
            ok = [p for p in candidates(a, team) if p.sep_m >= SEPARATION_M]
            if not ok:
                continue
            ok.sort(key=lambda p: (p.alt_cost, p.island))
            second = ok[0]
            third = [
                p for p in ok[1:]
                if p.alt_cost <= second.alt_cost * (1 + MARGIN) and separation(p.alt, second.alt) >= SEPARATION_M
            ]
            if third:
                t = third[0]
                out.append([k, team, round(100 * second.delta, 1), round(100 * t.delta, 1), round(t.alt.length_m, 1)])
    return x, out


if __name__ == "__main__":
    path, pts = sys.argv[1], json.load(open(sys.argv[2]))
    n = 0
    with ProcessPoolExecutor(8) as ex:
        for x, found in ex.map(count, [(path, p) for p in pts]):
            n += len(found)
            if found:
                print(json.dumps({"x": x, "third": found}), flush=True)
    print(f"{n} of {8 * len(pts)} arena-teams have a third distinct route within {100 * MARGIN:.0f} % of the second")
