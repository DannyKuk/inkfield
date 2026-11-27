"""Change cost of a proposal: a base per action kind, plus distance moved for moves."""

import math
from typing import Any

from app.fixes.config import load_config
from app.layout import Layout, Point

_COST = load_config()["cost"]


def _get(act: Any, key: str) -> Any:
    return act.get(key) if isinstance(act, dict) else getattr(act, key, None)


def _distance(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


_FLAT = (
    "resize_cover",
    "set_cover_height",
    "add_wall",
    "shorten_wall",
    "open_gap",
    "remove_cover",
    "remove_wall",
)


def _point(act: Any, key: str, kind: str) -> Point:
    try:
        x, y = _get(act, key)
        return (float(x), float(y))
    except TypeError, ValueError:
        raise ValueError(f"no change cost: {kind} needs a point in {key!r}") from None


def change_cost(layout: Layout, actions: list[Any]) -> float:
    """Sum of the actions' costs; `layout` is where the markers stood before the actions."""
    markers = layout.markers.model_dump()
    per_point = _COST["metres_per_point"]
    total = 0.0
    for act in actions:
        kind = _get(act, "action")
        if kind in ("move_spawn", "move_objective"):
            if kind == "move_objective":
                key = "objective"
            elif _get(act, "spawn") in ("a", "b"):
                key = f"spawn_{_get(act, 'spawn')}"
            else:
                raise ValueError("no change cost: move_spawn needs spawn a or b")
            to = _point(act, "to", kind)
            total += _COST[kind] + _distance(markers[key], to) / per_point
            markers[key] = to
        elif kind == "move_cover":
            x, y = _point(act, "by", kind)
            total += _COST[kind] + math.hypot(x, y) / per_point
        elif kind == "add_cover":
            if _get(act, "height") not in ("low", "full"):
                raise ValueError("no change cost: add_cover needs height low or full")
            total += _COST[f"add_cover_{_get(act, 'height')}"]
        elif kind in _FLAT:
            total += _COST[kind]
        else:
            raise ValueError(f"no change cost: unknown action {kind!r}")
    return total
