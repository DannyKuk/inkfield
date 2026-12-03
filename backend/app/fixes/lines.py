"""What fix cards draw beside their numbers: the lines of the rules a card clears, today's play."""

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from app.layout import Layout
from app.rules.base import RuleContext, load_rules

LINE_RULES = (2, 5, 8, 11)  # sight lines (2, 5, 8) and the walks to X (11)


def _point(p: Sequence[float]) -> list[float]:
    return [round(float(p[0]), 2), round(float(p[1]), 2)]


def _corners(points: np.ndarray) -> list[list[float]]:
    """A walk over grid cells kept to its ends and the cells where it turns."""
    keep = [0]
    for i in range(1, len(points) - 1):
        if not np.allclose(points[i] - points[i - 1], points[i + 1] - points[i]):
            keep.append(i)
    keep.append(len(points) - 1)
    return [_point(points[i]) for i in keep]


def _walks(layout: Layout) -> list[list[list[float]]]:
    """The shortest walk from each spawn to X on the map, as rule 11 measures it."""
    routes = RuleContext(layout).main_routes.values()
    return [_corners(r.points) for r in routes if r is not None and len(r.points) >= 2]


def _spawn(point: list[float], layout: Layout) -> str:
    """Which spawn stands at `point`: rule 5's location lists the seeing spawns by place."""
    m = layout.markers
    return "A" if math.dist(point, m.spawn_a) <= math.dist(point, m.spawn_b) else "B"


def _lines(rule: Mapping[str, Any], layout: Layout) -> list[tuple[str, str, list[list[float]]]]:
    """A failing rule's lines as (key, kind, points); rule 5 has one per seeing spawn ("5A")."""
    where = [_point(p) for p in rule.get("location") or []]
    key = str(rule["id"])
    match rule["id"]:
        case 2 | 8 if len(where) == 2:
            return [(key, "sight", where)]
        case 5 if len(where) >= 2:
            return [(key + _spawn(s, layout), "sight", [s, where[0]]) for s in where[1:]]
        case 11:
            return [(key, "walk", walk) for walk in _walks(layout)]
    return []


def _unseeing(ctx: RuleContext) -> set[str]:
    """The spawns that can't see X, as rule 5 looks; none when a marker is buried."""
    m = ctx.layout.markers
    if ctx.unplaced(a=m.spawn_a, b=m.spawn_b, x=m.objective):
        return set()
    spawns = (("A", m.spawn_a), ("B", m.spawn_b))
    return {name for name, spawn in spawns if not ctx.sight.visible(spawn, m.objective)}


def _cleared(after: Mapping[str, Any], ids: set[int]) -> set[str]:
    """The line keys `after` clears: a rule among `ids` that passes, or for rule 5 a spawn that
    no longer sees X ("5A"), so hiding X from one of two spawns still counts."""
    ctx, rules = RuleContext(Layout.model_validate(after)), load_rules()
    keys = {str(i) for i in ids - {5} if rules[i](ctx).passed}
    if 5 in ids:
        keys |= {f"5{name}" for name in _unseeing(ctx)}
    return keys


def lanes(
    layout: Mapping[str, Any], check: Mapping[str, Any], options: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Each line of a measured, failing rule 2, 5, 8 or 11 that a card clears: `{rule, kind
    ("sight" or "walk"), points, options}`, `options` the ids of the cards whose `after` passes
    the rule (rule 5: where that line's spawn no longer sees X)."""
    failing = [
        r
        for r in check.get("rules", [])
        if r["id"] in LINE_RULES and not r["passed"] and r.get("value") is not None
    ]
    if not failing or not options:
        return []
    ids = {r["id"] for r in failing}
    cleared = {o["id"]: _cleared(o["after"], ids) for o in options}
    now = Layout.model_validate(layout)
    out = []
    for rule in failing:
        for key, kind, points in _lines(rule, now):
            if by := [oid for oid, keys in cleared.items() if key in keys]:
                out.append({"rule": rule["id"], "kind": kind, "points": points, "options": by})
    return out


def _side(side: Mapping[str, Any]) -> dict[str, Any]:
    return {"a_win_rate": side.get("a_win_rate"), "a_win_ci95": side.get("a_win_ci95")}


def today(playtest: Mapping[str, Any]) -> dict[str, Any]:
    """The bots' numbers on the map as it is, for the rule 12 chip and the kills hover."""
    return {
        "normal": _side(playtest["normal"]),
        "swapped": _side(playtest["swapped"]),
        "spawn_a_win_rate": playtest.get("spawn_a_win_rate"),
        "kills_near_x": playtest.get("kills_near_x"),
    }


def with_lines(
    found: dict[str, Any],
    layout: Mapping[str, Any],
    check: Mapping[str, Any],
    playtest: Mapping[str, Any],
) -> dict[str, Any]:
    """A round's (or the Openings step's) findings with `lanes` and `today` for the question."""
    return {
        **found,
        "lanes": lanes(layout, check, found["options"]),
        "today": today(playtest),
    }
