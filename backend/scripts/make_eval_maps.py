"""Writes the eight hand-drawn eval maps (answer keys) from symmetric halves: the same every run.

    cd backend && uv run python -m scripts.make_eval_maps

Each map is built in a frame with the mirror axis at x = 40 and the centre at (40, 30), then shifted
a quarter metre so both fall on bot-grid cell centres (the grid mirrors exactly). A planted map is
its symmetric base with exactly one change; the base is kept here to measure against.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.layout import Layout

BACKEND = Path(__file__).resolve().parents[1]
OUT = BACKEND / "tests" / "fixtures" / "eval_maps"

W, H = 80.0, 60.0  # the drawing frame; the layout is a quarter metre larger each way
SHIFT = 0.25
SIZE = (W + 2 * SHIFT, H + 2 * SHIFT)
LO, HI = 6.0, (74.0, 54.0)  # the outline's corners

Point = tuple[float, float]
Seg = tuple[Point, Point]
Shape = tuple[list[Point], str]


def mirror(p: Point) -> Point:
    return (W - p[0], p[1])


def turn(p: Point) -> Point:
    """Half a turn about the centre."""
    return (W - p[0], H - p[1])


def rect(x0: float, y0: float, x1: float, y1: float) -> list[Point]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def outline() -> list[Seg]:
    (x0, y0), (x1, y1) = (LO, LO), HI
    return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]


@dataclass
class Plan:
    """A map in the drawing frame: `walls` and `covers` also get a `copy`, the shared ones not."""

    copy: Callable[[Point], Point]
    walls: list[Seg]  # copied
    covers: list[Shape]  # copied
    spawn_a: Point
    objective: Point
    shared_walls: list[Seg] = field(default_factory=list)  # on the axis or the outline: not copied
    shared_covers: list[Shape] = field(default_factory=list)

    def build(self) -> dict:
        c = self.copy
        walls = self.shared_walls + self.walls + [(c(a), c(b)) for a, b in self.walls]
        covers = (
            self.shared_covers + self.covers + [([c(p) for p in pts], h) for pts, h in self.covers]
        )
        return {
            "walls": walls,
            "covers": covers,
            "markers": {
                "spawn_a": self.spawn_a,
                "spawn_b": c(self.spawn_a),
                "objective": self.objective,
            },
        }


def lanes() -> dict:
    """Three lanes, X between two full covers; straight walls with open ends."""
    return Plan(
        copy=mirror,
        shared_walls=outline(),
        walls=[((20, 22), (20, 38)), ((26, 19), (35, 19)), ((26, 41), (35, 41))],
        shared_covers=[(rect(34, 23, 46, 26), "full"), (rect(34, 34, 46, 37), "full")],
        covers=[(rect(28, 11, 32, 15), "low"), (rect(28, 45, 32, 49), "low")],
        spawn_a=(12, 30),
        objective=(40, 30),
    ).build()


def diagonals() -> dict:
    """Spawns in opposite corners; slanted walls, one leaning on the outline."""
    return Plan(
        copy=turn,
        shared_walls=outline(),
        walls=[((16, 36), (26, 46)), ((20, 6), (26, 14)), ((28, 25), (31, 33))],
        covers=[
            (rect(12, 17, 16, 21), "low"),
            (rect(43, 33, 46.5, 36), "low"),
            (rect(34, 46, 46, 49), "full"),
        ],
        spawn_a=(13, 46),
        objective=(40, 30),
    ).build()


def rooms() -> dict:
    """A room on each side, built against the outline, a crate in its door leaving a narrow way
    beside it; a wall from the bottom edge."""
    return Plan(
        copy=mirror,
        shared_walls=[*outline(), ((40, 42), (40, 54))],
        walls=[
            ((18, 6), (18, 20)),
            ((32, 6), (32, 20)),
            ((18, 20), (22, 20)),
            ((29.5, 20), (32, 20)),
            ((20, 26), (20, 40)),
        ],
        covers=[
            (
                rect(23.5, 19, 25.5, 21),
                "low",
            ),  # 2 m: round a bigger one, rule 9 flags the narrow way
            (rect(23, 10.5, 27, 14.5), "low"),
            (rect(29, 27, 32, 39), "full"),
            (rect(26, 46, 30, 50), "low"),
        ],
        spawn_a=(12, 30),
        objective=(40, 30),
    ).build()


def cut_corners() -> dict:
    """An eight-sided outline with slanted corners; a bent wall."""
    octagon = [(16, 6), (64, 6), (74, 16), (74, 44), (64, 54), (16, 54), (6, 44), (6, 16)]
    return Plan(
        copy=turn,
        shared_walls=[(octagon[i], octagon[(i + 1) % 8]) for i in range(8)],
        walls=[((22, 32), (22, 46)), ((26, 12), (32, 18)), ((32, 18), (38, 16))],
        covers=[
            (rect(31, 24, 34, 36), "full"),
            (rect(12, 24, 16, 28), "low"),
            (rect(22, 22, 26, 26), "low"),
        ],
        spawn_a=(14, 42),
        objective=(40, 30),
    ).build()


def courtyard() -> dict:
    """X in a walled square with an opening in each side; four corner pieces of two walls each."""
    return Plan(
        copy=turn,
        shared_walls=outline(),
        walls=[
            ((12, 39), (20, 47)),
            ((37, 16), (26, 16)),
            ((26, 16), (26, 27)),
            ((26, 33), (26, 44)),
            ((26, 44), (37, 44)),
        ],
        covers=[
            (rect(32, 25, 35.5, 27.5), "low"),
            (rect(10.5, 20, 13.5, 32), "full"),
            (rect(18, 26, 22, 30), "low"),
        ],
        spawn_a=(12, 47),
        objective=(40, 30),
    ).build()


def shifted(layout: dict, spawn_a: Point | None = None, objective: Point | None = None) -> dict:
    markers = dict(layout["markers"])
    if spawn_a:
        markers["spawn_a"] = spawn_a
    if objective:
        markers["objective"] = objective
    return {**layout, "markers": markers}


def cover_base() -> dict:
    """Low cover where each team comes out from behind its screen, and on the middle lane."""
    return Plan(
        copy=mirror,
        shared_walls=[*outline(), ((34, 16), (46, 16)), ((34, 44), (46, 44))],
        walls=[((20, 23), (20, 37))],
        covers=[
            (rect(24, 19.5, 27.5, 23), "low"),
            (rect(28, 28, 31.5, 31.5), "low"),
            (rect(24, 37, 27.5, 40.5), "low"),
        ],
        spawn_a=(12, 30),
        objective=(40, 30),
    ).build()


def no_cover_a() -> dict:
    """Planted: A's three low covers gone."""
    base = cover_base()
    return {**base, "covers": [c for c in base["covers"] if min(x for x, _ in c[0]) > W / 2]}


def x_base() -> dict:
    """Slanted walls toward the middle; full cover above and below X, low cover either side."""
    return Plan(
        copy=mirror,
        shared_walls=outline(),
        shared_covers=[(rect(38.5, 12, 41.5, 24), "full"), (rect(38.5, 36, 41.5, 48), "full")],
        walls=[((20, 24), (20, 36)), ((24, 12), (32, 20)), ((24, 48), (32, 40))],
        covers=[(rect(33, 28, 36, 32), "low")],
        spawn_a=(12, 30),
        objective=(40, 30),
    ).build()


def x_near_b() -> dict:
    """Planted: X moved 15 m, to beside B's lower way out."""
    return shifted(x_base(), objective=(53, 37))


def spawn_base() -> dict:
    """Each spawn behind a bent screen of three walls."""
    return Plan(
        copy=mirror,
        shared_walls=outline(),
        shared_covers=[(rect(38, 18, 42, 22), "low"), (rect(38, 38, 42, 42), "low")],
        walls=[
            ((15, 20), (19, 24)),
            ((19, 24), (19, 36)),
            ((19, 36), (15, 40)),
            ((30, 6), (30, 14)),
            ((30, 46), (30, 54)),
        ],
        covers=[(rect(25, 24, 28, 36), "full")],
        spawn_a=(12, 30),
        objective=(40, 30),
    ).build()


def spawn_a_open() -> dict:
    """Planted: spawn A moved out from behind its screen into the open."""
    return shifted(spawn_base(), spawn_a=(14, 15))


@dataclass(frozen=True)
class EvalMap:
    name: str
    title: str
    tests: str
    build: Callable[[], dict]
    base: Callable[[], dict] | None = None  # planted maps: the fair map before the one change
    planted: str = ""


MAPS = [
    EvalMap("01-lanes", "Lanes", "straight walls, open wall ends, low and full cover", lanes),
    EvalMap("02-diagonals", "Diagonals", "slanted walls, spawns in opposite corners", diagonals),
    EvalMap(
        "03-rooms",
        "Rooms",
        "a room on each side, walls joined to the outline, a narrow way past a crate",
        rooms,
    ),
    EvalMap("04-cut-corners", "Cut corners", "an eight-sided outline, a bent wall", cut_corners),
    EvalMap("05-courtyard", "Courtyard", "X in a walled square with four openings", courtyard),
    EvalMap(
        "06-no-cover-a",
        "No cover for A",
        "low cover on one side only",
        no_cover_a,
        cover_base,
        "A's three low covers removed; B keeps its three",
    ),
    EvalMap(
        "07-x-near-b",
        "X near B",
        "slanted walls, X off the middle",
        x_near_b,
        x_base,
        "X moved 15 m from the middle to beside B's lower exit",
    ),
    EvalMap(
        "08-spawn-a-open",
        "Spawn A in the open",
        "bent spawn screens, a spawn outside its screen",
        spawn_a_open,
        spawn_base,
        "spawn A moved out from behind its screen into the open corner",
    ),
]


def to_layout(drawn: dict) -> Layout:
    """The drawing frame shifted by a quarter metre, as a layout."""

    def p(q: Point) -> list[float]:
        return [round(q[0] + SHIFT, 3), round(q[1] + SHIFT, 3)]

    return Layout.model_validate(
        {
            "version": 1,
            "size_m": list(SIZE),
            "walls": [{"a": p(a), "b": p(b)} for a, b in drawn["walls"]],
            "covers": [{"points": [p(q) for q in pts], "height": h} for pts, h in drawn["covers"]],
            "markers": {k: p(v) for k, v in drawn["markers"].items()},
            "theme": None,
            "outside": [],
        }
    )


def layout_json(layout: Layout) -> str:
    return json.dumps(layout.model_dump(mode="json"), indent=2) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for m in MAPS:
        (OUT / f"{m.name}.layout.json").write_text(layout_json(to_layout(m.build())))


if __name__ == "__main__":
    main()
