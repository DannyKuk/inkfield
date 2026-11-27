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


def change_cost(layout: Layout, actions: list[Any]) -> float:
    """Sum of the actions' costs; `layout` is where the markers stood before the actions."""
    markers = layout.markers.model_dump()
    per_point = _COST["metres_per_point"]
    total = 0.0
    for act in actions:
        kind = _get(act, "action")
        if kind == "move_spawn" or kind == "move_objective":
            key = f"spawn_{_get(act, 'spawn')}" if kind == "move_spawn" else "objective"
            to = tuple(_get(act, "to"))
            total += _COST[kind] + _distance(markers[key], to) / per_point
            markers[key] = to
        elif kind == "move_cover":
            total += _COST[kind] + math.hypot(*_get(act, "by")) / per_point
        elif kind == "add_cover":
            total += _COST[f"add_cover_{_get(act, 'height')}"]
        elif kind in _COST and kind != "metres_per_point":
            total += _COST[kind]
        else:
            raise ValueError(f"no change cost for action {kind!r}")
    return total
