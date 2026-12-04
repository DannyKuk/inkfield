"""Time of the second-route search per arena (both teams), with the island count, on given maps."""

import sys
import time

from routes import islands, second_route

from app.bots.playtest import arenas
from app.layout import Layout


def timed(name: str, layout: Layout) -> None:
    for a in arenas(layout)[:1]:
        t0 = time.time()
        n = len(islands(a))
        picks = [second_route(a, t) for t in "AB"]
        print(f"{name}: {a.rows}x{a.cols} cells, {n} islands, {time.time() - t0:.2f} s, "
              f"picks {[None if p is None else round(100 * p.delta, 1) for p in picks]}", flush=True)


def lattice() -> Layout:
    """146 separate 2 m walls on a 47 x 47 m map (with the outline, 150): one island each."""
    walls = [((0.5, 0.5), (46.5, 0.5)), ((46.5, 0.5), (46.5, 46.5)), ((46.5, 46.5), (0.5, 46.5)),
             ((0.5, 46.5), (0.5, 0.5))]
    for i in range(146):
        x, y = 3 + 3.2 * (i % 13), 3 + 3.2 * (i // 13)
        walls.append(((x, y), (x + 2, y) if (i // 13) % 2 else (x, y + 2)))
    return Layout.model_validate({
        "version": 1, "size_m": [47, 47], "walls": [{"a": a, "b": b} for a, b in walls], "covers": [],
        "markers": {"spawn_a": [2.5, 44.5], "spawn_b": [44.5, 2.5], "objective": [23.5, 23.5]},
    })


if __name__ == "__main__":
    for path in sys.argv[1:]:
        if path == "lattice":
            timed(path, lattice())
        elif path == "slowest":
            sys.path.insert(0, "tests")
            from test_bots_big_maps import slowest_at_the_caps

            timed(path, slowest_at_the_caps())
        else:
            timed(path.rsplit("/", 1)[-1], Layout.model_validate_json(open(path).read()))
