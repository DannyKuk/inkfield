"""Options that make the same kinds of change to the same things, each by a close amount."""

import math
from itertools import permutations

from app.fixes.actions import AddCover, FixAction
from app.fixes.config import load_config
from app.layout import Point

_CFG = load_config()["near"]
PLACE_M: float = _CFG["place_m"]
SIZE_M: float = _CFG["size_m"]


def _box(act: AddCover) -> tuple[Point, tuple[float, float]]:
    xs, ys = zip(*act.outline(), strict=True)
    centre = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    return centre, (max(xs) - min(xs), max(ys) - min(ys))


def _near(a: Point, b: Point) -> bool:
    return math.dist(a, b) <= PLACE_M


def same_change(a: FixAction, b: FixAction) -> bool:
    """Two actions that change the same thing, by a close amount."""
    if a.action != b.action:
        return False
    match a.action:
        case "move_spawn":
            return a.spawn == b.spawn and _near(a.to, b.to)
        case "move_objective":
            return _near(a.to, b.to)
        case "move_cover":
            return a.index == b.index and _near(a.by, b.by)
        case "resize_cover":
            return a.index == b.index and (a.factor < 1) == (b.factor < 1)
        case "set_cover_height":
            return a.index == b.index and a.height == b.height
        case "add_cover":
            (ca, sa), (cb, sb) = _box(a), _box(b)
            return (
                a.height == b.height
                and _near(ca, cb)
                and all(abs(x - y) <= SIZE_M for x, y in zip(sa, sb, strict=True))
            )
        case "add_wall":
            return (_near(a.a, b.a) and _near(a.b, b.b)) or (_near(a.a, b.b) and _near(a.b, b.a))
        case "shorten_wall":
            return a.index == b.index and a.end == b.end
        case "open_gap":
            return (
                a.index == b.index
                and abs(a.at_m - b.at_m) <= PLACE_M
                and abs(a.width_m - b.width_m) <= SIZE_M
            )
        case "remove_cover" | "remove_wall":
            return a.index == b.index
    return False


def near_duplicate(a: list[FixAction], b: list[FixAction]) -> bool:
    """The same number of actions, paired in some order, every pair close."""
    return len(a) == len(b) and any(
        all(same_change(x, y) for x, y in zip(a, order, strict=True)) for order in permutations(b)
    )
