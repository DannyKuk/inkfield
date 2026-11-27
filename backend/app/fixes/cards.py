"""A tested option as the card the user approves: label, re-test numbers, the rules it fixes."""

import math
from typing import Any

from app.agent.playtest_stage import is_fair
from app.bots.playtest import SideResult
from app.fixes.actions import FixAction
from app.fixes.outcome import FAIRNESS_RULE_ID
from app.fixes.rank import Option
from app.layout import Layout, Point
from app.rules.base import check


def _m(value: float) -> str:
    return f"{round(value, 1) + 0.0:g}"


def _shift(dx: float, dy: float) -> str:
    """A move in map words: y grows downwards, so a smaller y is "up"."""
    parts = []
    if abs(dx) >= 0.05:
        parts.append(f"{_m(abs(dx))} m {'right' if dx > 0 else 'left'}")
    if abs(dy) >= 0.05:
        parts.append(f"{_m(abs(dy))} m {'down' if dy > 0 else 'up'}")
    return " and ".join(parts) or "in place"


MARKER_NAMES = {"spawn_a": "spawn A", "spawn_b": "spawn B", "objective": "X"}


def _place(x: float, y: float, markers: dict[str, Point]) -> str:
    """Where a new shape goes: its centre and the nearest spawn or X."""
    key = min(markers, key=lambda k: math.dist(markers[k], (x, y)))
    away = _m(math.dist(markers[key], (x, y)))
    return f"at ({_m(x)}, {_m(y)}), {away} m from {MARKER_NAMES[key]}"


def _phrase(act: FixAction, markers: dict[str, Point]) -> str:
    match act.action:
        case "move_spawn" | "move_objective":
            key, name = (
                (f"spawn_{act.spawn}", f"spawn {act.spawn.upper()}")
                if act.action == "move_spawn"
                else ("objective", "X")
            )
            (x, y), markers[key] = markers[key], act.to
            return f"move {name} {_shift(act.to[0] - x, act.to[1] - y)}"
        case "add_cover":
            xs, ys = zip(*act.outline(), strict=True)
            size = f"{_m(max(xs) - min(xs))} x {_m(max(ys) - min(ys))} m"
            centre = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
            return f"add a {act.height} cover {size} {_place(*centre, markers)}"
        case "move_cover":
            return f"move cover {act.index} {_shift(*act.by)}"
        case "resize_cover":
            verb = "shrink" if act.factor < 1 else "grow"
            return f"{verb} cover {act.index} to {round(act.factor * 100)}%"
        case "set_cover_height":
            return f"make cover {act.index} {act.height}"
        case "add_wall":
            mid = ((act.a[0] + act.b[0]) / 2, (act.a[1] + act.b[1]) / 2)
            return f"add a {_m(math.dist(act.a, act.b))} m wall {_place(*mid, markers)}"
        case "shorten_wall":
            return f"shorten wall {act.index} by {_m(act.by_m)} m"
        case "open_gap":
            return f"open a {_m(act.width_m)} m gap in wall {act.index}"
        case "remove_cover" | "remove_wall":
            return f"remove {act.action.removeprefix('remove_')} {act.index}"
    return act.action


def label(before: Layout, actions: list[FixAction]) -> str:
    """A one-line name made by code from the actions, e.g. "Move spawn B 6 m right"."""
    markers = before.markers.model_dump()
    text = ", ".join(_phrase(a, markers) for a in actions)
    return text[:1].upper() + text[1:]


def _side(side: SideResult) -> dict[str, Any]:
    ci = side.a_win_ci95
    return {"a_win_rate": side.a_win_rate, "a_win_ci95": list(ci) if ci else None}


def fixes(option: Option, failing_now: list[int]) -> list[int]:
    """The ids in `failing_now` (must rules, 12 for fairness) that hold after the change."""
    holds = {r.id for r in check(option.layout) if r.passed}
    if is_fair(option.playtest):
        holds.add(FAIRNESS_RULE_ID)
    return [i for i in failing_now if i in holds]


def card(
    number: int, option: Option, before: Layout, failing_now: list[int], reason: str
) -> dict[str, Any]:
    """The option in the fix-round question's shape; numbers are the option's (re-test) play."""
    play = option.playtest
    return {
        "id": f"option_{number}",
        "label": label(before, option.actions),
        "cost": round(option.cost, 2),
        "actions": [a.model_dump(mode="json", exclude_none=True) for a in option.actions],
        "before": before.model_dump(mode="json"),
        "after": option.layout.model_dump(mode="json"),
        "normal": _side(play.normal),
        "swapped": _side(play.swapped),
        "kills_near_x": play.kills_near_x,
        "fixes": fixes(option, failing_now),
        "reason": reason,
    }
