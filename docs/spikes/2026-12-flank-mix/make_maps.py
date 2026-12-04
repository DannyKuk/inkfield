"""Two hand-built maps for the rule's cases no fixture shows: a crate in open ground, and one door to X."""

import json
from pathlib import Path

HERE = Path(__file__).parent


def box(w, h, m=0.5):
    p = [(m, m), (w - m, m), (w - m, h - m), (m, h - m)]
    return [{"a": list(p[i]), "b": list(p[(i + 1) % 4])} for i in range(4)]


def crate(cx, cy, s, height="low"):
    h = s / 2
    pts = [[cx - h, cy - h], [cx + h, cy - h], [cx + h, cy + h], [cx - h, cy + h]]
    return {"points": pts, "height": height}


BASE = {"version": 1, "size_m": [60.0, 40.0], "theme": None, "outside": []}
MAPS = {
    # open ground, a 1 m crate on the straight line from spawn A to X
    "open-crate": {
        **BASE,
        "walls": box(60, 40),
        "covers": [crate(19.0, 26.0, 1.0)],
        "markers": {"spawn_a": [8.0, 32.0], "spawn_b": [52.0, 8.0], "objective": [30.0, 20.0]},
    },
    # X in a room whose only door is 4 m wide, a 1.5 m crate in the room
    "one-door": {
        **BASE,
        "walls": box(60, 40)
        + [{"a": [45.0, 0.5], "b": [45.0, 18.0]}, {"a": [45.0, 22.0], "b": [45.0, 39.5]}],
        "covers": [crate(50.0, 20.0, 1.5)],
        "markers": {"spawn_a": [8.0, 10.0], "spawn_b": [8.0, 30.0], "objective": [54.0, 20.0]},
    },
}
# the same two maps with a full-height pillar instead of the crate
MAPS["open-pillar"] = {**MAPS["open-crate"], "covers": [crate(19.0, 26.0, 1.0, "full")]}
MAPS["one-door-pillar"] = {**MAPS["one-door"], "covers": [crate(50.0, 20.0, 1.5, "full")]}

if __name__ == "__main__":
    for name, layout in MAPS.items():
        (HERE / f"{name}.layout.json").write_text(json.dumps(layout, indent=1) + "\n")
