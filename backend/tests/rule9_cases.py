"""Example layouts for what rule 9 counts as one passage, with the expected markers."""

import itertools
import math
from dataclasses import dataclass, field
from pathlib import Path

from app.layout import Layout

Point = tuple[float, float]
Wall = tuple[Point, Point]
Box = tuple[float, float, float, float]
Area = Box | tuple[Box, ...]  # one passage: a box, or several boxes for a bent lane

FIXTURES = Path(__file__).parent / "fixtures"
OUTLINE: list[Wall] = [
    ((1.0, 1.0), (39.0, 1.0)),
    ((39.0, 1.0), (39.0, 29.0)),
    ((39.0, 29.0), (1.0, 29.0)),
    ((1.0, 29.0), (1.0, 1.0)),
]
SPAWNS = {"a": (3.0, 3.0), "b": (37.0, 27.0), "x": (10.0, 2.0)}
DOOR_TOL = 0.3  # a door's marker lies within this of the door's middle


@dataclass(frozen=True)
class Case:
    id: str
    family: str
    says: str  # what the layout is, in plain words
    walls: list[Wall]
    expect: list[Area]  # one area per passage; each marker must fall in its own area
    covers: list[list[Point]] = field(default_factory=list)
    markers: dict[str, Point] = field(default_factory=lambda: dict(SPAWNS))
    confirmed: bool = False  # the user already decided this row
    sample: str = ""  # a committed sample layout instead of walls
    width: float | None = None  # the width the explanation names, when it matters

    def layout(self) -> Layout:
        if self.sample:
            return Layout.model_validate_json((FIXTURES / f"{self.sample}.layout.json").read_text())
        m = self.markers
        return Layout.model_validate(
            {
                "version": 1,
                "size_m": [40.0, 30.0],
                "walls": [{"a": list(p), "b": list(q)} for p, q in OUTLINE + self.walls],
                "covers": [{"points": [list(p) for p in c], "height": "full"} for c in self.covers],
                "markers": {"spawn_a": m["a"], "spawn_b": m["b"], "objective": m["x"]},
            }
        )


def door(x: float, y: float) -> Box:
    return (x - DOOR_TOL, y - DOOR_TOL, x + DOOR_TOL, y + DOOR_TOL)


def rect(x0, y0, x1, y1) -> list[Point]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def turn(points: list[Point], deg: float, centre: Point = (20.0, 15.0)) -> list[Point]:
    """Points turned `deg` degrees about `centre`."""
    a = math.radians(deg)
    cx, cy = centre
    return [
        (
            cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a),
            cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a),
        )
        for x, y in points
    ]


def around(points: list[Point]) -> Box:
    """The box around some points."""
    return (
        min(p[0] for p in points),
        min(p[1] for p in points),
        max(p[0] for p in points),
        max(p[1] for p in points),
    )


def box(x0, y0, x1, y1) -> list[Wall]:
    return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]


def cut(a: Point, b: Point, *doors: tuple[float, float]) -> list[Wall]:
    """Wall a-b with doors given as (middle's distance from a, clear width)."""
    length = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
    at = lambda d: (a[0] + (b[0] - a[0]) * d / length, a[1] + (b[1] - a[1]) * d / length)  # noqa: E731
    stops = [0.0]
    for mid, clear in sorted(doors):
        stops += [mid - clear / 2 - 0.2, mid + clear / 2 + 0.2]
    stops.append(length)
    return [(at(s), at(e)) for s, e in zip(stops[::2], stops[1::2], strict=True)]


def pieces(walls: list[Wall], step: float = 1.0) -> list[Wall]:
    """The same walls drawn in pieces about `step` metres long."""
    out = []
    for (x0, y0), (x1, y1) in walls:
        n = max(1, round(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / step))
        pts = [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]
        out += list(itertools.pairwise(pts))
    return out


def jittered(walls: list[Wall], step: float = 2.0, amp: float = 0.05) -> list[Wall]:
    """The same walls drawn by hand: pieces about `step` long whose joins sit `amp` off the line,
    alternately to each side."""
    out = []
    for (x0, y0), (x1, y1) in walls:
        length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        n = max(1, round(length / step))
        nx, ny = -(y1 - y0) / length, (x1 - x0) / length
        pts = []
        for k in range(n + 1):
            off = 0.0 if k in (0, n) else amp * (1 if k % 2 else -1)
            pts.append((x0 + (x1 - x0) * k / n + nx * off, y0 + (y1 - y0) * k / n + ny * off))
        out += list(itertools.pairwise(pts))
    return out


def side_rooms(clear: float) -> tuple[list[Wall], Box]:
    """A corridor `clear` m wide along x (5-33, open ends) with 1.0 m doors at x 8, 15, 22, 29
    into four rooms below it."""
    low = 10.0 + clear + 0.4
    walls = [((5.0, 10.0), (33.0, 10.0))] + cut(
        (5.0, low), (33.0, low), *[(x - 5.0, 1.0) for x in (8, 15, 22, 29)]
    )
    walls += [((4.5 + 7 * k, low), (4.5 + 7 * k, 20.0)) for k in range(5)]
    walls += [((4.5, 20.0), (32.5, 20.0)), ((5.0, low), (4.5, low))]
    return walls, (5.0, 10.2, 33.0, low - 0.2)


def divider(*doors: tuple[float, float], x: float = 20.0) -> list[Wall]:
    """A wall across the map at `x` with doors at (middle y, clear width)."""
    return cut((x, 1.0), (x, 29.0), *[(y - 1.0, c) for y, c in doors])


def hall(doors_top, doors_bottom, clear=1.6, x0=8.0, x1=32.0, top=12.0, closed=True):
    """A hall along x with doors (middle x, clear width) in its top and bottom walls."""
    low = top + clear + 0.4
    walls = cut((x0, top), (x1, top), *[(x - x0, c) for x, c in doors_top])
    walls += cut((x0, low), (x1, low), *[(x - x0, c) for x, c in doors_bottom])
    if closed:
        walls += [((x0, top), (x0, low)), ((x1, top), (x1, low))]
    return walls, (x0, top + 0.2, x1, low - 0.2)


def corner_room(top_x: float, right_y: float) -> list[Wall]:
    """Room 10-20 x 10-20 with 1.0 m doors starting at `top_x` (top wall) and `right_y` (right)."""
    top = [((10.0, 10.0), (top_x, 10.0)), ((top_x + 1.4, 10.0), (20.0, 10.0))]
    right = [((20.0, 10.0), (20.0, right_y)), ((20.0, right_y + 1.4), (20.0, 20.0))]
    return top + right + [((10.0, 10.0), (10.0, 20.0)), ((10.0, 20.0), (20.0, 20.0))]


def two_rooms(clear: float) -> list[Wall]:
    """Rooms 4-14 and 24-34 (y 8-18) joined by a 10 m corridor `clear` metres wide."""
    low, high = 13.0 - clear / 2 - 0.2, 13.0 + clear / 2 + 0.2
    left = box(4, 8, 14, 18)[:1] + box(4, 8, 14, 18)[2:]
    left += [((14, 8), (14, low)), ((14, high), (14, 18))]
    right = box(24, 8, 34, 18)[:3] + [((24, 18), (24, high)), ((24, low), (24, 8))]
    return left + right + [((14, low), (24, low)), ((14, high), (24, high))]


ROOMS_MARKERS = {"a": (8.0, 13.0), "b": (30.0, 13.0), "x": (20.0, 5.0)}


def street(width: float, walled: bool) -> tuple[list[Wall], float]:
    """A 1.6 m hall along y 13-15.0 (x 1-39) crossed at x 14 by a street `width` m clear."""
    far = 14.4 + width
    walls = [((1.0, y), (14.0, y)) for y in (13.0, 15.0)]
    walls += [((far, y), (39.0, y)) for y in (13.0, 15.0)]
    if walled:
        walls += [((x, 1.0), (x, 13.0)) for x in (14.0, far)]
        walls += [((x, 15.0), (x, 29.0)) for x in (14.0, far)]
    return walls, far


def side_entrance(opening: float) -> list[Wall]:
    """A 1.6 m hall (y 13-15, outline to outline) with a room entrance in its top wall."""
    return [((1.0, 13.0), (14.0, 13.0)), ((14.4 + opening, 13.0), (39.0, 13.0))] + [
        ((1.0, 15.0), (39.0, 15.0))
    ]


def ell(clear: float) -> list[Wall]:
    t = clear + 0.4
    walls = [((10.0, 1.0), (10.0, 10.0)), ((10.0, 10.0), (25.0, 10.0))]
    return walls + [((10 + t, 1.0), (10 + t, 10 - t)), ((10 + t, 10 - t), (25.0, 10 - t))]


def zed(clear: float) -> list[Wall]:
    t = clear + 0.4
    walls = [
        ((10.0, 1.0), (10.0, 10.0)),
        ((10.0, 10.0), (20.0, 10.0)),
        ((20.0, 10.0), (20.0, 29.0)),
    ]
    walls += [((10 + t, 1.0), (10 + t, 10 - t)), ((10 + t, 10 - t), (20 + t, 10 - t))]
    return walls + [((20 + t, 10 - t), (20 + t, 29.0))]


def zigzag() -> list[Wall]:
    kinks = [(5.0 + 3 * k, 10.0 + (1.0 if k % 2 else 0.0)) for k in range(9)]
    walls = list(itertools.pairwise(kinks))
    return walls + [((a[0], a[1] + 1.4), (b[0], b[1] + 1.4)) for a, b in walls]


def tee(clear: float) -> list[Wall]:
    t = clear + 0.4
    walls = [((5.0, 14.0), (35.0, 14.0)), ((5.0, 14 + t), (19.3, 14 + t))]
    walls += [((19.3 + t, 14 + t), (35.0, 14 + t)), ((19.3, 14 + t), (19.3, 29.0))]
    return walls + [((19.3 + t, 14 + t), (19.3 + t, 29.0))]


def crossroads(clear: float) -> list[Wall]:
    """Two halls `clear` m wide crossing at (20, 15), each from outline to outline."""
    h = clear / 2 + 0.2
    walls = []
    for s in (-1, 1):
        walls += [
            ((1.0, 15 + s * h), (20 - h, 15 + s * h)),
            ((20 + h, 15 + s * h), (39.0, 15 + s * h)),
        ]
        walls += [
            ((20 + s * h, 1.0), (20 + s * h, 15 - h)),
            ((20 + s * h, 15 + h), (20 + s * h, 29.0)),
        ]
    return walls


def vestibule(depth_y0: float, depth_y1: float, door2_y: float) -> list[Wall]:
    """Walls at x 20 and 22 (1.6 m apart, clear) closed into a box from y0 to y1 by two short
    walls; a 1.0 m door at y 10.7 in the left wall and one at `door2_y` in the right."""
    return (
        divider((10.7, 1.0))
        + divider((door2_y, 1.0), x=22.0)
        + [((20.0, depth_y0), (22.0, depth_y0)), ((20.0, depth_y1), (22.0, depth_y1))]
    )


def closet(deep: float, wide: float = 1.6) -> list[Wall]:
    """Walls at x 20 and 20.4 + `deep` across the map, each with a 1.0 m door at y 10.7, closed
    into a box `wide` m long (clear) by two short walls: a closet between facing doors."""
    y0 = 10.7 - wide / 2 - 0.2
    x1 = 20.4 + deep
    return (
        divider((10.7, 1.0))
        + divider((10.7, 1.0), x=x1)
        + [((20.0, y0), (x1, y0)), ((20.0, y0 + wide + 0.4), (x1, y0 + wide + 0.4))]
    )


def niche() -> list[Wall]:
    """A wall across the map with a 3 m door at y 25 and a niche 1.0 m wide, 0.4 m deep."""
    return [
        ((20.0, 1.0), (20.0, 10.0)),
        ((20.0, 10.0), (20.6, 10.0)),
        ((20.6, 10.0), (20.6, 11.4)),
        ((20.6, 11.4), (20.0, 11.4)),
        ((20.0, 11.4), (20.0, 23.3)),
        ((20.0, 26.7), (20.0, 29.0)),
    ]


FIELD = [
    rect(12 + 3.3 * i, 10 + 3.3 * j, 14 + 3.3 * i, 12 + 3.3 * j) for i in range(4) for j in range(3)
]
FIELD_LANES = [(14.0 + 3.3 * i, 10.0, 15.3 + 3.3 * i, 18.6) for i in range(3)] + [
    (12.0, 12.0 + 3.3 * j, 25.2, 13.3 + 3.3 * j) for j in range(2)
]

HALL_1, HALL_1_FLOOR = hall([(14.0, 1.0)], [(15.0, 1.0)])
HALL_3, HALL_3_FLOOR = hall([(14.0, 1.0)], [(17.0, 1.0)])
HALL_0, HALL_0_FLOOR = hall([(14.0, 1.0)], [(14.0, 1.0)])
HALL_END, HALL_END_FLOOR = hall([(10.0, 1.0)], [(11.0, 1.0)], clear=1.0)
HALL_OPEN, HALL_OPEN_FLOOR = hall([(14.0, 1.0)], [(16.0, 1.0)], x0=1.0, x1=39.0, closed=False)
ROOM14 = (
    cut((12.0, 8.0), (26.0, 8.0), (4.0, 1.0))
    + cut((26.0, 8.0), (26.0, 20.0), (6.0, 1.0))
    + cut((26.0, 20.0), (12.0, 20.0), (7.0, 1.0))
    + cut((12.0, 20.0), (12.0, 8.0), (3.0, 1.0))
)
HALL_END_06, _ = hall([(10.0, 0.6)], [(10.5, 0.6)])
SIDE_ROOMS, SIDE_ROOMS_FLOOR = side_rooms(1.0)
STREET3, FAR3 = street(3.0, walled=True)
STREET_OPEN, FAR_OPEN = street(1.6, walled=False)

CASES = [
    # --- doors --------------------------------------------------------------------------------
    Case(
        "door",
        "one door",
        "a 1.0 m door in a wall across the map",
        divider((10.7, 1.0)),
        [door(20.0, 10.7)],
        confirmed=True,
    ),
    Case(
        "door-jamb-wall",
        "one door, measured twice",
        "a wall joins one jamb of the door",
        divider((10.7, 1.0)) + [((20.0, 10.0), (24.0, 10.0))],
        [door(20.0, 10.7)],
        confirmed=True,
    ),
    Case(
        "door-through-corridor",
        "one door, measured twice",
        "walls at both jambs run 3 m out on each side: a 6 m corridor through the wall",
        divider((10.7, 1.0)) + [((17.0, 10.0), (23.0, 10.0)), ((17.0, 11.4), (23.0, 11.4))],
        [(17.0, 10.0, 23.0, 11.4)],
        confirmed=True,
    ),
    Case(
        "open-corner",
        "one door, measured twice",
        "a room corner where both walls stop short, 1.0 m clear on the diagonal",
        [
            ((10.0, 10.0), (19.0, 10.0)),
            ((20.0, 11.0), (20.0, 20.0)),
            ((10.0, 10.0), (10.0, 20.0)),
            ((10.0, 20.0), (20.0, 20.0)),
        ],
        [door(19.5, 10.5)],
    ),
    Case(
        "open-corner-door",
        "doors by a corner",
        "the open corner with a 1.0 m door in the top wall 2 m from the corner: two doors",
        [
            ((10.0, 10.0), (16.8, 10.0)),
            ((18.2, 10.0), (19.0, 10.0)),
            ((20.0, 11.0), (20.0, 20.0)),
            ((10.0, 10.0), (10.0, 20.0)),
            ((10.0, 20.0), (20.0, 20.0)),
        ],
        [door(17.5, 10.0), door(19.5, 10.5)],
    ),
    Case(
        "stub-behind-door",
        "things beside or behind a door",
        "a 2.5 m wall stub starts 0.5 m behind a 1.6 m door, across its way",
        divider((11.0, 1.6)) + [((20.5, 10.6), (23.0, 10.6))],
        [(19.5, 9.8, 21.0, 12.2)],
    ),
    Case(
        "crate-behind-door",
        "things beside or behind a door",
        "a 1.2 m crate 1.1 m behind a 1.0 m door, face parallel to the wall",
        divider((10.7, 1.0)),
        [door(20.0, 10.7)],
        covers=[rect(21.3, 10.1, 22.5, 11.3)],
    ),
    Case(
        "crate-beside-door",
        "things beside or behind a door",
        "a small crate 0.8 m from the door on the wall's far side",
        divider((10.7, 1.0)),
        [door(20.0, 10.7)],
        covers=[rect(21.0, 9.0, 21.6, 9.6)],
        width=1.0,
    ),
    Case(
        "crate-off-door-face",
        "things beside or behind a door",
        "a crate 0.1 m off the far face of a 1.6 m door: behind the door, not in its wall line",
        divider((11.0, 1.6)),
        [door(20.0, 11.0)],
        covers=[rect(20.3, 10.6, 20.9, 11.4)],
        width=1.6,
    ),
    Case(
        "crate-at-door",
        "things beside or behind a door",
        "a 0.6 m crate 0.1 m off the far face of a 1.0 m door, over half of it: the door's marker"
        " and its own width",
        divider((10.7, 1.0)),
        [door(20.0, 10.7)],
        covers=[rect(20.3, 10.7, 20.9, 11.3)],
        width=1.0,
    ),
    Case(
        "baffle-short",
        "things beside or behind a door",
        "a 1.5 m wall 1.2 m behind the door: the narrow strip is under 2 m long",
        divider((10.7, 1.0)) + [((21.6, 10.0), (21.6, 11.5))],
        [door(20.0, 10.7)],
    ),
    Case(
        "baffle-long",
        "things beside or behind a door",
        "a 2.5 m wall 1.2 m behind the door: a 2.5 m lane of its own",
        divider((10.7, 1.0)) + [((21.6, 9.5), (21.6, 12.0))],
        [door(20.0, 10.7), (20.2, 9.5, 21.4, 12.0)],
    ),
    Case(
        "baffle-long-shifted",
        "things beside or behind a door",
        "the 2.5 m wall moved 1.0 m along: it faces the door's wall for 1.5 m and the door for the"
        " rest, still a lane of its own",
        divider((10.7, 1.0)) + [((21.6, 10.5), (21.6, 13.0))],
        [door(20.0, 10.7), (20.2, 10.5, 21.4, 13.0)],
    ),
    Case(
        "crate-long-behind-door",
        "things beside or behind a door",
        "a 2 m crate 0.7 m behind a 1.0 m door, moved 0.5 m along: 2 m of narrow floor beside it,"
        " a lane of its own like the moved wall",
        divider((10.7, 1.0)),
        [door(20.0, 10.7), (20.2, 10.2, 20.9, 12.2)],
        covers=[rect(20.9, 10.2, 22.9, 12.2)],
    ),
    Case(
        "crate-in-door",
        "openings in one wall line",
        "a crate in the middle of a 3.0 m door leaves two 1.0 m slots",
        divider((11.7, 3.0)),
        [door(20.0, 10.7), door(20.0, 12.7)],
        covers=[rect(19.6, 11.2, 20.4, 12.2)],
    ),
    Case(
        "crate-half-in-door",
        "openings in one wall line",
        "a crate fills one side of a 1.6 m door, leaving one 1.0 m slot",
        divider((11.0, 1.6)),
        [door(20.0, 11.3)],
        covers=[rect(19.5, 10.0, 20.1, 10.8)],
    ),
    Case(
        "pier",
        "openings in one wall line",
        "two 1.0 m doors with a 0.4 m pier between",
        divider((10.7, 1.0), (12.5, 1.0)),
        [door(20.0, 10.7), door(20.0, 12.5)],
        confirmed=True,
    ),
    Case(
        "corner-doors",
        "doors by a corner",
        "1.0 m doors on the top and right walls of a room, 1.6 m and 2 m from the corner",
        corner_room(17.0, 12.0),
        [door(17.7, 10.0), door(20.0, 12.7)],
        confirmed=True,
    ),
    Case(
        "corner-post",
        "doors by a corner",
        "1.0 m doors either side of a room's corner post",
        corner_room(18.5999, 10.0001),
        [door(19.3, 10.0), door(20.0, 10.7)],
    ),
    Case(
        "shared-jamb",
        "doors by a corner",
        "two 1.0 m doors at right angles sharing one jamb (a T of walls)",
        [((1.0, 15.0), (18.6, 15.0)), ((20.0, 15.0), (39.0, 15.0)), ((20.0, 1.0), (20.0, 13.6))],
        [door(19.3, 15.0), door(20.0, 14.3)],
    ),
    Case(
        "room-two-doors",
        "doors in series",
        "a room with 1.0 m doors in opposite walls, 10 m apart",
        cut((10.0, 10.0), (10.0, 20.0), (5.0, 1.0))
        + cut((20.0, 10.0), (20.0, 20.0), (5.0, 1.0))
        + [((10.0, 10.0), (20.0, 10.0)), ((10.0, 20.0), (20.0, 20.0))],
        [door(10.0, 15.0), door(20.0, 15.0)],
        confirmed=True,
    ),
    Case(
        "vestibule",
        "doors in series",
        "a box 1.6 m deep and 3.6 m long between two 1.0 m doors (an airlock)",
        vestibule(9.0, 13.0, 11.5),
        [door(20.0, 10.7), door(22.0, 11.5), (20.2, 9.2, 21.8, 12.8)],
    ),
    Case(
        "closet",
        "doors in series",
        "a box 1.6 m by 1.6 m between two 1.0 m doors",
        vestibule(10.0, 12.0, 11.3),
        [door(20.0, 10.7), door(22.0, 11.3)],
    ),
    # --- lanes --------------------------------------------------------------------------------
    Case(
        "corridor",
        "corridors",
        "a 1.0 m corridor, 10 m long, between two rooms",
        two_rooms(1.0),
        [(14.0, 12.3, 24.0, 13.7)],
        markers=ROOMS_MARKERS,
        confirmed=True,
    ),
    Case(
        "dead-end",
        "corridors",
        "a 1.0 m dead-end corridor from the outline",
        [((19.3, 1.0), (19.3, 9.0)), ((20.7, 1.0), (20.7, 9.0))],
        [(19.3, 1.0, 20.7, 9.0)],
        confirmed=True,
    ),
    Case(
        "ell",
        "corridors",
        "a 1.0 m corridor with one right-angle bend",
        ell(1.0),
        [((10.0, 1.0, 11.4, 10.0), (10.0, 8.6, 25.0, 10.0))],
    ),
    Case(
        "zed",
        "corridors",
        "a 1.0 m corridor with two bends",
        zed(1.0),
        [((10.0, 1.0, 11.4, 10.0), (10.0, 8.6, 21.4, 10.0), (20.0, 8.6, 21.4, 29.0))],
    ),
    Case(
        "zigzag",
        "corridors",
        "a 1.0 m corridor drawn as a zigzag of 3 m pieces",
        zigzag(),
        [(5.0, 10.0, 29.0, 12.4)],
    ),
    Case(
        "corridor-end-door",
        "corridors",
        "a 1.6 m corridor whose far end has a wall with a 1.0 m door",
        two_rooms(1.6) + [((24.0, 12.0), (24.0, 12.3)), ((24.0, 13.7), (24.0, 14.0))],
        [(14.0, 12.0, 24.0, 14.0), door(24.0, 13.0)],
        markers=ROOMS_MARKERS,
    ),
    Case(
        "hall-doors-offset",
        "doors off a narrow hall",
        "a closed 1.6 m hall, 1.0 m doors in its top and bottom walls 1 m apart",
        HALL_1,
        [door(14.0, 12.0), door(15.0, 14.0), HALL_1_FLOOR],
        confirmed=True,
    ),
    Case(
        "hall-doors-apart",
        "doors off a narrow hall",
        "as above, doors 3 m apart",
        HALL_3,
        [door(14.0, 12.0), door(17.0, 14.0), HALL_3_FLOOR],
        confirmed=True,
    ),
    Case(
        "hall-doors-facing",
        "doors off a narrow hall",
        "as above, doors facing each other",
        HALL_0,
        [door(14.0, 12.0), door(14.0, 14.0), HALL_0_FLOOR],
    ),
    Case(
        "hall-doors-near-end",
        "doors off a narrow hall",
        "a closed 1.0 m hall, doors 2 and 3 m from its end",
        HALL_END,
        [door(10.0, 12.0), door(11.0, 13.4), HALL_END_FLOOR],
    ),
    Case(
        "hall-doors-open",
        "doors off a narrow hall",
        "a 1.6 m hall from outline to outline, doors 2 m apart",
        HALL_OPEN,
        [door(14.0, 12.0), door(16.0, 14.0), HALL_OPEN_FLOOR],
    ),
    Case(
        "side-entrance",
        "side openings",
        "a 3.6 m room entrance off a 1.6 m hall",
        side_entrance(3.6),
        [(1.0, 13.0, 39.0, 15.0)],
    ),
    Case(
        "side-opening-wide",
        "side openings",
        "a 4.6 m opening off a 1.6 m hall splits it in two",
        side_entrance(4.6),
        [(1.0, 13.0, 14.2, 15.0), (18.8, 13.0, 39.0, 15.0)],
    ),
    Case(
        "tee",
        "junctions",
        "a 1.0 m corridor with a 1.0 m branch (a T)",
        tee(1.0),
        [(5.0, 14.0, 35.0, 15.4), (19.3, 14.0, 20.7, 29.0)],
    ),
    Case(
        "crossroads",
        "junctions",
        "two 1.6 m halls crossing",
        crossroads(1.6),
        [(1.0, 14.0, 39.0, 16.0), (19.0, 1.0, 21.0, 29.0)],
    ),
    Case(
        "wide-cross-street",
        "junctions",
        "a 1.6 m hall crossed by a walled 3 m street",
        STREET3,
        [(1.0, 13.0, 14.0, 15.0), (FAR3, 13.0, 39.0, 15.0)],
    ),
    Case(
        "narrow-gap-across",
        "junctions",
        "a 1.6 m hall with 1.6 m gaps facing each other in both walls, open ground beyond",
        STREET_OPEN,
        [door(15.0, 13.0), door(15.0, 15.0), (1.0, 13.0, 39.0, 15.0)],
    ),
    Case(
        "alley",
        "corridors",
        "a 14 m cover 1.3 m from the outline",
        [],
        [(1.0, 5.0, 2.5, 19.0)],
        covers=[rect(2.5, 5.0, 4.5, 19.0)],
        confirmed=True,
    ),
    # --- covers -------------------------------------------------------------------------------
    Case(
        "two-crates",
        "covers in open ground",
        "two crates 1 m apart in open ground",
        [],
        [],
        covers=[rect(10, 10, 12, 12), rect(13, 10, 15, 12)],
        confirmed=True,
    ),
    Case(
        "crate-by-wall",
        "covers in open ground",
        "a 1 m crate 1.3 m from the outline",
        [],
        [],
        covers=[rect(2.5, 5, 3.5, 6)],
        confirmed=True,
    ),
    Case(
        "crates-by-wall",
        "covers in open ground",
        "two 1 m crates 0.8 m from the outline, 1 m apart: a 3 m strip behind them (a lane, reached"
        " only through narrow gaps) and the slot between them (a door into it)",
        [],
        [(1.2, 5.0, 2.0, 8.0), (2.0, 6.0, 3.0, 7.0)],
        covers=[rect(2.0, 5, 3.0, 6), rect(2.0, 7, 3.0, 8)],
    ),
    Case(
        "crate-row",
        "covers in open ground",
        "seven 2 m crates in a row, 1 m apart: the inner four gaps",
        [],
        [(12.0 + 3 * i, 14.0, 13.0 + 3 * i, 16.0) for i in range(1, 5)],
        covers=[rect(10 + 3 * i, 14, 12 + 3 * i, 16) for i in range(7)],
        confirmed=True,
    ),
    Case(
        "crate-field",
        "covers in open ground",
        "a field of 4 x 3 crates (2 m) with 1.3 m lanes: one marker per lane",
        [],
        FIELD_LANES,
        covers=FIELD,
    ),
    # --- walls drawn in pieces ----------------------------------------------------------------
    Case(
        "room-pieces",
        "walls drawn in pieces",
        "a 14 x 12 m room with a 1.0 m door in each wall, walls drawn in 1 m pieces",
        pieces(ROOM14),
        [door(16.0, 8.0), door(26.0, 14.0), door(19.0, 20.0), door(12.0, 17.0)],
    ),
    Case(
        "hall-pieces",
        "walls drawn in pieces",
        "the 1 m offset hall, walls in 1 m pieces",
        pieces(HALL_1),
        [door(14.0, 12.0), door(15.0, 14.0), HALL_1_FLOOR],
    ),
    Case(
        "hall-jittered",
        "walls drawn in pieces",
        "the 1 m offset hall drawn by hand: 2 m pieces, joins 5 cm off the line",
        jittered(HALL_1),
        [door(14.0, 12.0), door(15.0, 14.0), HALL_1_FLOOR],
    ),
    Case(
        "side-rooms-jittered",
        "walls drawn in pieces",
        "a 1.0 m corridor with four 1.0 m doors into rooms below it, drawn by hand",
        jittered(SIDE_ROOMS),
        [SIDE_ROOMS_FLOOR] + [door(x, 11.4) for x in (8.0, 15.0, 22.0, 29.0)],
    ),
    Case(
        "hall-doors-end-narrow",
        "doors off a narrow hall",
        "a closed 1.6 m hall, 0.6 m doors 2 and 2.5 m from its end",
        HALL_END_06,
        [door(10.0, 12.0), door(10.5, 14.0), HALL_1_FLOOR],
    ),
    Case(
        "partition-overshoot",
        "doors off a narrow hall",
        "walls between rooms below a 1.6 m hall run 5 cm into it: no door",
        [((5.0, 10.0), (33.0, 10.0)), ((5.0, 12.0), (33.0, 12.0))]
        + [((x, 11.95), (x, 20.0)) for x in (15.0, 22.0)],
        [(5.0, 10.2, 33.0, 11.8)],
    ),
    Case(
        "room-wobbly-short",
        "walls drawn in pieces",
        "the 14 x 12 m room with four 1.0 m doors, drawn by hand in 1 m pieces 5 cm off the line",
        jittered(ROOM14, step=1.0),
        [door(16.0, 8.0), door(26.0, 14.0), door(19.0, 20.0), door(12.0, 17.0)],
    ),
    Case(
        "room-wobbly-shorter",
        "walls drawn in pieces",
        "as above, in 0.5 m pieces",
        jittered(ROOM14, step=0.5),
        [door(16.0, 8.0), door(26.0, 14.0), door(19.0, 20.0), door(12.0, 17.0)],
    ),
    Case(
        "corridor-half-metre",
        "corridors",
        "a 0.5 m corridor, 10 m long, between two rooms",
        two_rooms(0.5),
        [(14.0, 12.5, 24.0, 13.5)],
        markers=ROOMS_MARKERS,
    ),
    Case(
        "corridor-narrow",
        "corridors",
        "a 0.9 m corridor, 10 m long, between two rooms",
        two_rooms(0.9),
        [(14.0, 12.3, 24.0, 13.7)],
        markers=ROOMS_MARKERS,
    ),
    Case(
        "closet-shallow",
        "doors in series",
        "a box 1.6 m long and 1.0 m deep between two facing 1.0 m doors",
        closet(1.0),
        [door(20.0, 10.7), door(21.4, 10.7)],
    ),
    Case(
        "closet-dead-end",
        "doors in series",
        "a 1.0 m door into a box 1.6 m long and 1.0 m deep with no other way out",
        [((20.0, 9.7), (20.0, 10.0)), ((20.0, 11.4), (20.0, 11.7))]
        + [((20.0, 9.7), (21.4, 9.7)), ((21.4, 9.7), (21.4, 11.7)), ((21.4, 11.7), (20.0, 11.7))],
        [door(20.0, 10.7)],
    ),
    Case(
        "niche",
        "doors in series",
        "a niche 1.0 m wide and 0.4 m deep in a wall: nothing to pass through",
        niche(),
        [],
    ),
    Case(
        "crate-blocks-door",
        "things beside or behind a door",
        "a crate wider than a 1.0 m door, 0.4 m behind it: the seams beside it are shut",
        divider((10.7, 1.0)),
        [],
        covers=[rect(20.6, 9.9, 21.4, 11.5)],
    ),
    Case(
        "vestibule-crooked",
        "walls drawn in pieces",
        "the airlock drawn by hand in 1 m pieces: the sealed strips beside it get no markers",
        jittered(vestibule(9.0, 13.0, 11.5), step=1.0),
        [door(20.0, 10.7), door(22.0, 11.5), (20.2, 9.2, 21.8, 12.8)],
    ),
    Case(
        "closet-crooked",
        "walls drawn in pieces",
        "the 1.6 m closet drawn by hand in 1 m pieces",
        jittered(vestibule(10.0, 12.0, 11.3), step=1.0),
        [door(20.0, 10.7), door(22.0, 11.3)],
    ),
    Case(
        "closet-crooked-short",
        "walls drawn in pieces",
        "the 1.6 m closet drawn by hand in 0.5 m pieces",
        jittered(vestibule(10.0, 12.0, 11.3), step=0.5),
        [door(20.0, 10.7), door(22.0, 11.3)],
    ),
    # --- samples ------------------------------------------------------------------------------
    Case(
        "paper-sample",
        "samples",
        "the paper sketch: a low cover 1.7 m from the outer wall",
        [],
        [(60.0, 16.0, 63.0, 19.0)],
        sample="paper-sketch",
        confirmed=True,
    ),
    Case(
        "digital-sample",
        "samples",
        "the digital sketch",
        [],
        [],
        sample="digital-sketch",
        confirmed=True,
    ),
]


def dead_end_box(long: float, deep: float, doors: int) -> list[Wall]:
    """A box `long` m (clear) along the divider at x 20 and `deep` m behind it, entered by one
    1.0 m door in its middle or by two 0.3 m from its ends."""
    y0 = 10.7 - long / 2 - 0.2
    ys = [10.7] if doors == 1 else [y0 + 0.2 + 0.8, y0 + 0.2 + long - 0.8]
    x1 = 20.4 + deep
    return divider(*[(y, 1.0) for y in ys]) + [
        ((20.0, y0), (x1, y0)),
        ((x1, y0), (x1, y0 + long + 0.4)),
        ((x1, y0 + long + 0.4), (20.0, y0 + long + 0.4)),
    ]


for _long in (2.0, 2.5, 3.0, 3.6, 4.0):
    for _deep in (0.7, 1.0, 1.6):
        for _doors in (1, 2) if _long >= 3.0 else (1,):
            _y0 = 10.7 - _long / 2
            _ys = [10.7] if _doors == 1 else [_y0 + 0.8, _y0 + _long - 0.8]
            CASES.append(
                Case(
                    f"dead-end-box-{_long}x{_deep}-{_doors}",
                    "doors in series",
                    f"a box {_long} m long, {_deep} m deep, behind {_doors} 1.0 m door(s), no other"
                    " way out: the doors and a lane",
                    dead_end_box(_long, _deep, _doors),
                    [door(20.0, y) for y in _ys] + [(20.2, _y0, 20.2 + _deep, _y0 + _long)],
                )
            )
for _gap in (0.6, 1.2, 1.8):
    for _tip in (4.5, 5.0, 5.5):
        _start = 1.2 + _gap + 0.2
        _mid = 1.2 + _gap / 2
        CASES.append(
            Case(
                f"wall-tip-{_gap}-{_tip}",
                "walls in open ground",
                f"a wall {_gap} m off the outline, its tip {_tip} m past the gap's middle: walking"
                " round is more than 10 m only from about 4.9 m, whatever the gap's width",
                [((20.0, _start), (20.0, _mid + _tip - 0.2))],
                [door(20.0, _mid)] if _tip > 4.9 else [],
            )
        )


def crate_l(gap: float) -> list[list[Point]]:
    """Three 1 m crates in an L, `gap` m apart."""
    return [
        rect(15, 10, 16, 11),
        rect(16 + gap, 10, 17 + gap, 11),
        rect(15, 11 + gap, 16, 12 + gap),
    ]


def crate_block(
    n: int, gap: float = 0.8, skip: tuple[tuple[int, int], ...] = (), size: float = 1.0
) -> list:
    """An n x n block of `size` m crates `gap` m apart, less the crates at `skip` (column, row)."""
    s = size + gap
    return [
        rect(15 + s * i, 10 + s * j, 15 + size + s * i, 10 + size + s * j)
        for j in range(n)
        for i in range(n)
        if (i, j) not in skip
    ]


def slots(n: int, gap: float = 0.8, size: float = 1.0) -> list[Area]:
    """The slots on the left and top edge of an n x n block: where its markers fall."""
    s, c = size + gap, size
    left = [(15.0, 10 + c + s * k, 15 + c, 10 + s * (k + 1)) for k in range(n - 1)]
    top = [(15 + c + s * k, 10.0, 15 + s * (k + 1), 10 + c) for k in range(n - 1)]
    return left + top


def ring_markers(gap: float, size: float = 1.0) -> list[Area]:
    """Where the markers of a ring of crates (a 3 x 3 block without its middle) fall."""
    s, c = size + gap, size
    return [
        *slots(3, gap, size),
        (15 + c, 10 + c, 15 + s, 10 + s),  # between the top and left crates' corners
        (15 + c, 10 + 2 * s, 15 + s, 10 + 2 * s + c),
        (15 + 2 * s, 10 + c, 15 + 2 * s + c, 10 + s),
        # one of the two slots at the bottom-right corner, whichever the drawing's turn picks
        (
            (15 + c + s, 10 + 2 * s, 15 + 2 * s, 10 + 2 * s + c),
            (15 + 2 * s, 10 + c + s, 15 + 2 * s + c, 10 + 2 * s),
        ),
    ]


# two 12 m containers 1.5 m apart, and a wall with a 1.0 m door far off
CONTAINERS = [rect(8, 10, 20, 11), rect(8, 12.5, 20, 13.5)]
FAR_DOOR = [((30.0, 1.0), (30.0, 20.0)), ((30.0, 21.0), (30.0, 29.0))]
DEAD_END = [rect(10, 10, 20, 11), rect(10, 11.8, 20, 12.8), rect(20, 10, 21, 12.8)]


def corridor(length: float, seam: float, end: str = "open", piece: float = 1.0):
    """Two rows of crates 1.5 m apart, `seam` m between the crates of a row, and the far end
    open, closed by a crate, or with a crate 0.8 m off it; also where the rows end."""
    out, x = [], 5.0
    while x + piece <= 5 + length + 1e-9:
        out += [rect(x, 10, x + piece, 11), rect(x, 12.5, x + piece, 13.5)]
        x += piece + seam
    last = x - seam
    if end == "closed":
        out.append(rect(x, 10, x + 1, 13.5))
    if end == "cap":
        out.append(rect(last + 0.8, 10, last + 1.8, 13.5))
    return out, last


def crates_along(seam: float) -> list[list[Point]]:
    """A 12 m container facing a row of 1 m crates 1.5 m away, `seam` m between the crates."""
    out, x = [rect(5, 10, 17, 11)], 5.0
    while x + 1 <= 17 + 1e-9:
        out.append(rect(x, 12.5, x + 1, 13.5))
        x += 1 + seam
    return out


CASES += [
    Case(
        "crates-l",
        "covers in open ground",
        "three 1 m crates in an L, 0.8 m apart, free to walk round: a few covers, no marker",
        [],
        [],
        covers=crate_l(0.8),
        confirmed=True,
    ),
    *(
        Case(
            f"crates-l-{_gap}",
            "covers in open ground",
            f"the L of three 1 m crates, {_gap} m apart: no marker",
            [],
            [],
            covers=crate_l(_gap),
            confirmed=_gap < 1.1,
        )
        for _gap in (0.6, 1.0, 1.2, 1.5)
    ),
    Case(
        "crate-block-2x2",
        "covers in open ground",
        "a 2 x 2 block of 1 m crates 0.8 m apart (2.8 m across): walking round adds little",
        [],
        [],
        covers=crate_block(2),
    ),
    Case(
        "crate-block-3x3",
        "covers in open ground",
        "a 3 x 3 block of 1 m crates 0.8 m apart (4.6 m across): walking round adds little",
        [],
        [],
        covers=crate_block(3),
    ),
    Case(
        "crate-block-5x5",
        "covers in open ground",
        "a 5 x 5 block of 1 m crates 0.8 m apart (8.2 m across): walking round adds under 10 m",
        [],
        [],
        covers=crate_block(5),
    ),
    Case(
        "crate-block-6x6",
        "covers in open ground",
        "a 6 x 6 block of 1 m crates 0.8 m apart (10 m across): walking round adds 10 m, at most"
        " the limit, so no marker",
        [],
        [],
        covers=crate_block(6),
    ),
    Case(
        "crate-block-6x6-wide",
        "covers in open ground",
        "a 6 x 6 block of 1 m crates 1.2 m apart (12 m across): walking round adds about 12 m",
        [],
        slots(6, 1.2),
        covers=crate_block(6, 1.2),
    ),
    *(
        Case(
            f"crate-block-{_n}x{_n}-{_size}m",
            "covers in open ground",
            f"a {_n} x {_n} block of {_size} m crates 0.8 m apart: each slot between two crates is"
            " 2 m or longer, a lane, so the block is flagged as before",
            [],
            slots(_n, 0.8, _size),
            covers=crate_block(_n, 0.8, size=_size),
        )
        for _size in (2.0, 2.5, 3.0)
        for _n in (2, 3)
    ),
    Case(
        "crate-pair-2.5m",
        "covers in open ground",
        "two 2.5 m crates 0.8 m apart: the slot between them is a lane",
        [],
        [(17.5, 10.0, 18.3, 12.5)],
        covers=[rect(15, 10, 17.5, 12.5), rect(18.3, 10, 20.8, 12.5)],
    ),
    *(
        Case(
            _id,
            "covers in open ground",
            f"a ring of eight 1 m crates {_gap} m apart round {1 + 2 * _gap:.1f} m of floor: the"
            " floor inside is real, so the ways in are flagged as before",
            [],
            ring_markers(_gap),
            covers=crate_block(3, _gap, skip=((1, 1),)),
        )
        for _id, _gap in (("crate-ring", 0.8), ("crate-ring-2m", 0.5))
    ),
    Case(
        "crate-ring-small-2m",
        "covers in open ground",
        "a ring of eight 0.6 m crates 0.7 m apart round 2.0 m of floor: the floor inside is real",
        [],
        ring_markers(0.7, 0.6),
        covers=crate_block(3, 0.7, skip=((1, 1),), size=0.6),
    ),
    Case(
        "crate-ring-small",
        "covers in open ground",
        "a ring of eight 0.5 m crates 0.6 m apart round 1.7 m of floor: under 2 m, so a small"
        " block with no marker",
        [],
        [],
        covers=crate_block(3, 0.6, skip=((1, 1),), size=0.5),
    ),
    Case(
        "containers-open",
        "covers in open ground",
        "two 12 m containers 1.5 m apart, open at both ends: the lane between them",
        [],
        [(8.0, 11.0, 20.0, 12.5)],
        covers=CONTAINERS,
    ),
    Case(
        "containers-capped",
        "covers in open ground",
        "the two containers with a crate 0.8 m off the far end: closing a lane's end keeps its"
        " marker, and the slots by the crate are a door",
        [],
        [(8.0, 11.0, 20.0, 12.5), (20.0, 10.0, 20.8, 13.5)],
        covers=[*CONTAINERS, rect(20.8, 10, 21.8, 13.5)],
    ),
    Case(
        "containers-capped-15m",
        "covers in open ground",
        "as above with 15 m containers",
        [],
        [(5.0, 11.0, 20.0, 12.5), (20.0, 10.0, 20.8, 13.5)],
        covers=[rect(5, 10, 20, 11), rect(5, 12.5, 20, 13.5), rect(20.8, 10, 21.8, 13.5)],
    ),
    Case(
        "containers-1m-capped",
        "covers in open ground",
        "12 m containers 1.0 m apart with a crate 0.6 m off the far end",
        [],
        [(8.0, 11.0, 20.0, 12.0), (20.0, 10.0, 20.6, 13.0)],
        covers=[rect(8, 10, 20, 11), rect(8, 12, 20, 13), rect(20.6, 10, 21.6, 13)],
    ),
    Case(
        "containers-plugged",
        "covers in open ground",
        "the two containers with a crate in each mouth: four 0.5 m slots, each its own door",
        [],
        [door(7.8, 11.2), door(7.8, 12.5), door(20.2, 11.2), door(20.2, 12.5)],
        covers=[*CONTAINERS, rect(7.0, 11.5, 7.5, 12.5), rect(20.5, 11.5, 21.0, 12.5)],
    ),
    Case(
        "dead-end-alley",
        "covers in open ground",
        "a 10 m alley 0.8 m wide between covers, closed at one end: a lane",
        [],
        [(10.0, 11.0, 20.0, 11.8)],
        covers=DEAD_END,
    ),
    Case(
        "dead-end-alley-far-door",
        "covers in open ground",
        "the same alley with a 1.0 m door 10 m away: the door is added, the alley stays",
        FAR_DOOR,
        [(10.0, 11.0, 20.0, 11.8), door(30.0, 20.5)],
        covers=DEAD_END,
    ),
    *(
        Case(
            f"corridor-{_len}m-seam{_seam}-{_end}",
            "covers in open ground",
            f"a {_len} m corridor 1.5 m wide between rows of 1 m crates {_seam} m apart, its far"
            f" end {_end}: the rows close up into two sides, one lane"
            + (", and a door by the crate off its end" if _end == "cap" else ""),
            [],
            [(5.0, 11.0, corridor(_len, _seam)[1], 12.5)]
            + (
                [(corridor(_len, _seam)[1], 10.0, corridor(_len, _seam)[1] + 0.8, 13.5)]
                if _end == "cap"
                else []
            ),
            covers=corridor(_len, _seam, _end)[0],
        )
        for _len in (4, 12)
        for _seam in (0.0, 0.3)
        for _end in ("open", "closed", "cap")
    ),
    Case(
        "corridor-1.5m-pieces",
        "covers in open ground",
        "a 12 m corridor between two rows of touching 1.5 m crates: one lane",
        [],
        [(5.0, 11.0, 17.0, 12.5)],
        covers=corridor(12, 0.0, piece=1.5)[0],
    ),
    *(
        Case(
            f"container-facing-crates-seam{_seam}",
            "covers in open ground",
            f"a 12 m container facing a row of 1 m crates {_seam} m apart: one lane",
            [],
            [(5.0, 11.0, 17.0, 12.5)],
            covers=crates_along(_seam),
        )
        for _seam in (0.0, 0.3)
    ),
]


for _deg in (15, 30, 45, 60, 75):
    CASES += [
        Case(
            f"two-crates-turned-{_deg}",
            "covers in open ground",
            f"the two crates 1 m apart, turned {_deg} degrees",
            [],
            [],
            covers=[turn(rect(10, 10, 12, 12), _deg), turn(rect(13, 10, 15, 12), _deg)],
        ),
        Case(
            f"crate-row-turned-{_deg}",
            "covers in open ground",
            f"the row of seven crates turned {_deg} degrees: still the inner four gaps",
            [],
            [around(turn(rect(12 + 3 * i, 14, 13 + 3 * i, 16), _deg)) for i in range(1, 5)],
            covers=[turn(rect(10 + 3 * i, 14, 12 + 3 * i, 16), _deg) for i in range(7)],
        ),
        Case(
            f"crates-l-turned-{_deg}",
            "covers in open ground",
            f"the L of three crates 0.8 m apart turned {_deg} degrees: no marker",
            [],
            [],
            covers=[turn(c, _deg) for c in crate_l(0.8)],
        ),
    ]
for _shift in (-1.25, -1.0, -0.75, 0.75, 1.0, 1.25):
    CASES.append(
        Case(
            f"baffle-long-moved-{_shift}",
            "things beside or behind a door",
            f"the 2.5 m wall 1.2 m behind a 1.0 m door, moved {_shift} m along: a lane of its own",
            divider((10.7, 1.0)) + [((21.6, 9.5 + _shift), (21.6, 12.0 + _shift))],
            [door(20.0, 10.7), (20.2, 9.5 + _shift, 21.4, 12.0 + _shift)],
        )
    )
for _off in (0.5, 1.0, 1.5, 2.0, 2.5):
    _top = [((10.0, 10.0), (17.6 - _off, 10.0)), ((19.0 - _off, 10.0), (19.0, 10.0))]
    _right = [((20.0, 11.0), (20.0, 12.0 + _off)), ((20.0, 13.4 + _off), (20.0, 20.0))]
    _rest = [((10.0, 10.0), (10.0, 20.0)), ((10.0, 20.0), (20.0, 20.0))]
    CASES += [
        Case(
            f"open-corner-door-top-{_off}",
            "doors by a corner",
            f"the open corner with a 1.0 m door in the top wall {_off} m from the wall's end",
            _top + [((20.0, 11.0), (20.0, 20.0))] + _rest,
            [door(18.3 - _off, 10.0), door(19.5, 10.5)],
        ),
        Case(
            f"open-corner-door-right-{_off}",
            "doors by a corner",
            f"the open corner with a 1.0 m door in the right wall {_off} m from the wall's end",
            [((10.0, 10.0), (19.0, 10.0))] + _right + _rest,
            [door(20.0, 12.7 + _off), door(19.5, 10.5)],
        ),
    ]


def funnel() -> list[Wall]:
    """The closet drawn by hand in 1 m pieces, its dividers' lower pieces turning 60 degrees out
    at y 27 to reach the outline."""
    walls = []
    for x, out in ((20.0, -1.0), (22.0, 1.0)):
        for p, q in divider((10.7 if x == 20.0 else 11.3, 1.0), x=x):
            walls += jittered([(p, q if q[1] < 29.0 else (x, 27.0))], step=1.0)
        walls.append(((x, 27.0), (x + out * 2.0 * math.tan(math.radians(60)), 29.0)))
    return walls + [((20.0, 10.0), (22.0, 10.0)), ((20.0, 12.0), (22.0, 12.0))]


def bent(deg: float) -> list[Wall]:
    """A wall along y 10 bending `deg` degrees for 3 m at x 13, a 1.0 m door below the bend."""
    a = math.radians(deg)
    end = (13.0 + 3 * math.cos(a), 10.0 + 3 * math.sin(a))
    return [((1.0, 10.0), (13.0, 10.0)), ((13.0, 10.0), end), ((13.0, 11.4), (13.0, 29.0))]


CASES += [
    Case(
        "crooked-wall-door",
        "walls drawn in pieces",
        "a wall across the map drawn by hand in 1 m pieces, with a 1.0 m door",
        jittered(divider((10.7, 1.0)), step=1.0),
        [door(20.0, 10.7)],
    ),
    Case(
        "crooked-12cm",
        "walls drawn in pieces",
        "the closet drawn 12 cm off its lines: its joins are shallow bends beside sealed floor",
        jittered(vestibule(10.0, 12.0, 11.3), step=1.0, amp=0.12),
        [door(20.0, 10.7), door(22.0, 11.3)],
        confirmed=True,
    ),
    Case(
        "crooked-into-turn",
        "walls drawn in pieces",
        "the crooked closet whose dividers turn 60 degrees near the outline: the turn ends the"
        " straightened wall, so the strips stay clean down to the turn",
        funnel(),
        [door(20.0, 10.7), door(22.0, 11.3), door(21.0, 27.0), door(20.0, 28.0), door(22.0, 28.0)],
    ),
    Case(
        "jog",
        "walls drawn in pieces",
        "a wall with a 6 cm square jog and a 1.0 m door: the jog stays",
        [((20.0, 1.0), (20.0, 15.0)), ((20.0, 15.0), (20.06, 15.0)), ((20.06, 15.0), (20.06, 20.0))]
        + [((20.06, 21.4), (20.06, 29.0))],
        [door(20.06, 20.7)],
    ),
    Case(
        "bend-30",
        "walls drawn in pieces",
        "two 3 m pieces meeting at 30 degrees stay two walls: the door at the bend keeps its width",
        bent(30),
        [door(13.0, 10.7)],
        width=1.0,
    ),
    Case(
        "bend-44",
        "walls drawn in pieces",
        "as above at 44 degrees",
        bent(44),
        [door(13.0, 10.7)],
        width=1.0,
    ),
    Case(
        "short-walls-behind-door",
        "things beside or behind a door",
        "two 1 m walls 1.2 m behind a 1.0 m door, 2 m apart: the door and the opening between them,"
        " no lane",
        divider((10.7, 1.0)) + [((21.6, 10.2), (21.6, 11.2)), ((21.6, 13.2), (21.6, 14.2))],
        [door(20.0, 10.7), door(21.6, 12.2)],
    ),
]


# --- shallow bends beside sealed floor -------------------------------------------------------

CLOSET_DOORS = [door(20.0, 10.7), door(22.0, 11.3)]
AIRLOCK = [door(20.0, 10.7), door(22.0, 11.5), (20.2, 9.2, 21.8, 12.8)]


def kinked(wall: Wall, *knees: tuple[float, float]) -> list[Wall]:
    """The wall bent at knees given as (distance along it, offset towards (-dy, dx))."""
    (x0, y0), (x1, y1) = wall
    length = math.dist(wall[0], wall[1])
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    pts = [(x0 + ux * d - uy * o, y0 + uy * d + ux * o) for d, o in knees]
    return list(itertools.pairwise([wall[0], *pts, wall[1]]))


def bent_closet(knees, hand=False, stub=0.0, base=(10.0, 12.0, 11.3)) -> list[Wall]:
    """The closet whose left divider's lower piece (x 20, y 11.4 to 29) bends at knees given as
    (metres below y 11.4, metres away from the strip); `stub` adds a wall that long from the first
    knee along x (into the strip when positive)."""
    walls = vestibule(*base)
    out = walls[:1] + kinked(walls[1], *knees) + walls[2:]
    if hand:
        out = jittered(out, step=1.0)
    if stub:
        d, o = knees[0]
        out.append(((20.0 - o, 11.4 + d), (20.0 - o + stub, 11.4 + d)))
    return out


def turned_out(deg: float, at_y: float, both: bool) -> list[Wall]:
    """The closet whose left divider (both: both dividers) turns `deg` degrees out of the strip
    at `at_y` and runs on to the outline."""
    out = []
    for p, q in vestibule(10.0, 12.0, 11.3):
        x = p[0]
        if q[1] == 29.0 and x == q[0] and (both or x == 20.0):
            side = -1.0 if x == 20.0 else 1.0
            reach = (29.0 - at_y) * math.tan(math.radians(deg))
            out += [(p, (x, at_y)), ((x, at_y), (x + side * reach, 29.0))]
        else:
            out.append((p, q))
    return out


def bent_corridor(clear: float, off: float) -> list[Wall]:
    """`two_rooms` whose corridor's lower wall bends `off` m down (up when negative) at x 19."""
    walls = two_rooms(clear)
    return walls[:-1] + kinked(walls[-1], (5.0, off))


def round_tower() -> list[Wall]:
    """A tower of 16 wall pieces, radius 3 m at (20, 15), 1.5 m clear of a wall across the map."""
    ring = [
        (20.0 + 3.0 * math.cos(k * math.pi / 8), 15.0 + 3.0 * math.sin(k * math.pi / 8))
        for k in range(16)
    ]
    return list(itertools.pairwise([*ring, ring[0]])) + [((24.9, 1.0), (24.9, 29.0))]


for _off in (0.1, 0.15, 0.2, 0.3, 0.5):
    for _sign, _way in ((1, "away"), (-1, "into")):
        CASES.append(
            Case(
                f"bend-sealed-{_off * 100:.0f}cm-{_way}",
                "shallow bends",
                f"the closet's divider bent {_off * 100:.0f} cm {_way} (the sealed strip below it)"
                " 8 m down: no marker",
                bent_closet([(8.0, _sign * _off)]),
                CLOSET_DOORS,
                confirmed=True,
            )
        )
for _off in (0.15, -0.15):
    _way = "away" if _off > 0 else "into"
    CASES += [
        Case(
            f"bend-sealed-airlock-{_way}",
            "shallow bends",
            f"the airlock's divider bent 15 cm {_way} the sealed strip: the airlock's lane only",
            bent_closet([(8.0, _off)], base=(9.0, 13.0, 11.5)),
            AIRLOCK,
            confirmed=True,
        ),
        Case(
            f"bend-sealed-near-door-{_way}",
            "shallow bends",
            f"a 15 cm bend {_way} the strip 1 m below the door's jamb: no marker",
            bent_closet([(1.0, _off)]),
            CLOSET_DOORS,
            confirmed=True,
        ),
        Case(
            f"bend-sealed-by-door-{_way}",
            "shallow bends",
            f"a 15 cm bend {_way} the strip 0.5 m below the door's jamb: no marker",
            bent_closet([(0.5, _off)]),
            CLOSET_DOORS,
            confirmed=True,
        ),
        Case(
            f"bend-sealed-wall-out-{_way}",
            "shallow bends",
            f"a 15 cm bend {_way} the strip with a 1 m wall from the knee out into the room:"
            " the strip still sees one bent wall",
            bent_closet([(8.0, _off)], stub=-1.0),
            CLOSET_DOORS,
            confirmed=True,
        ),
    ]
for _off in (0.1, 0.15, 0.2, -0.1, -0.15, -0.2):
    _way = f"{abs(_off) * 100:.0f}cm-{'away' if _off > 0 else 'into'}"
    CASES += [
        Case(
            f"bend-sealed-hand-{_way}",
            "shallow bends",
            f"the closet drawn by hand in 1 m pieces, its divider bent ({_way}): no marker",
            bent_closet([(8.0, _off)], hand=True),
            CLOSET_DOORS,
            confirmed=True,
        ),
        Case(
            f"bend-sealed-hand-airlock-{_way}",
            "shallow bends",
            f"the airlock drawn by hand in 1 m pieces, its divider bent ({_way}): the lane only",
            bent_closet([(8.0, _off)], hand=True, base=(9.0, 13.0, 11.5)),
            AIRLOCK,
            confirmed=True,
        ),
    ]
for _deg in (10, 30, 40, 44):
    CASES += [
        Case(
            f"bend-sealed-turn-{_deg}",
            "shallow bends",
            f"the closet's left divider turns {_deg} degrees out at y 19.4: a bend, no marker",
            turned_out(_deg, 19.4, both=False),
            CLOSET_DOORS,
            confirmed=True,
        ),
        Case(
            f"bend-sealed-funnel-{_deg}",
            "shallow bends",
            f"both dividers turn {_deg} degrees out at y 27 to the outline: bends, no marker",
            turned_out(_deg, 27.0, both=True),
            CLOSET_DOORS,
            confirmed=_deg != 30,
        ),
    ]
for _deg in (46, 60):
    CASES += [
        Case(
            f"corner-sealed-turn-{_deg}",
            "shallow bends",
            f"the closet's left divider turns {_deg} degrees out at y 19.4: a corner, measured",
            turned_out(_deg, 19.4, both=False),
            [*CLOSET_DOORS, door(21.0, 19.4)],
            confirmed=True,
        ),
        Case(
            f"corner-sealed-funnel-{_deg}",
            "shallow bends",
            f"both dividers turn {_deg} degrees out at y 27: corners, measured",
            turned_out(_deg, 27.0, both=True),
            [*CLOSET_DOORS, door(21.0, 27.0), door(20.0, 28.0), door(22.0, 28.0)],
            confirmed=True,
        ),
    ]
for _clear, _off, _at, _width in (  # no width where it lies on a rounding edge (1.45, 0.85)
    (1.6, 0.15, (14.0, 13.0), 1.6),
    (1.6, -0.15, (19.0, 12.9), None),
    (1.6, -0.5, (19.0, 12.8), 1.1),
    (1.0, 0.15, (14.0, 13.0), 1.0),
    (1.0, -0.15, (19.0, 12.9), None),
    (1.0, -0.5, (19.0, 12.8), 0.5),
):
    _way = f"{abs(_off) * 100:.0f}cm-{'away' if _off > 0 else 'into'}"
    CASES.append(
        Case(
            f"bend-walked-corridor-{_clear}-{_way}",
            "shallow bends",
            f"the {_clear} m corridor between two rooms, its lower wall bent ({_way}): one lane,"
            " marked at the knee when the bend narrows it",
            bent_corridor(_clear, _off),
            [door(*_at)],
            markers=ROOMS_MARKERS,
            confirmed=True,
            width=_width,
        )
    )
CASES += [
    Case(
        "bend-sealed-near-end",
        "shallow bends",
        "a 15 cm bend away from the strip 1 m before the outline: no marker",
        bent_closet([(16.6, 0.15)]),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-hand-near-end",
        "shallow bends",
        "the same drawn by hand in 1 m pieces: no marker",
        bent_closet([(16.6, 0.15)], hand=True),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-hand-near-door",
        "shallow bends",
        "a 15 cm bend 1 m below the door's jamb, drawn by hand in 1 m pieces: no marker",
        bent_closet([(1.0, 0.15)], hand=True),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-hand-wall-out",
        "shallow bends",
        "a 15 cm bend with a 1 m wall out into the room, drawn by hand in 1 m pieces: no marker",
        bent_closet([(8.0, 0.15)], hand=True, stub=-1.0),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-wall-out-5mm",
        "shallow bends",
        "a 15 cm bend with a 1 m wall out into the room drawn 5 mm short of the knee: still joined",
        bent_closet([(8.0, 0.15)]) + [((19.845, 19.4), (18.85, 19.4))],
        CLOSET_DOORS,
    ),
    Case(
        "bend-behind-seam",
        "shallow bends",
        "a 15 cm bend into the strip below the closet, whose bottom wall leaves a 0.4 m gap: a"
        " closed seam, so nobody reaches the strip and the knee is no passage",
        bent_closet([(8.0, -0.15)])[:-1]
        + [((20.0, 12.0), (20.6, 12.0)), ((21.4, 12.0), (22.0, 12.0))],
        CLOSET_DOORS,
    ),
    Case(
        "bend-sealed-wall-in",
        "shallow bends",
        "a 15 cm bend with a 0.5 m wall from the knee into the strip: that wall's end is measured",
        bent_closet([(8.0, 0.15)], stub=0.5),
        [*CLOSET_DOORS, door(21.2, 19.4)],
        confirmed=True,
    ),
    Case(
        "straight-sealed-wall-in",
        "shallow bends",
        "the straight closet with a 0.5 m wall into the strip at y 19.4: its end is measured",
        vestibule(10.0, 12.0, 11.3) + [((20.0, 19.4), (20.5, 19.4))],
        [*CLOSET_DOORS, door(21.2, 19.4)],
        confirmed=True,
    ),
    Case(
        "bend-sealed-out-and-back",
        "shallow bends",
        "two 15 cm bends, out and back: no marker",
        bent_closet([(6.0, 0.15), (12.0, -0.15)]),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-hand-out-and-back",
        "shallow bends",
        "the same drawn by hand in 1 m pieces: no marker",
        bent_closet([(6.0, 0.15), (12.0, -0.15)], hand=True),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-dent-away",
        "shallow bends",
        "a 15 cm dent away from the strip (two bends): no marker",
        bent_closet([(6.0, 0.15), (12.0, 0.15)]),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-dent-into",
        "shallow bends",
        "a 15 cm dent into the strip (two bends): no marker",
        bent_closet([(6.0, -0.15), (12.0, -0.15)]),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-sealed-dent-30cm-into",
        "shallow bends",
        "a 30 cm dent into the strip (two bends): no marker",
        bent_closet([(6.0, -0.3), (12.0, -0.3)]),
        CLOSET_DOORS,
        confirmed=True,
    ),
    Case(
        "bend-walked-pinch",
        "shallow bends",
        "a 2.4 m hall in open ground whose lower wall bends 0.6 m in at x 20: a 1.8 m pinch",
        [((5.0, 10.0), (35.0, 10.0)), *kinked(((5.0, 12.8), (35.0, 12.8)), (15.0, -0.6))],
        [door(20.0, 11.1)],
        confirmed=True,
        width=1.8,
    ),
    Case(
        "bend-walked-pinch-behind-door",
        "shallow bends",
        "the pinched hall inside a room whose only way in is a 0.5 m door: still walked floor",
        cut((4.0, 6.0), (36.0, 6.0), (16.0, 0.5))
        + box(4.0, 6.0, 36.0, 22.0)[1:]
        + [((8.0, 10.0), (32.0, 10.0)), *kinked(((8.0, 12.8), (32.0, 12.8)), (12.0, -0.6))],
        [door(20.0, 6.0), door(20.0, 11.1)],
    ),
    Case(
        "bend-walked-round-tower",
        "shallow bends",
        "a round tower of 16 wall pieces 1.5 m clear of a wall across the map: the alley",
        round_tower(),
        [door(23.9, 15.0)],
        confirmed=True,
    ),
]

# A wall across the map drawn as side-by-side strokes, 1.6 m short of the top wall: its gaps lie
# in a row, whose shut lines cover each other's floor once the row is 0.5 m or wider.
for _n, _step in [(10, 0.05), (20, 0.1), (146, 0.02), (4, 0.15), (8, 0.12), (20, 0.15)]:
    _right = 20.0 + (_n - 1) * _step
    CASES.append(
        Case(
            f"strokes-{_n}x{_step}",
            "walls drawn as strokes",
            f"a wall across the map drawn as {_n} strokes {_step} m apart, 1.6 m short of the"
            " top wall: one way between the spawns",
            [((20.0 + k * _step, 29.0), (20.0 + k * _step, 3.0)) for k in range(_n)],
            [(19.7, 1.1, _right + 0.3, 2.9)],
        )
    )
CASES.append(
    Case(
        "strokes-20x0.1-plugged",
        "walls drawn as strokes",
        "the 20-stroke wall with a cover across the opening 0.3 m past its end: the row's far"
        " side is a crack, as beside one stroke",
        [((20.0 + k * 0.1, 29.0), (20.0 + k * 0.1, 3.0)) for k in range(20)],
        [],
        covers=[rect(22.4, 1.2, 23.2, 2.9)],
    )
)
CASES.append(
    Case(
        "strokes-20x0.1-cover-1.0",
        "walls drawn as strokes",
        "the 20-stroke wall with a cover 1.0 m past its end: the opening and the slot behind it are"
        " one door, as beside one stroke",
        [((20.0 + k * 0.1, 29.0), (20.0 + k * 0.1, 3.0)) for k in range(20)],
        [(19.7, 1.1, 23.2, 3.2)],
        covers=[rect(23.1, 1.2, 23.9, 2.9)],
    )
)
# Side-by-side gaps that are separate openings stay apart: not the same obstacles at both ends.
_GAP_WALL = [((20.0, 1.0), (20.0, 12.0)), ((20.0, 18.0), (20.0, 29.0))]
CASES += [
    Case(
        "row-guard-three-crates",
        "walls drawn as strokes",
        "three crates in a wall's 6 m opening: four doors, each its own",
        _GAP_WALL,
        [door(20.0, 17.4), door(19.6, 14.4), door(19.6, 15.9), door(20.0, 12.7)],
        covers=[
            rect(19.6, 13.2, 20.4, 13.9),
            rect(19.6, 14.9, 20.4, 15.4),
            rect(19.6, 16.4, 20.4, 16.9),
        ],
    ),
    Case(
        "row-guard-double-door-post",
        "walls drawn as strokes",
        "a double door either side of a 0.3 m post: two doors",
        [((20.0, 1.0), (20.0, 14.0)), ((20.0, 16.5), (20.0, 29.0))],
        [door(20.0, 14.6), door(20.0, 15.9)],
        covers=[rect(19.85, 15.1, 20.15, 15.4)],
    ),
    Case(
        "row-guard-two-corridors",
        "walls drawn as strokes",
        "two corridors through a thick wall band, a 0.3 m cover between them: two passages",
        [
            ((1.0, 12.0), (19.0, 12.0)),
            ((1.0, 16.0), (19.0, 16.0)),
            ((19.0, 12.0), (19.0, 16.0)),
            ((21.9, 12.0), (39.0, 12.0)),
            ((21.9, 16.0), (39.0, 16.0)),
            ((21.9, 12.0), (21.9, 16.0)),
        ],
        [(19.0, 11.0, 20.3, 17.0), (20.4, 11.0, 21.9, 17.0)],
        covers=[rect(20.2, 11.8, 20.5, 16.2)],
    ),
    Case(
        "row-guard-v",
        "walls drawn as strokes",
        "gaps from one wall end to two touching crates fan out in a V: no row, two doors",
        _GAP_WALL[:1] + [((20.0, 16.0), (20.0, 29.0))],
        [door(20.0, 12.8), door(20.0, 15.2)],
        covers=[rect(19.0, 13.4, 20.0, 14.4), rect(20.0, 13.6, 21.0, 14.6)],
    ),
    Case(
        "row-guard-turned-20",
        "walls drawn as strokes",
        "two strokes 0.1 m apart at their foot, 20 degrees apart: one door, as one stroke",
        [((20.0, 29.0), (20.0, 3.0)), ((29.46, 29.0), (20.1, 3.0))],
        [(19.7, 1.1, 20.4, 2.9)],
    ),
]
# The same strokes as a wall 1.5 or 3 m long: walking round its far end adds 5.9 or 8.9 m, under
# 10 m, so no stroke count gives a marker, as one stroke gives none.
for _n, _step, _long in [(1, 0.0, 3.0), (146, 0.02, 3.0), (12, 0.15, 3.0), (60, 0.1, 1.5)]:
    CASES.append(
        Case(
            f"strokes-walk-round-{_n}x{_step}",
            "walls drawn as strokes",
            f"a {_long} m wall drawn as {_n} strokes {_step} m apart, 1.6 m short of the top wall:"
            " the way round its far end is short",
            [((20.0 + k * _step, 3.0 + _long), (20.0 + k * _step, 3.0)) for k in range(_n)],
            [],
        )
    )


# --- two obstacles that touch or close to a seam, with a slit elsewhere -------------------------

U_COVER = [(16, 10), (17, 10), (17, 13), (20, 13), (20, 10), (21, 10), (21, 14), (16, 14)]
U_PIECES = [rect(16, 10, 17, 13), rect(16, 13, 21, 14), rect(20, 10, 21, 13)]
SLITS = [door(17.5, 11.0), door(19.5, 11.0)]
FACE_WALL: Wall = ((10.0, 15.0), (30.0, 15.0))  # its face at y 14.8
BRACKET = [(14, 10), (22, 10), (22, 14.8), (21, 14.8), (21, 11), (15, 11), (15, 13.8), (14, 13.8)]
BRACKET_DOOR = (13.9, 13.7, 15.1, 14.9)
TILTED = [(18.2852, 10.5949), (20.1037, 10.9635), (19.7012, 12.9491), (17.8827, 12.5805)]
TILTED_U = [(15.25, 10), (16.25, 10), (16.25, 12.9491), (20.45, 12.9491), (20.45, 10), (21.45, 10)]
TILTED_U += [(21.45, 13.9491), (15.25, 13.9491)]
COMB = [(14, 10), (26, 10), (26, 14.8), (25, 14.8), (25, 11), (20.5, 11), (20.5, 13.8)]
COMB += [(19.5, 13.8), (19.5, 11), (15, 11), (15, 13.8), (14, 13.8)]
COMB_PIECES = [
    [(14, 10), (19.5, 10), (19.5, 11), (15, 11), (15, 13.8), (14, 13.8)],
    rect(19.5, 10, 20.5, 13.8),
    [(20.5, 10), (26, 10), (26, 14.8), (25, 14.8), (25, 11), (20.5, 11)],
]
HOOK = [(11, 18), (16.2, 18), (16.2, 22), (15.2, 22), (15.2, 19), (11, 19)]
HOOK_SLOT = (10.9, 18.9, 15.3, 19.9)


def triangle(tip_y: float) -> list[Point]:
    return [(18, 11), (19, 11), (18.5, tip_y)]


def leaning(deg: float) -> list[Point]:
    """A 3 x 1 m crate with its bottom right corner on FACE_WALL's face, turned `deg` up off it."""
    return turn(rect(17, 13.8, 20, 14.8), -deg, (20, 14.8))


def lowered(points: list[Point], d: float, right_of: float = -1.0) -> list[Point]:
    """Points on y 14.8 (right of `right_of`) moved up by `d`."""
    return [(x, y - d if y > 14.79 and x > right_of else y) for x, y in points]


CASES += [
    Case(
        "touch-u-triangle",
        "touching",
        "a U-shaped cover with a triangle whose tip touches its floor: a 1.0 m slit each side",
        [],
        SLITS,
        covers=[U_COVER, triangle(13.0)],
    ),
    Case(
        "touch-u-triangle-1mm",
        "touching",
        "the same with the tip 1 mm off the floor: a seam, read like the touch",
        [],
        SLITS,
        covers=[U_COVER, triangle(12.999)],
    ),
    Case(
        "touch-u-triangle-seam",
        "touching",
        "the same with the tip 0.3 m off the floor",
        [],
        SLITS,
        covers=[U_COVER, triangle(12.7)],
    ),
    Case(
        "touch-u-triangle-0.8",
        "touching",
        "the tip 0.8 m off the floor: open at its narrowest, one gap for the pair, as before",
        [],
        [],
        covers=[U_COVER, triangle(12.2)],
    ),
    Case(
        "touch-u-triangle-pieces",
        "touching",
        "the U drawn in three pieces, the tip on the floor piece",
        [],
        SLITS,
        covers=[*U_PIECES, triangle(13.0)],
    ),
    Case(
        "touch-u-crate",
        "touching",
        "the U with a 1 x 2 m crate standing on its floor: two dead-end slots",
        [],
        SLITS,
        covers=[U_COVER, rect(18, 11, 19, 13)],
    ),
    Case(
        "touch-u-crate-1mm",
        "touching",
        "the crate 1 mm off the floor",
        [],
        SLITS,
        covers=[U_COVER, rect(18, 11, 19, 12.999)],
    ),
    Case(
        "touch-u-crate-turned",
        "touching",
        "the crate turned 5 degrees on one corner: the left slot is narrowest by the floor, a nook",
        [],
        [(19.0, 10.5, 20.1, 11.4)],
        covers=[U_COVER, turn(rect(18, 11, 19, 13), 5, (19, 13))],
    ),
    Case(
        "touch-wedge-10",
        "touching",
        "a 3 m crate leaning on a wall at 10 degrees: a wedge into the touch, no slit",
        [FACE_WALL],
        [],
        covers=[leaning(10)],
    ),
    Case(
        "touch-wedge-20",
        "touching",
        "the same at 20 degrees",
        [FACE_WALL],
        [],
        covers=[leaning(20)],
    ),
    Case(
        "touch-wedge-1mm",
        "touching",
        "the 10 degree crate 1 mm off the wall",
        [FACE_WALL],
        [],
        covers=[[(x, y - 0.001) for x, y in leaning(10)]],
    ),
    Case(
        "touch-bracket-room",
        "touching",
        "a bracket on a wall, one arm touching it, the other 1.0 m short: a room's only door",
        [FACE_WALL],
        [BRACKET_DOOR],
        covers=[BRACKET],
    ),
    Case(
        "touch-bracket-room-1mm",
        "touching",
        "the touching arm 1 mm off the wall",
        [FACE_WALL],
        [BRACKET_DOOR],
        covers=[lowered(BRACKET, 0.001, 20.5)],
    ),
    Case(
        "touch-bracket-room-pieces",
        "touching",
        "the touching arm drawn as its own cover",
        [FACE_WALL],
        [BRACKET_DOOR],
        covers=[
            [(14, 10), (21, 10), (21, 11), (15, 11), (15, 13.8), (14, 13.8)],
            rect(21, 10, 22, 14.8),
        ],
    ),
    Case(
        "touch-tilted-crate",
        "touching",
        "a crate standing tilted on one corner in a U: its 1.6 m slot by the floor leads only into"
        " the strip under the crate's lower corner, 0.37 m off the floor and shut there: a nook",
        [],
        [],
        covers=[TILTED_U, TILTED],
    ),
    Case(
        "touch-comb",
        "touching",
        "a comb on a wall: the right leg touches it, the left and middle legs stop 1.0 m short",
        [FACE_WALL],
        [BRACKET_DOOR, (19.4, 13.7, 20.6, 14.9)],
        covers=[COMB],
    ),
    Case(
        "touch-comb-pieces",
        "touching",
        "the comb drawn as three pieces: two doors in a row",
        [FACE_WALL],
        [BRACKET_DOOR, (19.4, 13.7, 20.6, 14.9)],
        covers=COMB_PIECES,
    ),
    Case(
        "touch-wall-end-hook",
        "touching",
        "a wall's end on a hook whose arm runs back along it 0.8 m off: a dead-end slot",
        [((5.0, 20.0), (15.0, 20.0))],
        [HOOK_SLOT],
        covers=[HOOK],
    ),
    Case(
        "touch-wall-end-hook-1mm",
        "touching",
        "the wall 1 mm short of the hook",
        [((5.0, 20.0), (14.999, 20.0))],
        [HOOK_SLOT],
        covers=[HOOK],
    ),
    Case(
        "touch-wall-end-hook-pieces",
        "touching",
        "the hook's arm drawn as its own cover",
        [((5.0, 20.0), (15.0, 20.0))],
        [HOOK_SLOT],
        covers=[rect(11, 18, 15.2, 19), rect(15.2, 18, 16.2, 22)],
    ),
    Case(
        "touch-crate-at-wall-end",
        "touching",
        "a crate at a wall's end, and two crates touching at a corner and along a face: no slit",
        [((5.0, 20.0), (15.0, 20.0))],
        [],
        covers=[
            rect(15.2, 19, 16.2, 21),
            rect(25, 15, 26, 16),
            rect(26, 16, 27, 17),
            rect(30, 15, 31, 16),
            rect(31, 15.5, 32, 16.5),
        ],
    ),
]


# --- floor nobody reaches --------------------------------------------------------------------

POCKET_FACE = 1.2  # the outline's top wall face: a U standing on it shuts in a 3 x 1 m pocket


def pocket_u(left: float = 0.0, right: float = 0.0, vertex: bool = True) -> list[Point]:
    """A U-shaped cover x 16-21 on the top wall's face, its arms `left` and `right` m short of
    it, with an extra point on the pocket's floor."""
    y = POCKET_FACE
    floor = [(18.5, y + 1.0)] if vertex else []
    return [
        (16, y + left),
        (17, y + left),
        (17, y + 1.0),
        *floor,
        (20, y + 1.0),
        (20, y + right),
        (21, y + right),
        (21, y + 2.0),
        (16, y + 2.0),
    ]


def wall_door_pocket(left: float, right: float) -> tuple[list[Wall], list[list[Point]]]:
    """A wall at y 10 with a 1.0 m door at x 18-19, and below it a U cover whose 7 x 3 m pocket
    the door leads into; its arms stop `left` and `right` m short of the wall."""
    y = 10.2  # the wall's face
    u = [(14, y + left), (15, y + left), (15, y + 3.0), (22, y + 3.0), (22, y + right)]
    u += [(23, y + right), (23, y + 4.0), (14, y + 4.0)]
    return [((5.0, 10.0), (17.8, 10.0)), ((19.2, 10.0), (35.0, 10.0))], [u]


CROSS_WALL = [((1.0, 15.0), (19.3, 15.0)), ((20.7, 15.0), (39.0, 15.0))]  # a 1.0 m door at x 20


def slit_into_strip(crate_long: float) -> tuple[list[Wall], list[list[Point]]]:
    """A 0.65 m slit from a corridor between a wall and a crate into a pocket under a 0.4 m
    cover, closed by a 0.2 m gap between wall pieces and a 0.25 m strip up to the crate's top."""
    walls = [((9.6, 1.0), (9.6, 3.0)), ((9.6, 3.6), (9.6, 12.0))]
    return walls, [rect(9.8, 1.2, 10.2, 3.0), rect(10.45, 1.8, 11.45, 1.8 + crate_long)]


_Y = POCKET_FACE
CASES += [
    Case(
        "sealed-u",
        "floor nobody reaches",
        "a U-shaped cover with both arms on the wall: a sealed 3 x 1 m pocket, no gap in it",
        [],
        [],
        covers=[pocket_u(vertex=False)],
    ),
    Case(
        "sealed-u-vertex",
        "floor nobody reaches",
        "the same U with an extra point on the pocket's floor: the 1.0 m gap from it to the wall"
        " has floor nobody reaches on both sides",
        [],
        [],
        covers=[pocket_u()],
    ),
    Case(
        "sealed-u-pieces-vertex",
        "floor nobody reaches",
        "the U drawn in three pieces, the floor piece with the extra point",
        [],
        [],
        covers=[
            rect(16, _Y, 17, _Y + 1.0),
            [(16, _Y + 1), (17, _Y + 1), (18.5, _Y + 1), (20, _Y + 1), (21, _Y + 1)]
            + [(21, _Y + 2), (16, _Y + 2)],
            rect(20, _Y, 21, _Y + 1.0),
        ],
    ),
    Case(
        "sealed-big-pocket",
        "floor nobody reaches",
        "a U 8.5 x 3 m inside on the wall with a 2 x 1 m crate in it: no gap in sealed floor"
        " counts, whatever its size",
        [],
        [],
        covers=[
            [(12, _Y), (13, _Y), (13, _Y + 3), (21.5, _Y + 3), (21.5, _Y), (22.5, _Y)]
            + [(22.5, _Y + 4), (12, _Y + 4)],
            rect(16.5, _Y + 1.5, 18.5, _Y + 2.5),
        ],
    ),
    Case(
        "sealed-u-slit-0.45",
        "floor nobody reaches",
        "the right arm 0.45 m short of the wall (0.5 m, a slit): the pocket is a dead end people"
        " reach, the slit its door",
        [],
        [(19.9, _Y - 0.1, 21.1, _Y + 0.6)],
        covers=[pocket_u(right=0.45)],
    ),
    Case(
        "sealed-u-arms-off-0.6",
        "floor nobody reaches",
        "both arms 0.6 m short of the wall: the pocket is reached through both slits, as on main",
        [],
        [(15.9, _Y - 0.1, 17.1, _Y + 0.7)],
        covers=[pocket_u(left=0.6, right=0.6)],
    ),
    Case(
        "sealed-u-door",
        "floor nobody reaches",
        "the U's floor with a 1.0 m door (two L covers): the pocket is reached through it",
        [],
        [door(18.5, _Y + 1.0), (17.9, _Y, 18.1, _Y + 1.0)],
        covers=[
            [(16, _Y), (17, _Y), (17, _Y + 1), (18, _Y + 1), (18, _Y + 2), (16, _Y + 2)],
            [(19, _Y + 1), (20, _Y + 1), (20, _Y), (21, _Y), (21, _Y + 2), (19, _Y + 2)],
        ],
    ),
    Case(
        "sealed-u-seam-0.4",
        "floor nobody reaches",
        "the right arm 0.4 m short of the wall, the left on it: a closed seam, so a sealed pocket",
        [],
        [],
        covers=[pocket_u(right=0.4)],
    ),
    Case(
        "sealed-u-arms-off-0.4",
        "floor nobody reaches",
        "both arms 0.4 m short of the wall: two closed seams, so a sealed pocket",
        [],
        [],
        covers=[pocket_u(left=0.4, right=0.4)],
    ),
    Case(
        "sealed-u-seam-0.3",
        "floor nobody reaches",
        "the right arm 0.3 m short of the wall, the left on it: a sealed pocket",
        [],
        [],
        covers=[pocket_u(right=0.3)],
    ),
    Case(
        "sealed-u-seam-0.23",
        "floor nobody reaches",
        "the right arm 0.23 m short of the wall, the left on it: a sealed pocket",
        [],
        [],
        covers=[pocket_u(right=0.23)],
    ),
    Case(
        "sealed-u-arms-off-0.3-0.4",
        "floor nobody reaches",
        "the arms 0.3 and 0.4 m short of the wall: both seams shut, so a sealed pocket",
        [],
        [],
        covers=[pocket_u(left=0.3, right=0.4)],
    ),
    Case(
        "sealed-u-wall-door-0.4",
        "floor nobody reaches",
        "a door in a wall into a U's pocket, the U's arms 0.4 m short of the wall: the slots are"
        " shut, the door still leads into a dead end",
        wall_door_pocket(0.4, 0.4)[0],
        [door(18.5, 10.0)],
        covers=wall_door_pocket(0.4, 0.4)[1],
    ),
    Case(
        "sealed-u-wall-door-0.3",
        "floor nobody reaches",
        "the same with the left arm on the wall and the right 0.3 m short",
        wall_door_pocket(0.0, 0.3)[0],
        [door(18.5, 10.0)],
        covers=wall_door_pocket(0.0, 0.3)[1],
    ),
    Case(
        "door-crate-slot-by-jamb",
        "things beside or behind a door",
        "a door across the room, a crate 0.3 m off the wall 0.5 m from the jamb: its slot runs"
        " beside the door, not across it",
        CROSS_WALL,
        [door(20.0, 15.0)],
        covers=[rect(17.0, 15.5, 19.0, 16.5)],
    ),
    Case(
        "door-crate-slot-under-door",
        "things beside or behind a door",
        "the same crate reaching under the door",
        CROSS_WALL,
        [door(20.0, 15.0)],
        covers=[rect(18.0, 15.5, 19.6, 16.5)],
    ),
    Case(
        "door-crate-slots-both-sides",
        "things beside or behind a door",
        "crates 0.3 m off the wall on both sides of the door's mouth",
        CROSS_WALL,
        [door(20.0, 15.0)],
        covers=[rect(17.0, 15.5, 19.0, 16.5), rect(21.0, 15.5, 23.0, 16.5)],
    ),
    Case(
        "sealed-slit-into-strip",
        "floor nobody reaches",
        "a 0.65 m slit into a 0.6 m pocket under a cover, past which a 0.25 m strip runs on: a"
        " nook",
        slit_into_strip(3.0)[0],
        [],
        covers=slit_into_strip(3.0)[1],
    ),
    Case(
        "sealed-slit-into-strip-lane",
        "floor nobody reaches",
        "the same with a 5 m crate, so the corridor is a lane: still a nook",
        slit_into_strip(5.0)[0],
        [],
        covers=slit_into_strip(5.0)[1],
    ),
]

# Rows the rule still gets wrong, run as expected failures.
MAIN_WRONG: dict[str, str] = {
    "sealed-slit-into-strip-lane": "across a lane 2 m or longer a gap is never a nook, so the"
    " pocket at the lane's closed end still counts",
}
# Rows right as drawn whose turned, reversed, shuffled or shifted drawing fails.
TURNED_WRONG: dict[str, str] = {}


def boxes(area: Area) -> tuple[Box, ...]:
    return area if isinstance(area[0], tuple) else (area,)


def within(p: Point, area: Area) -> bool:
    return any(
        x0 - 0.1 <= p[0] <= x1 + 0.1 and y0 - 0.1 <= p[1] <= y1 + 0.1
        for x0, y0, x1, y1 in boxes(area)
    )


def matched(points: list[Point], areas: list[Area]) -> bool:
    """Is there one marker in each area, every marker in its own area?"""
    if len(points) != len(areas):
        return False
    return any(
        all(within(p, areas[a]) for p, a in zip(points, order, strict=True))
        for order in itertools.permutations(range(len(areas)))
    )
