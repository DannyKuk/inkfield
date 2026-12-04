"""Seconds to build one option's arenas in one process, as a fix round's option does: K = 4 (today) and 16."""

import sys
import time

from spread import spread_arenas

from app.bots.playtest import placeable
from app.layout import Layout


def busy_band() -> Layout:
    """The slowest kind of map found at the 150-blocker cap: a portrait page, walls and thin full covers in one band."""
    w, h = 80.0, 113.0
    corners = [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]
    walls = [{"a": corners[i - 1], "b": corners[i]} for i in range(4)]
    for k in range(50):
        o = 0.05 * k
        walls.append({"a": [8 + o, 2.0], "b": [78.0, 100.0 - o]})
    covers = []
    for k in range(24):
        o = 0.05 * k + 0.02
        covers.append(
            {
                "points": [[8 + o, 2.0], [78.0, 100.0 - o], [78.0, 100.2 - o], [8.2 + o, 2.0]],
                "height": "full",
            }
        )
    markers = {"spawn_a": [10.0, 105.0], "spawn_b": [70.0, 108.0], "objective": [20.0, 80.0]}
    return Layout.model_validate(
        {"version": 1, "size_m": [w, h], "walls": walls, "covers": covers, "markers": markers}
    )


def main() -> None:
    maps = [
        (p.rsplit("/", 1)[-1], Layout.model_validate_json(open(p).read())) for p in sys.argv[1:]
    ]
    maps.append(("busy band, 150 blockers", busy_band()))
    for name, layout in maps:
        row = []
        for k, spread in ((4, 0.0), (16, 0.5)):
            t = time.time()
            spread_arenas(layout, k, spread)
            row.append(f"K={k}: {time.time() - t:.2f} s")
        print(name, f"placeable={placeable(layout)}", *row, flush=True)


if __name__ == "__main__":
    main()
