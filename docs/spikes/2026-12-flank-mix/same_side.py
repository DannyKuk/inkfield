"""Between two X points: where each route of a team's pair changes while it stays on its side."""

import json
import sys

import numpy as np
from routes import second_route, separation

from app.bots.playtest import arenas
from app.layout import Layout


def at(layout: Layout, x) -> Layout:
    return layout.model_copy(update={"markers": layout.markers.model_copy(update={"objective": tuple(x)})})


def main() -> None:
    layout = Layout.model_validate_json(open(sys.argv[1]).read())
    p, q = (json.loads(s) for s in sys.argv[2:4])
    ap, aq = arenas(at(layout, p)), arenas(at(layout, q))
    for k in range(len(ap)):
        for t in "AB":
            a, b = second_route(ap[k], t), second_route(aq[k], t)
            if a is None or b is None:
                continue
            for name in ("best", "alt"):
                lp = getattr(a, name)
                lq = min((b.best, b.alt), key=lambda lane: separation(lane, lp))  # the same side
                s = separation(lp, lq)
                if s <= 1.5:
                    continue
                u, v = np.array(lp.xy), np.array(lq.xy)
                d = np.hypot(u[:, None, 0] - v[None, :, 0], u[:, None, 1] - v[None, :, 1]).min(1)
                far = u[d > 1.0] - np.array(ap[k].offset)
                print(
                    f"placement {k} team {t} {name}: {lp.length_m:.1f} -> {lq.length_m:.1f} m, {s:.1f} m apart, "
                    f"differs at x {far[:, 0].min():.1f}-{far[:, 0].max():.1f}, y {far[:, 1].min():.1f}-{far[:, 1].max():.1f}"
                )


if __name__ == "__main__":
    main()
