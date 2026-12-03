"""A tested option as the card the user approves: label, re-test numbers, the rules it fixes."""

import math
from collections.abc import Sequence
from typing import Any

from app.agent.playtest_stage import is_borderline, is_borderline_bar, is_fair
from app.bots import PlaytestResult
from app.bots.playtest import SideResult
from app.fixes.actions import FixAction
from app.fixes.answer import known_rule_ids, one_line
from app.fixes.card_text import checked
from app.fixes.outcome import FAIRNESS_RULE_ID
from app.fixes.places import Places
from app.fixes.rank import Option
from app.layout import Layout, Point
from app.rules.base import RuleResult, check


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


def _by(dx: float, dy: float) -> str:
    """A cover's move as "left by 3 m and down by 2 m", so no two numbers touch."""
    parts = []
    if abs(dx) >= 0.05:
        parts.append(f"{'right' if dx > 0 else 'left'} by {_m(abs(dx))} m")
    if abs(dy) >= 0.05:
        parts.append(f"{'down' if dy > 0 else 'up'} by {_m(abs(dy))} m")
    return " and ".join(parts) or "in place"


def _new(act: FixAction, markers: dict[str, Point]) -> tuple[str, str, str] | None:
    """A new cover or wall as (one, many, place): "a low cover 2 x 2 m", "low covers 2 x 2 m"."""
    if act.action == "add_cover":
        xs, ys = zip(*act.outline(), strict=True)
        size = f"{_m(max(xs) - min(xs))} x {_m(max(ys) - min(ys))} m"
        centre = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        return (
            f"a {act.height} cover {size}",
            f"{act.height} covers {size}",
            _place(*centre, markers),
        )
    if act.action == "add_wall":
        mid = ((act.a[0] + act.b[0]) / 2, (act.a[1] + act.b[1]) / 2)
        length = f"{_m(math.dist(act.a, act.b))} m"
        return f"a {length} wall", f"walls {length} long", _place(*mid, markers)
    return None


def _phrase(act: FixAction, markers: dict[str, Point], places: Places) -> str:
    match act.action:
        case "move_spawn" | "move_objective":
            key, name = (
                (f"spawn_{act.spawn}", f"spawn {act.spawn.upper()}")
                if act.action == "move_spawn"
                else ("objective", "X")
            )
            (x, y), markers[key] = markers[key], act.to
            return f"move {name} {_shift(act.to[0] - x, act.to[1] - y)}"
        case "move_cover":
            return f"move {places.cover(act.index)} {_by(*act.by)}"
        case "resize_cover":
            verb = "shrink" if act.factor < 1 else "grow"
            return f"{verb} {places.cover(act.index)} to {round(act.factor * 100)}%"
        case "set_cover_height":
            return f"make {places.cover(act.index)} {act.height}"
        case "shorten_wall":
            return f"shorten {places.wall(act.index)} by {_m(act.by_m)} m"
        case "open_gap":
            return f"open a {_m(act.width_m)} m gap in {places.wall(act.index)}"
        case "remove_cover":
            return f"remove {places.cover(act.index)}"
        case "remove_wall":
            return f"remove {places.wall(act.index)}"
    return act.action


def _adds(one: str, many: str, *places: str) -> str:
    """One new shape reads in full; several of one kind share the kind and size."""
    if len(places) == 1:
        return f"add {one} {places[0]}"
    return f"add {len(places)} {many}: " + "; ".join(places)


def label(before: Layout, actions: list[FixAction]) -> str:
    """A one-line name made by code from the actions, e.g. "Move spawn B 6 m right"; covers and
    walls are named by their place on `before`."""
    markers, places = before.markers.model_dump(), Places(before)
    clauses: list[str | list[str]] = []
    groups: dict[str, list[str]] = {}  # one clause per kind and size, at its first add
    for act in actions:  # in order: a moved spawn changes the distances of later adds
        if not (new := _new(act, markers)):
            clauses.append(_phrase(act, markers, places))
        elif new[1] in groups:
            groups[new[1]].append(new[2])
        else:
            groups[new[1]] = [new[0], new[1], new[2]]
            clauses.append(groups[new[1]])
    text = ", ".join(c if isinstance(c, str) else _adds(*c) for c in clauses)
    return text[:1].upper() + text[1:]


def _side(play: PlaytestResult, arrangement: str) -> dict[str, Any]:
    side: SideResult = getattr(play, arrangement)
    ci = side.a_win_ci95
    return {
        "a_win_rate": side.a_win_rate,
        "a_win_ci95": list(ci) if ci else None,
        "borderline": is_borderline_bar(play, arrangement),
    }


def rules_of(option: Option) -> list[RuleResult]:
    """The rules' results on the option, from its validation when it has them."""
    return check(option.layout) if option.rules is None else option.rules


def fixes(option: Option, failing_now: list[int]) -> list[int]:
    """The ids in `failing_now` (must rules, 12 for fairness) that hold after the change."""
    holds = {r.id for r in rules_of(option) if r.passed}
    if is_fair(option.playtest):
        holds.add(FAIRNESS_RULE_ID)
    return [i for i in failing_now if i in holds]


REASON_CHARS = 240  # the checked reason with its shapes named, which can be longer than asked


def _fixes_text(ids: list[int]) -> str:
    if not ids:
        return ""
    words = [str(i) for i in ids]
    listed = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
    return f"Fixes {'rule' if len(ids) == 1 else 'rules'} {listed}."


def reason_text(
    reason: str,
    option: Option,
    before: Layout,
    failing_now: list[int],
    rules_now: Sequence[RuleResult] = (),
) -> str:
    """The agent's reason as the card shows it: only clauses about rules the option fixed, with
    no doubt in them, and clauses about no rule; covers and walls named by place. Nothing left:
    made from the chips."""
    after = {r.id: r.passed for r in rules_of(option)}
    fair = is_fair(option.playtest)

    def passes(rule_id: int) -> bool:
        return fair if rule_id == FAIRNESS_RULE_ID else after.get(rule_id, False)

    failed = set(failing_now) | {r.id for r in rules_now if not r.passed}
    text = checked(reason, known_rule_ids(), {i for i in failed if passes(i)})
    text = text or _fixes_text(fixes(option, failing_now))
    return one_line(Places(before).text(text), REASON_CHARS)


def card(
    number: int,
    option: Option,
    before: Layout,
    failing_now: list[int],
    reason: str,
    rules_now: Sequence[RuleResult] = (),
) -> dict[str, Any]:
    """The option in the fix-round question's shape; numbers are the option's (re-test) play.
    `rules_now`: the current map's check, so a cleared suggest rule counts as fixed in the text."""
    play = option.playtest
    snapped = f" ({Places(before).text(option.snapped)})" if option.snapped else ""
    return {
        "id": f"option_{number}",
        "label": label(before, option.actions) + snapped,
        "cost": round(option.cost, 2),
        "actions": [a.model_dump(mode="json", exclude_none=True) for a in option.actions],
        "before": before.model_dump(mode="json"),
        "after": option.layout.model_dump(mode="json"),
        "normal": _side(play, "normal"),
        "swapped": _side(play, "swapped"),
        "kills_near_x": play.kills_near_x,
        "capped": play.capped,
        "rounds_played": play.rounds,
        "fixes": fixes(option, failing_now),
        "borderline": is_borderline(play),
        "reason": reason_text(reason, option, before, failing_now, rules_now),
    }


_TARGETS = ("action", "index", "spawn", "end")  # what an action changes; the rest is its amount


def _shape(actions: list[FixAction]) -> list[dict[str, Any]]:
    return [{k: v for k, v in a.model_dump().items() if k in _TARGETS} for a in actions]


def _same_card(a: Option, b: Option, failing_now: list[int]) -> bool:
    """The same things changed, by any amount, and the bots played exactly the same rounds."""
    return (
        _shape(a.actions) == _shape(b.actions)
        and a.playtest == b.playtest
        and a.failing == b.failing
        and round(a.cost, 2) == round(b.cost, 2)
        and fixes(a, failing_now) == fixes(b, failing_now)
    )


def distinct(options: list[Option], failing_now: list[int]) -> list[Option]:
    """The options in order, without one whose card would only differ from an earlier one's in
    the amount."""
    kept: list[Option] = []
    for o in options:
        if not any(_same_card(k, o, failing_now) for k in kept):
            kept.append(o)
    return kept
