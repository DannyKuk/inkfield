"""Per map and team, as drawn: each lane's length, how far it runs from rush, and what's distinct."""

import argparse
import os

from routes import share
from support import median_apart, routes

from app.bots.arena import Arena
from app.bots.playtest import arenas
from app.layout import Layout


def describe(name: str, a: Arena) -> list[str]:
    out = []
    for team in "AB":
        r = routes(a, team)
        rush = r.rush.length_m

        def lane(tag, ln, flag=""):
            return f"{tag} {ln.length_m:.1f} m ({ln.length_m / rush:.2f}x, median {median_apart(ln, r.rush):.1f} m from rush{flag})"

        parts = [
            f"rush {rush:.1f} m",
            lane("support", r.careful),
            lane("flank", r.flank, ", distinct" if r.flank_distinct else ""),
        ]
        if r.pair:
            parts.append(
                lane("flank alt", r.pair.alt, ", distinct" if r.alt_distinct else "")
                + f" {100 * r.pair.delta:+.1f} % flank cost, share {100 * share(r.pair.delta, 0.07):.0f} %"
            )
        else:
            parts.append("no flank alt")
        parts.append(lane("own", r.own) if r.own else "no own route")
        out.append(f"{name} {team}: " + "; ".join(parts))
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layouts", nargs="*", help="default: the five samples (run.sh sets MAPS)")
    p.add_argument("--versions", action="store_true", help="all 16 versions, not only as drawn")
    a = p.parse_args()
    for path in a.layouts or os.environ["MAPS"].split():
        lay = Layout.model_validate_json(open(path).read())
        name = path.rsplit("/", 1)[-1].removesuffix(".layout.json")
        played = arenas(lay) if a.versions else [Arena(lay)]
        for k, ar in enumerate(played):
            for line in describe(f"{name}[{k}]" if a.versions else name, ar):
                print(line, flush=True)


if __name__ == "__main__":
    main()
