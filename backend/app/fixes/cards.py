"""A tested option as the card the user approves: label, re-test numbers, the rules it fixes."""

import math
from functools import lru_cache
from itertools import permutations
from typing import Any

from app.agent.playtest_stage import is_borderline, is_borderline_bar, is_fair
from app.bots import PlaytestResult
from app.bots.playtest import SideResult
from app.fixes.actions import FixAction
from app.fixes.card_text import Break, breaks, improves, shown
from app.fixes.near import same_change
from app.fixes.outcome import FAIRNESS_RULE_ID
from app.fixes.places import Places
from app.fixes.rank import IMPROVE_POINTS, Option
from app.layout import Layout, Point
from app.rules.base import RuleResult, check

_EPS = 1e-9  # exactly 3 points fairer must not miss by float noise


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
    """Where a new shape goes, by its centre's distance to the nearest spawn or X."""
    key = min(markers, key=lambda k: math.dist(markers[k], (x, y)))
    return f"{_m(math.dist(markers[key], (x, y)))} m from {MARKER_NAMES[key]}"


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
        return f"add {one}, {places[0]}"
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


@lru_cache(maxsize=2)
def _check_json(layout_json: str) -> list[RuleResult]:
    return check(Layout.model_validate_json(layout_json))


def lost_by(option: Option, failing_now: list[int], before_rules: list[RuleResult]) -> list[Break]:
    """The rules that pass now and fail after the option's change, with their kinds."""
    return breaks(before_rules, rules_of(option), failing_now, is_fair(option.playtest))


def card(
    number: int,
    option: Option,
    before: Layout,
    failing_now: list[int],
    before_rules: list[RuleResult] | None = None,
    today: Any = None,
    more_rounds: bool = False,
) -> dict[str, Any]:
    """The option in the fix-round question's shape; numbers are the option's (re-test) play.
    `before_rules` are every rule's result on `before`, checked here unless given; `today` is the
    playtest of `before` and `more_rounds` says a later round can follow, for a card that fixes
    no rule to say what it improves."""
    play = option.playtest
    snapped = f" ({Places(before).text(option.snapped)})" if option.snapped else ""
    ids = fixes(option, failing_now)
    if before_rules is None:
        before_rules = _check_json(before.model_dump_json())
    lost = lost_by(option, failing_now, before_rules)
    text = shown(ids, lost)
    if not ids:
        said = improves(before_rules, rules_of(option), today, play, failing_now, more_rounds)
        text = f"{said} {text}".strip()
    return {
        "id": f"option_{number}",
        "label": label(before, option.actions) + snapped,
        "cost": round(option.cost, 2),
        "actions": [a.model_dump(mode="json", exclude_none=True) for a in option.actions],
        "before": before.model_dump(mode="json"),
        "after": option.layout.model_dump(mode="json"),
        "normal": _side(play, "normal"),
        "swapped": _side(play, "swapped"),
        "spawn_a_win_rate": play.spawn_a_win_rate,
        "kills_near_x": play.kills_near_x,
        "capped": play.capped,
        "rounds_played": play.rounds,
        "fixes": ids,
        "breaks": [i for i, _ in lost],
        "borderline": is_borderline(play),
        "spawn_a_likely": list(play.spawn_a_likely) if play.spawn_a_likely else None,
        "reason": text,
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


def distinct(
    options: list[Option], failing_now: list[int], before_rules: list[RuleResult] | None = None
) -> list[Option]:
    """The options in order, without one whose card would only differ from an earlier one's in
    the amount. Of such twins (`before_rules` given) only those that break the fewest rules stay,
    one for each set of broken rules, so the result does not depend on the order of the twins; a
    group stands where its first twin was."""
    groups: list[list[tuple[Option, frozenset[int]]]] = []
    for o in options:
        broken = lost_by(o, failing_now, before_rules) if before_rules is not None else []
        lost = frozenset(i for i, _ in broken)
        for group in groups:
            if _same_card(group[0][0], o, failing_now):
                group.append((o, lost))
                break
        else:
            groups.append([(o, lost)])
    kept: list[Option] = []
    for group in groups:
        fewest = min(len(lost) for _, lost in group)
        seen: set[frozenset[int]] = set()
        for o, lost in group:
            if len(lost) == fewest and lost not in seen:
                seen.add(lost)
                kept.append(o)
    return kept


def _contains(big: Option, small: Option) -> bool:
    """`big` makes more changes, and each of `small`'s pairs with a different one of them."""
    n = len(small.actions)
    return len(big.actions) > n and any(
        all(same_change(a, b) for a, b in zip(small.actions, order, strict=True))
        for order in permutations(big.actions, n)
    )


def _fixed(option: Option, before_rules: list[RuleResult], failing_now: list[int]) -> set[int]:
    """Every rule failing now that holds after, suggestions included, and 12 for a fair play."""
    failing = {r.id for r in before_rules if not r.passed}
    out = {r.id for r in rules_of(option) if r.passed and r.id in failing}
    if FAIRNESS_RULE_ID in failing_now and is_fair(option.playtest):
        out.add(FAIRNESS_RULE_ID)
    return out


def _broken(option: Option, before_rules: list[RuleResult], failing_now: list[int]) -> set[Break]:
    return set(breaks(before_rules, rules_of(option), failing_now, is_fair(option.playtest)))


def _beats(
    small: Option, big: Option, before_rules: list[RuleResult], failing_now: list[int]
) -> bool:
    """`big` only adds dearer changes to `small`: no more rules fixed, none fewer broken, no fewer
    misses, and less than `IMPROVE_POINTS` fairer."""
    return (
        _contains(big, small)
        and round(big.cost, 2) > round(small.cost, 2)
        and _fixed(big, before_rules, failing_now) <= _fixed(small, before_rules, failing_now)
        and _broken(small, before_rules, failing_now) <= _broken(big, before_rules, failing_now)
        and big.misses >= small.misses
        and big.gap > small.gap - IMPROVE_POINTS + _EPS
    )


def trimmed(
    options: list[Option], before_rules: list[RuleResult], failing_now: list[int]
) -> list[Option]:
    """The options in order, without one that a kept, cheaper option beats; walked cheapest
    first, since the cheaper one may rank lower. `before_rules`: every rule's result now."""
    kept: list[Option] = []
    for i in sorted(range(len(options)), key=lambda i: (round(options[i].cost, 2), i)):
        if not any(_beats(k, options[i], before_rules, failing_now) for k in kept):
            kept.append(options[i])
    return [o for o in options if any(o is k for k in kept)]
