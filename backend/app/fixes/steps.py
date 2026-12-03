"""The plain-words lines a working fix round shows, made by code from tool calls and actions."""

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

from app.fixes.actions import FixAction, parse_actions
from app.fixes.answer import plain_action
from app.fixes.cards import MARKER_NAMES, _by, _m, _shift
from app.layout import Layout, Point

NEAR_MARKER_M = 6.0  # closer than this to a spawn or X, a place is named by it
MAX_NAMED = 3  # actions named in one line; the rest are counted

_COLUMNS = ("left", "middle", "right")
_ROWS = ("top", "middle", "bottom")


def place(point: Point, layout: Layout) -> str:
    """Where a point is, for a line: near a spawn or X, else the map's ninth ("top left")."""
    markers = layout.markers.model_dump()
    key = min(markers, key=lambda k: math.dist(markers[k], point))
    if math.dist(markers[key], point) <= NEAR_MARKER_M:
        return f"near {MARKER_NAMES[key]}"
    width, depth = layout.size_m
    col = min(2, max(0, int(point[0] / width * 3)))
    row = min(2, max(0, int(point[1] / depth * 3)))
    if (row, col) == (1, 1):
        return "the middle"
    if row == 1 or col == 1:
        return f"the {_ROWS[row] if col == 1 else _COLUMNS[col]}"
    return f"the {_ROWS[row]} {_COLUMNS[col]}"


def _centre(points: Sequence[Point]) -> Point:
    xs, ys = zip(*points, strict=True)
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def _cover(index: int, layout: Layout) -> str:
    """ "the cover in the top left", or "a cover" when the index is not on the map."""
    if 0 <= index < len(layout.covers):
        return f"the cover {_in(place(_centre(layout.covers[index].points), layout))}"
    return "a cover"


def _wall(index: int, layout: Layout) -> str:
    if 0 <= index < len(layout.walls):
        wall = layout.walls[index]
        return f"the wall {_in(place(_centre([wall.a, wall.b]), layout))}"
    return "a wall"


def _in(where: str) -> str:
    return where if where.startswith("near") else f"in {where}"


def _one(act: FixAction, layout: Layout) -> str:
    match act.action:
        case "move_spawn":
            x, y = getattr(layout.markers, f"spawn_{act.spawn}")
            return f"move spawn {act.spawn.upper()} {_shift(act.to[0] - x, act.to[1] - y)}"
        case "move_objective":
            x, y = layout.markers.objective
            return f"move X {_shift(act.to[0] - x, act.to[1] - y)}"
        case "add_cover":
            return f"add a {act.height} cover {_in(place(_centre(act.outline()), layout))}"
        case "move_cover":
            return f"move {_cover(act.index, layout)} {_by(*act.by)}"
        case "resize_cover":
            verb = "shrink" if act.factor < 1 else "grow"
            return f"{verb} {_cover(act.index, layout)} to {round(act.factor * 100)}%"
        case "set_cover_height":
            return f"make {_cover(act.index, layout)} {act.height}"
        case "add_wall":
            where = _in(place(_centre([act.a, act.b]), layout))
            return f"add a {_m(math.dist(act.a, act.b))} m wall {where}"
        case "shorten_wall":
            return f"shorten {_wall(act.index, layout)} by {_m(act.by_m)} m"
        case "open_gap":
            return f"open a {_m(act.width_m)} m gap in {_wall(act.index, layout)}"
        case "remove_cover":
            return f"remove {_cover(act.index, layout)}"
        case "remove_wall":
            return f"remove {_wall(act.index, layout)}"
    return "make a change"


def change_text(actions: Sequence[FixAction], layout: Layout) -> str:
    """A proposal in plain words: "move spawn B 4 m up, shrink the cover in the top left to 60%"."""
    named = [_one(a, layout) for a in actions[:MAX_NAMED]]
    if len(actions) > MAX_NAMED:
        named.append(f"{len(actions) - MAX_NAMED} more")
    return ", ".join(named)


def _point(x: Any, y: Any) -> Point | None:
    nums = (x, y)
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in nums):
        return None
    if not all(math.isfinite(v) for v in nums):
        return None
    return float(x), float(y)


def _sight_ends(args: Mapping[str, Any], layout: Layout) -> tuple[str, str] | None:
    a = _point(args.get("from_x"), args.get("from_y"))
    b = _point(args.get("to_x"), args.get("to_y"))
    return (place(a, layout), place(b, layout)) if a and b else None


def tool_line(name: str, args: Any, layout: Layout, round_no: int) -> str:
    """What one tool call of the agent checks, in words; never raises, never repeats model text."""
    try:
        return _tool_line(name, args if isinstance(args, Mapping) else {}, layout, round_no)
    except Exception:  # a line is a courtesy: the call itself is checked elsewhere
        return "Running a check"


def _tool_line(name: str, args: Mapping[str, Any], layout: Layout, round_no: int) -> str:
    match name:
        case "rule_check":
            try:
                raw = json.loads(args.get("actions", ""))
                actions = parse_actions(round_no, [plain_action(a) for a in raw])
            except Exception:  # a refused or unreadable change still counts as a check
                return "Checking one of the agent's ideas against the rules"
            return f"Checking: {change_text(actions, layout)}"
        case "line_of_sight":
            ends = _sight_ends(args, layout)
            return f"Checking: can {ends[0]} see {ends[1]}?" if ends else "Checking a line of sight"
        case "walking_distance":
            ends = _sight_ends(args, layout)
            return f"Measuring the walk from {ends[0]} to {ends[1]}" if ends else "Measuring a walk"
    return "Running a check"


WAIT = "waiting for its answer (usually 10 to 60 s)"  # one request can't be split into steps


def asking_line(again: bool) -> str:
    if again:
        return f"Asking the agent again with what the bots measured: {WAIT}"
    return f"Asking the agent for ideas: {WAIT}"


def thinking_line(final: bool) -> str:
    if final:
        return f"The agent is writing its proposals: {WAIT}"
    return f"The agent is reading the check: {WAIT}"


def idea_line(actions: Sequence[FixAction], layout: Layout) -> str:
    return f"Idea: {change_text(actions, layout)}"


def bots_line(phase: str, option: int | None, options: int, done: int, total: int) -> str:
    """The bots' line: `done` of `total` games played in the phase. `option` is the one in play
    when the options go one after another, None when they play side by side."""
    count = "1 option" if options == 1 else f"{options} options"
    retest = phase == "retest"
    if done >= total:
        return f"Re-test done: {count} played again" if retest else f"Bots have played {count}"
    if done == 0:
        if retest:
            return f"Playing the best {count} again on fresh seeds, sides swapped"
        how = "side by side" if option is None else "one after another"
        return f"Bots are playing {count} {how}"
    games = f"{done:,} of {total:,} rounds"
    if option is None:
        return (
            f"Re-test of {count} \u00b7 {games}"
            if retest
            else f"Bots playing {count} \u00b7 {games}"
        )
    name = "Re-test option" if retest else "Bots playing option"
    return f"{name} {option} of {options} \u00b7 {games}"
