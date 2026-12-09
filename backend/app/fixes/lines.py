"""What fix cards draw beside their numbers: the lines of the rules a card clears, today's play."""

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from app.layout import Layout
from app.rules.base import RuleContext, load_rules
from app.rules.paths import walk_distance

LINE_RULES = (2, 5, 8, 11)  # sight lines (2, 5, 8) and the walks to X (11)
MOVED_PCT = 0.5  # rule 11's own percentage must move this many points to count as moved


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


def _walks(layout: Layout) -> list[dict[str, Any]]:
    """Each spawn's shortest walk to X as rule 11 measures it: corners, metres, seconds."""
    ctx = RuleContext(layout)
    speed = ctx.section("timing_to_x")["speed_m_s"]
    x = layout.markers.objective
    timing = load_rules()[11](ctx)  # the rule's own number, to the tenth, as its chip shows
    walks = []
    for route in ctx.main_routes.values():
        if route is None or len(route.points) < 2:
            continue
        start = layout.markers.spawn_a if route.spawn == "A" else layout.markers.spawn_b
        metres = walk_distance(ctx.map_grid, start, x)
        if not math.isfinite(metres):
            continue
        walks.append(
            {
                "spawn": route.spawn,
                "points": _corners(route.points),
                "length_m": round(metres, 1),
                "time_s": round(metres / speed, 1),
                "gap_pct": timing.value,
                "limit_pct": timing.threshold,
            }
        )
    return walks


def _spawn(point: list[float], layout: Layout) -> str:
    """Which spawn stands at `point`: rule 5's location lists the seeing spawns by place."""
    m = layout.markers
    return "A" if math.dist(point, m.spawn_a) <= math.dist(point, m.spawn_b) else "B"


def _lines(
    rule: Mapping[str, Any], layout: Layout
) -> list[tuple[str, str, list[list[float]], dict[str, Any]]]:
    """A failing rule's lines as (key, kind, points, extras); rule 5 has one per seeing spawn
    ("5A"), a rule 11 walk carries its spawn, metres and seconds."""
    where = [_point(p) for p in rule.get("location") or []]
    key = str(rule["id"])
    match rule["id"]:
        case 2 | 8 if len(where) == 2:
            return [(key, "sight", where, {})]
        case 5 if len(where) >= 2:
            return [(key + _spawn(s, layout), "sight", [s, where[0]], {}) for s in where[1:]]
        case 11:
            return [(key, "walk", w["points"], _walk_facts(w)) for w in _walks(layout)]
    return []


def _walk_facts(walk: Mapping[str, Any]) -> dict[str, Any]:
    return {k: walk[k] for k in ("spawn", "length_m", "time_s", "gap_pct", "limit_pct")}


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


def _nearer(walks: Sequence[Mapping[str, Any]]) -> str | None:
    """The spawn with the shorter walk as shown; None when the two are equal."""
    a, b = sorted(walks, key=lambda w: w["spawn"])
    return None if a["time_s"] == b["time_s"] else ("A" if a["time_s"] < b["time_s"] else "B")


def _moved(now: Sequence[Mapping[str, Any]], after: Sequence[Mapping[str, Any]]) -> bool:
    """Whether a card moves rule 11's percentage by MOVED_PCT points, or swaps the nearer spawn."""
    if len(now) != 2 or len(after) != 2:
        return False
    before, later = now[0]["gap_pct"], after[0]["gap_pct"]
    if before is not None and later is not None and round(abs(later - before), 1) >= MOVED_PCT:
        return True
    return _nearer(now) is not None and _nearer(after) not in (None, _nearer(now))


def lanes(
    layout: Mapping[str, Any], check: Mapping[str, Any], options: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Each line of a measured, failing rule 2, 5, 8 or 11 that a card clears: `{rule, kind
    ("sight" or "walk"), points, options}`, `options` the ids of the cards whose `after` passes
    the rule (rule 5: where that line's spawn no longer sees X). The walks of rule 11 also go to
    a card that moves rule 11's percentage by 0.5 points or more without clearing it."""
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
    after: dict[str, list[dict[str, Any]]] = {}
    clears = {oid for oid, keys in cleared.items() if "11" in keys}
    if 11 in ids:
        before = _walks(now)
        after = {o["id"]: _walks(Layout.model_validate(o["after"])) for o in options}
        for oid, walks in after.items():
            if _moved(before, walks):
                cleared[oid].add("11")
    out = []
    for rule in failing:
        for key, kind, points, extras in _lines(rule, now):
            if by := [oid for oid, keys in cleared.items() if key in keys]:
                lane = {"rule": rule["id"], "kind": kind, "points": points, "options": by}
                out.append({**lane, **extras, **({"phase": "now"} if kind == "walk" else {})})
    return out + _after_walks(out, after, clears)


def _after_walks(
    found: Sequence[Mapping[str, Any]],
    after: Mapping[str, Sequence[Mapping[str, Any]]],
    clears: set[str],
) -> list[dict[str, Any]]:
    """The walks on each card's own map, so After can show what Now shows; `clears` says whether
    rule 11 passes there."""
    ids = {oid for lane in found if lane["kind"] == "walk" for oid in lane["options"]}
    return [
        {"rule": 11, "kind": "walk", "points": w["points"], "options": [oid]}
        | _walk_facts(w)
        | {"phase": "after", "clears": oid in clears}
        for oid, walks in after.items()
        if oid in ids
        for w in walks
    ]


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
