"""Seconds to build one option's arenas (as a fix round does) on busy maps, for whatever `app` is
on PYTHONPATH, so main and the built mix can be timed alike. Put #647's spike folder on the path
too (`build_time.busy_band`)."""

import time

from build_time import busy_band

from app.bots.playtest import arenas
from app.layout import Layout


def posts() -> Layout:
    """A placeable 90 x 90 m map of 144 separate 5 m walls (148 blockers): 144 islands."""
    w = 90.0
    c = [(0.5, 0.5), (w - 0.5, 0.5), (w - 0.5, w - 0.5), (0.5, w - 0.5)]
    walls = [(c[i - 1], c[i]) for i in range(4)]
    for i in range(144):
        x, y = 6 + 6.6 * (i % 12), 6 + 6.6 * (i // 12)
        walls.append(((x, y), (x + 5, y) if (i // 12) % 2 else (x, y + 5)))
    return Layout.model_validate({
        "version": 1, "size_m": [w, w], "walls": [{"a": a, "b": b} for a, b in walls],
        "covers": [], "markers": {"spawn_a": [3, 87], "spawn_b": [87, 3], "objective": [45, 45]},
    })  # fmt: skip


if __name__ == "__main__":
    for name, layout in (("busy band", busy_band()), ("144 separate 5 m walls", posts())):
        times = []
        for _ in range(3):
            t = time.perf_counter()
            built = arenas(layout)
            times.append(time.perf_counter() - t)
        print(f"{name}: {len(built)} arenas, {min(times):.2f}-{max(times):.2f} s", flush=True)
