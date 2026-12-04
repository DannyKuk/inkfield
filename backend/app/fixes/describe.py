"""The map as text for the proposer: built from numbers only, deterministic, size-capped."""

import sys
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from itertools import product
from math import ceil, dist, isfinite
from typing import Any

import numpy as np
from pydantic import ValidationError

from app.fixes.actions import MAX_COVER_POINTS, ActionRefused, lengthened
from app.fixes.config import load_config
from app.fixes.validate import check_change
from app.layout import Layout, Point, Wall, over_a_cap
from app.rules.base import RuleContext, RuleResult, load_rules
from app.rules.gaps import Index, Obstacle, build_index, obstacles, to_edge
from app.rules.grid import CELL_M, WALL_THICKNESS_M, Grid, point_in_polygon
from app.rules.paths import distance_field
from app.rules.rule_passage_width import held

MAX_CHARS = 12000  # the whole text, about 3k tokens
MAX_GRID = 60  # characters per side of the ASCII grid
GRID_STEPS_M = (2.0, 2.5, 5.0, 10.0, 20.0, 50.0)  # each divides into 10 m ticks
KILL_BLOCK_CELLS = 2  # kill-zone cells per block side
TOP_ZONES = 5
MAX_FAILING = 20
MAX_PASSING = 30
MAX_OUTSIDE = 10
MAX_ACTIONS = 6  # shown per proposal
MAX_LOCATIONS = 3
MAX_POINTS = MAX_COVER_POINTS  # of a cover shape
KINDS = {"must", "suggest"}
UNITS = {"m", "s", "%", "m²", "can see"}  # a rule's unit comes from its own module or from here
ACTION_KINDS = {
    "move_spawn",
    "move_objective",
    "add_cover",
    "move_cover",
    "resize_cover",
    "set_cover_height",
    "add_wall",
    "shorten_wall",
    "open_gap",
    "remove_cover",
    "remove_wall",
}
WORDS = {"a", "b", "low", "full"}  # the only text an action parameter may carry
PARAM_KEYS = {
    "spawn", "to", "points", "centre", "size", "height", "index", "by", "factor",
    "a", "b", "end", "by_m", "at_m", "width_m",
}  # fmt: skip

CUT = "\n(cut)"
WALLS_TITLE = f"Walls (centre lines, {WALL_THICKNESS_M:g} m thick)"
SCREEN_M = load_config()["validation"]["keep_out_m"] + 1.0  # just past a spawn's keep-out
MAX_COVER_SIDE_M = load_config()["add_cover"]["max_side_m"]
MAX_WALL_M = load_config()["add_wall"]["max_length_m"]
MIN_WALL_M = load_config()["add_wall"]["min_length_m"]
MIN_ALONE_M = load_config()["wall_piece"]["alone_min_length_m"]
REFUSED = "a screen there would leave a narrow passage or be refused by validation"

RuleNames = dict[int, tuple[str, str | None]]
Line = list[Point]  # a screen: its points in order, a straight piece between each two


def describe_map(
    layout: Layout,
    check: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    playtest: Mapping[str, Any] | None = None,
    proposals: Sequence[Mapping[str, Any]] = (),
) -> str:
    """Text for the proposer. `check`: the rules report or its list of rules; `playtest`: the
    playtest report; `proposals`: earlier ones, oldest first, each {"round", "actions", "check",
    "playtest"} with the measured results of that proposal (missing: not played)."""
    ctx = RuleContext(layout.model_copy(update={"theme": None}))  # the text never reads it
    head, grid = _head(layout, ctx), _grid(layout, ctx)
    rules = [*_rules(_rules_of(check)), *_camping(ctx, _results(check)), *_cover_sides(layout)]
    body = [*rules, *_playtest(playtest)]
    room = MAX_CHARS - _size([*head, *grid, *body]) - 200
    earlier = _fit_groups(_proposals(_items(proposals)), "Earlier proposals", room // 2)
    room -= _size(earlier)
    covers = _fit(_covers(layout), "Covers", room // 2)
    walls = _fit(_walls(layout), WALLS_TITLE, room - _size(covers))
    text = "\n".join([*head, *grid, *walls, *covers, *body, *earlier])
    if len(text) <= MAX_CHARS:
        return text
    return text[: max(0, MAX_CHARS - len(CUT))].rsplit("\n", 1)[0] + CUT


def _size(lines: list[str]) -> int:
    return sum(len(line) + 1 for line in lines)


def _fit(lines: list[str], title: str, room: int) -> list[str]:
    """The title and the first lines that fit `room` characters; the rest are counted."""
    if not lines:
        return []
    out, used = [f"{title}:"], len(title) + 2 + 40  # space for the "more" line
    for i, line in enumerate(lines):
        if used + len(line) + 1 > room:
            return [*out, f"  ... {len(lines) - i} more not shown"]
        out.append(line)
        used += len(line) + 1
    return out


def _fit_groups(groups: list[list[str]], title: str, room: int) -> list[str]:
    """Whole groups from the newest back that fit `room`; the older ones are counted."""
    if not groups:
        return []
    kept, used = [], len(title) + 2 + 40
    for group in reversed(groups):
        if used + _size(group) > room:
            break
        kept.append(group)
        used += _size(group)
    out = [f"{title}:"]
    if len(kept) < len(groups):
        out.append(f"  ... {len(groups) - len(kept)} older not shown")
    return out + [line for group in reversed(kept) for line in group]


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)  # a huge int cannot be one
    except OverflowError:
        return None
    return number if isfinite(number) else None


def _f(value: Any) -> str:
    """A number as short text; "?" for anything else."""
    n = _num(value)
    return "?" if n is None else f"{round(n, 1) + 0.0:g}"


def _pct(value: Any) -> str:
    n = _num(value)
    return "?" if n is None or not isfinite(n * 100) else f"{round(n * 100, 1) + 0.0:g}%"


def _pt(point: Any) -> str:
    return f"({_f(point[0])}, {_f(point[1])})"


def _is_point(p: Any) -> bool:
    return (
        isinstance(p, Sequence)
        and not isinstance(p, str)
        and len(p) == 2
        and all(_num(v) is not None for v in p)
    )


def _word(value: Any, allowed: set[str]) -> str | None:
    """The value if it is one of the allowed words, else None (never fails on odd types)."""
    return value if isinstance(value, str) and value in allowed else None


def _is_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value < 1000


def _items(value: Any) -> list[Any]:
    return list(value) if isinstance(value, Sequence) and not isinstance(value, str) else []


def _head(layout: Layout, ctx: RuleContext) -> list[str]:
    width, depth = layout.size_m
    m = layout.markers
    lines = [
        f"Map {_f(width)} x {_f(depth)} m, origin top-left, x right, y down.",
        f"Spawn A {_pt(m.spawn_a)}, spawn B {_pt(m.spawn_b)}, objective X {_pt(m.objective)}.",
    ]
    walks = [f"{n} {_f(r.length_m)} m" for n, r in ctx.main_routes.items() if r is not None]
    if walks:
        lines.append("Shortest walk to X: " + ", ".join(walks))
    if layout.outside:
        shown = ", ".join(_pt(p) for p in layout.outside[:MAX_OUTSIDE])
        extra = len(layout.outside) - MAX_OUTSIDE
        lines.append(f"Marked outside the map: {shown}" + (f", {extra} more" if extra > 0 else ""))
    return lines


def _step_cells(layout: Layout) -> int:
    longest = max(layout.size_m)
    step = next((s for s in GRID_STEPS_M if longest / s <= MAX_GRID), None)
    return round((step or ceil(longest / MAX_GRID / 100) * 100) / CELL_M)


def _any_block(mask: np.ndarray, k: int) -> np.ndarray:
    """For each k x k block of cells: is any cell True?"""
    rows, cols = mask.shape
    padded = np.zeros((ceil(rows / k) * k, ceil(cols / k) * k), bool)
    padded[:rows, :cols] = mask
    return padded.reshape(padded.shape[0] // k, k, padded.shape[1] // k, k).any(axis=(1, 3))


def _grid(layout: Layout, ctx: RuleContext) -> list[str]:
    k = _step_cells(layout)
    step_m = k * CELL_M
    full = [c for c in layout.covers if c.height == "full"]
    low = [c for c in layout.covers if c.height == "low"]
    solid = Grid.from_layout(layout.model_copy(update={"covers": full}))
    soft = Grid.from_layout(layout.model_copy(update={"walls": [], "covers": low}))
    full_b, low_b = _any_block(solid.blocked, k), _any_block(soft.blocked, k)
    rows, cols = full_b.shape
    chars = np.full((rows, cols), ".", dtype="<U1")
    chars[~_any_block(ctx.on_map, k)] = "~"
    chars[low_b] = "c"
    chars[full_b] = "#"
    m = layout.markers
    held: dict[tuple[int, int], list[str]] = {}
    for letter, point in (("A", m.spawn_a), ("B", m.spawn_b), ("X", m.objective)):
        r, c = solid.cell_of(point)
        cell = (min(r // k, rows - 1), min(c // k, cols - 1))
        chars[cell] = letter
        held.setdefault(cell, []).append(letter)
    labels = [_f(r * step_m) for r in range(rows)]
    label = max(len(text) for text in labels)
    ticks = "".join(
        str(int(c * step_m // 10) % 10) if (c * k) % 20 == 0 else " " for c in range(cols)
    )
    out = [
        f"Grid, {_f(step_m)} m per character: # wall or full cover, c low cover, . open, "
        "~ outside the map.",
        f"{'x':>{label}} {ticks}".rstrip() + "  (tens of m)",
    ]
    out += [f"{labels[r]:>{label}} " + "".join(chars[r]) for r in range(rows)]
    for letters in held.values():
        if len(letters) > 1:  # the last one is drawn
            names = ", ".join(letters[:-1]) + f" and {letters[-1]}"
            out.append(f"{names} share one grid cell, shown as {letters[-1]}.")
    return out


def _walls(layout: Layout) -> list[str]:
    return [f"  wall {i}: {_pt(w.a)} -> {_pt(w.b)}" for i, w in enumerate(layout.walls)]


def _box_centre(points: Sequence[Point]) -> Point:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def _nearer_spawn(layout: Layout, point: Point) -> tuple[str, float]:
    m = layout.markers
    a, b = dist(point, m.spawn_a), dist(point, m.spawn_b)
    return ("A", a) if a <= b else ("B", b)


def _cover_sides(layout: Layout) -> list[str]:
    """How much cover lies nearer each spawn, by straight line from the cover's centre."""
    counts = {side: {"low": 0, "full": 0} for side in "AB"}
    for c in layout.covers:
        counts[_nearer_spawn(layout, _box_centre(c.points))[0]][c.height] += 1
    parts = []
    for side, n in counts.items():
        kinds = ", ".join(f"{n[h]} {h}" for h in ("low", "full") if n[h])
        parts.append(f"nearer spawn {side} {kinds or 'none'}")
    return ["Cover by side: " + "; ".join(parts) + "."]


def _results(check: Any) -> list[RuleResult] | None:
    """The caller's rules results as validation takes them, when they are every rule's."""
    rules = check.get("rules") if isinstance(check, Mapping) else check
    try:
        results = [RuleResult(**r) for r in _items(rules)]
        complete = sorted(r.id for r in results) == list(load_rules())
    except TypeError:
        return None
    return results if complete else None


def _camping(ctx: RuleContext, before: list[RuleResult] | None = None) -> list[str]:
    """Where rule 3 fails: spots that see a spawn and that the enemy walks to too soon."""
    cfg = ctx.section("spawn_camping")
    m = ctx.layout.markers
    spawns = {"A": m.spawn_a, "B": m.spawn_b}
    if ctx.unplaced(a=m.spawn_a, b=m.spawn_b):
        return []
    grid, out = ctx.map_grid, []
    settle = _Screens(ctx, before).settle
    for victim, enemy in (("A", "B"), ("B", "A")):
        seen = ctx.sight.visible_cells(spawns[victim], grid) & grid.walkable
        seconds = distance_field(grid, spawns[enemy]) / cfg["speed_m_s"]
        rows, cols = np.nonzero(seen & (np.round(seconds, 1) < cfg["min_seconds"]))
        if not len(rows):
            continue
        cells = zip(rows, cols, strict=True)
        spots = np.array([grid.centre_of((int(r), int(c))) for r, c in cells])
        (x0, y0), (x1, y1) = spots.min(axis=0), spots.max(axis=0)
        area = len(spots) * grid.cell_m**2
        out.append(
            f"  spawn {victim}: {len(spots)} spots ({_f(area)} m²) in x {_f(x0)}-{_f(x1)}, "
            f"y {_f(y0)}-{_f(y1)} see it; spawn {enemy} walks there in under "
            f"{_f(cfg['min_seconds'])} s"
        )
        out.append(_view(spawns[victim], spots, victim, grid.cell_m, settle))
    return ["Spawn camping spots (rule 3):", *out] if out else []


def _view(
    spawn: Point,
    spots: np.ndarray,
    name: str,
    cell_m: float,
    settle: Callable[[Line], Line | None] = list,
) -> str:
    """The narrowest angle from the spawn that holds every spot, and where a screen closes it;
    `settle` gives the screen validation accepts, or None."""
    offsets = spots - np.asarray(spawn)
    near = max(float(np.hypot(*offsets.T).min()), cell_m)
    angles = np.sort(np.arctan2(offsets[:, 1], offsets[:, 0]))
    gaps = np.diff(np.append(angles, angles[0] + 2 * np.pi))
    widest = int(np.argmax(gaps))
    pad = np.arctan(cell_m / 2 / near)  # a spot is a cell, not a point
    start = angles[(widest + 1) % len(angles)] - pad
    width = 2 * np.pi - gaps[widest] + 2 * pad
    degrees = _f(np.degrees(width))
    wide = f"    they span {degrees}° around spawn {name}: move a spawn, or use several walls"
    if width >= np.pi * 2 / 3:
        return wide
    # A straight screen hides a spot only if the spot lies beyond it along the view's middle.
    middle = start + width / 2
    ahead = offsets @ np.array([np.cos(middle), np.sin(middle)]) - cell_m / 2
    if ahead.min() <= SCREEN_M:
        return f"    some are nearer spawn {name} than a screen {_f(SCREEN_M)} m out: move a spawn"
    reach = SCREEN_M / np.cos(width / 2)  # the screen's middle stays SCREEN_M from the spawn
    ends = [
        (spawn[0] + reach * np.cos(a), spawn[1] + reach * np.sin(a)) for a in (start, start + width)
    ]
    length = dist(*ends)
    if length > MAX_WALL_M:
        return wide
    straight = [_tenth(p) for p in ends]  # checked as printed
    line = settle(straight)
    if line is None:
        return f"    they lie in a {degrees}° view from spawn {name}; {REFUSED}: move a spawn"
    if line != straight:
        length = _length(line)
        if length > MAX_WALL_M:
            return wide
    too_long = length > MAX_COVER_SIDE_M
    longer = f"; longer than a cover's {_f(MAX_COVER_SIDE_M)} m" if too_long else ""
    pieces = f" in {len(line) - 1} straight pieces" if len(line) > 2 else ""
    then = "".join(f", then to {_pt(p)}" for p in line[2:])
    return (
        f"    they lie in a {degrees}° view from spawn {name}; a screen from {_pt(line[0])} to "
        f"{_pt(line[1])}{then} ({_f(length)} m{pieces}, {_f(SCREEN_M)} m from it{longer}) "
        "covers that view"
    )


def _tenth(p: Any) -> Point:
    return round(float(p[0]), 1) + 0.0, round(float(p[1]), 1) + 0.0


def _length(line: Line) -> float:
    return sum(dist(p, q) for p, q in zip(line, line[1:], strict=False))


class _Screens:
    """Checks a suggested screen as validation checks a fix, drawn as walls at any length."""

    def __init__(self, ctx: RuleContext, before: list[RuleResult] | None = None):
        self.ctx = ctx
        self._before = before
        self._index: Index | None = None

    def settle(self, line: Line) -> Line | None:
        """The screen as given, else the first run-on that passes; None when every one is refused.
        When every run-on is longer than a wall may be, the first comes back unchecked. A lone
        one-piece screen under the alone minimum is grown to it first, as a round grows it."""
        line = self._grown(line)
        if self.passes(line):
            return line
        options = _run_ons(line, self.index, self.ctx.section("passage_width"))
        fits = [o for o in options if _length(o) <= MAX_WALL_M]
        if options and not fits:
            return options[0]
        return next((o for o in fits if self.passes(o)), None)

    def _grown(self, line: Line) -> Line:
        walls = [(w.a, w.b) for w in self.ctx.layout.walls]
        wall = (line[0], line[1])
        if len(line) != 2 or lengthened(wall, walls) == wall:
            return line
        to_m = MIN_ALONE_M
        while True:  # the printed tenths must still reach the minimum
            ends = [_tenth(p) for p in lengthened(wall, walls, to_m)]
            if dist(*ends) >= MIN_ALONE_M - 1e-9:
                return ends
            to_m += 0.1

    def passes(self, line: Line) -> bool:
        layout = self.ctx.layout
        walls = [*layout.walls, *(Wall(a=p, b=q) for p, q in zip(line, line[1:], strict=False))]
        if over_a_cap(walls, layout.covers) is not None:
            return False  # as the add_wall actions would be refused
        if self._before is None:
            self._before = [fn(self.ctx) for fn in load_rules().values()]
        try:
            check_change(layout, layout.model_copy(update={"walls": walls}), self._before)
        except ActionRefused, ValidationError:
            return False
        return True

    @property
    def index(self) -> Index:
        if self._index is None:
            self._index = build_index(obstacles(held(self.ctx)))  # open edges as rule 9 sees them
        return self._index


def _run_ons(line: Line, index: Index, cfg: Mapping[str, Any]) -> list[Line]:
    """The screen with each end that leaves a slit run on to that obstacle, straight-on choices
    first: straight on where the line continued meets it, else a second piece to its nearest
    point (at least a wall's minimum length). None when an end has neither."""
    first: list[tuple[Point, bool] | None] = [None]
    last: list[tuple[Point, bool] | None] = [None]
    for at_start, choices in ((True, first), (False, last)):
        end, back = (line[0], line[1]) if at_start else (line[-1], line[-2])
        item = _slit(index, end, cfg["min_width_m"], cfg["closed_below_m"])
        if item is None:
            continue
        choices.clear()
        length = dist(end, back)
        way = ((end[0] - back[0]) / length, (end[1] - back[1]) / length)
        if (hit := _ahead(item, end, way)) is not None:
            choices.append((_tenth((end[0] + way[0] * hit, end[1] + way[1] * hit)), False))
        near = _tenth(min(to_edge(*end, e) for e in item.edges)[1:])
        if dist(end, near) >= MIN_WALL_M and (near, False) not in choices:
            choices.append((near, True))
    if first == last == [None]:
        return []
    out = []
    for start, stop in product(first, last):
        new = list(line)
        if start is not None:
            new = [start[0], *new] if start[1] else [start[0], *new[1:]]
        if stop is not None:
            new = [*new, stop[0]] if stop[1] else [*new[:-1], stop[0]]
        out.append(new)
    return out


def _slit(index: Index, end: Point, min_m: float, shut_m: float) -> Obstacle | None:
    """The nearest wall or cover that the end leaves a gap to that rule 9 calls narrow."""
    found = []
    for item in index.items:
        x, y = np.float64(end[0]), np.float64(end[1])
        if item.polygon is not None and bool(point_in_polygon(x, y, item.polygon)):
            continue
        gap = min(to_edge(*end, e)[0] for e in item.edges) - item.radius - WALL_THICKNESS_M / 2
        if shut_m <= round(gap, 1) < min_m:
            found.append((gap, item))
    return min(found, key=lambda f: f[0])[1] if found else None


def _ahead(item: Obstacle, start: Point, way: Point) -> float | None:
    """How far along `way` to the obstacle's centre line or outline, if the ray gets there."""
    best = None
    for x0, y0, x1, y1 in item.edges:
        ex, ey = x1 - x0, y1 - y0
        den = way[0] * ey - way[1] * ex
        if abs(den) < 1e-12:
            continue
        t = ((x0 - start[0]) * ey - (y0 - start[1]) * ex) / den
        u = ((x0 - start[0]) * way[1] - (y0 - start[1]) * way[0]) / den
        if t >= 0 and 0 <= u <= 1 and (best is None or t < best):
            best = t
    return best


def _covers(layout: Layout) -> list[str]:
    out = []
    for i, c in enumerate(layout.covers):
        xs, ys = {p[0] for p in c.points}, {p[1] for p in c.points}
        if len(c.points) == 4 and len(xs) == 2 and len(ys) == 2:
            shape = f"x {_f(min(xs))}-{_f(max(xs))}, y {_f(min(ys))}-{_f(max(ys))}"
        else:
            shape = "points " + " ".join(_pt(p) for p in c.points[:MAX_POINTS])
            if len(c.points) > MAX_POINTS:
                shape += f" ... {len(c.points)} in all"
        side, metres = _nearer_spawn(layout, _box_centre(c.points))
        out.append(f"  cover {i}: {c.height}, {shape}; {_f(metres)} m from spawn {side}")
    return out


def _rules_of(check: Any) -> list[Mapping[str, Any]]:
    rules = check.get("rules") if isinstance(check, Mapping) else check
    first: dict[int, Mapping[str, Any]] = {}
    for r in _items(rules):
        if isinstance(r, Mapping) and _is_id(r.get("id")):
            first.setdefault(r["id"], r)  # a repeated id: the first one counts
    return [first[i] for i in sorted(first)]


@cache
def _rule_names() -> RuleNames:
    """Name and unit of each rule, read from the rule's own module and never from the results."""
    found = {}
    for rule_id, fn in load_rules().items():
        module = sys.modules[fn.__module__]
        found[rule_id] = (getattr(module, "NAME", ""), getattr(module, "UNIT", None))
    return found


def _rule_text(rule: Mapping[str, Any]) -> str:
    name, unit = _rule_names().get(rule["id"], ("", None))
    unit = unit or _word(rule.get("unit"), UNITS)
    kind = _word(rule.get("kind"), KINDS) or "?"
    text = f"rule {rule['id']}" + (f" {name}" if name else "") + f" ({kind})"
    if _num(rule.get("value")) is None:
        return text + ": could not be measured"
    suffix = "" if not unit else unit if unit == "%" else f" {unit}"
    text += f": {_f(rule['value'])}{suffix}"
    if _num(rule.get("threshold")) is not None:
        text += f", threshold {_f(rule['threshold'])}{suffix}"
    points = [p for p in _items(rule.get("location")) if _is_point(p)][:MAX_LOCATIONS]
    return text + (" at " + " ".join(_pt(p) for p in points) if points else "")


def _rules(rules: list[Mapping[str, Any]]) -> list[str]:
    if not rules:
        return []
    failing = [r for r in rules if r.get("passed") is False]
    passing = [str(r["id"]) for r in rules if r.get("passed") is True]
    out = ["Failing rules:" if failing else "Failing rules: none"]
    out += [f"  {_rule_text(r)}" for r in failing[:MAX_FAILING]]
    if len(failing) > MAX_FAILING:
        out.append(f"  ... {len(failing) - MAX_FAILING} more")
    if passing:
        extra = len(passing) - MAX_PASSING
        out.append("Passing rules: " + ", ".join(passing[:MAX_PASSING]))
        out[-1] += f" and {extra} more" if extra > 0 else ""
    return out


def _kill_zones(zones: Mapping[str, Any], total: float) -> list[str]:
    cell = _num(zones.get("cell_m"))
    try:
        grid = np.array(zones.get("counts"), dtype=np.int64)
    except TypeError, ValueError, OverflowError:
        return []
    if cell is None or cell <= 0 or total <= 0 or grid.ndim != 2 or grid.size == 0:
        return []
    k = KILL_BLOCK_CELLS
    rows, cols = ceil(grid.shape[0] / k), ceil(grid.shape[1] / k)
    padded = np.zeros((rows * k, cols * k), np.int64)
    padded[: grid.shape[0], : grid.shape[1]] = np.maximum(grid, 0)
    blocks = padded.reshape(rows, k, cols, k).sum(axis=(1, 3))
    hot = sorted(
        ((int(blocks[r, c]), r, c) for r, c in zip(*np.nonzero(blocks), strict=True)),
        key=lambda t: (-t[0], t[1], t[2]),
    )[:TOP_ZONES]
    side = k * cell
    return [
        f"  around ({_f((c + 0.5) * side)}, {_f((r + 0.5) * side)}) m: {_f(100 * n / total)}% "
        "of kills"
        for n, r, c in hot
    ]


def _playtest(report: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(report, Mapping):
        return []
    normal, swapped = report.get("normal"), report.get("swapped")
    if not isinstance(normal, Mapping) or not isinstance(swapped, Mapping):
        return []
    rounds = _num(report.get("rounds"))
    out = ["Playtest" + (f", {_f(rounds)} bot rounds per arrangement" if rounds else "") + ":"]
    if report.get("capped") is True:
        out.append(f"  Stopped at the bots' time budget; {_timeouts(normal, swapped)}.")
    ci = report.get("spawn_a_win_ci95")
    ci_text = f" (95% CI {_pct(ci[0])}-{_pct(ci[1])})" if _is_point(ci) else ""
    out += [
        f"  Spawn A's side wins {_pct(report.get('spawn_a_win_rate'))}{ci_text}; 50% is fair.",
        f"  Team A at spawn A wins {_pct(normal.get('a_win_rate'))}, "
        f"with the sides swapped {_pct(swapped.get('a_win_rate'))}.",
    ]
    if isinstance(report.get("fair"), bool):
        out.append(f"  All three shares within 45-55%: {'yes' if report['fair'] else 'no'}.")
    near = _num(report.get("near_x_m")) or 8.0
    out.append(
        f"  First contact after {_f(report.get('first_contact_s'))} s, round "
        f"{_f(report.get('round_s'))} s, {_pct(report.get('kills_near_x'))} of kills within "
        f"{_f(near)} m of X."
    )
    kills = [_num(normal.get("kills")), _num(swapped.get("kills"))]
    zones = report.get("kill_zones")
    if isinstance(zones, Mapping) and None not in kills:
        top = _kill_zones(zones, sum(k for k in kills if k is not None))
        if top:
            out += ["Kill zones:", *top]
    return out


def _timeouts(normal: Mapping[str, Any], swapped: Mapping[str, Any]) -> str:
    """How many of the rounds played ran to the time limit (a draw, left out of the shares)."""
    ends = [side.get("endings") for side in (normal, swapped)]
    if not all(isinstance(e, Mapping) for e in ends):
        return "draws unknown"
    played = sum(_num(v) or 0 for e in ends for v in e.values())
    timeouts = sum(_num(e.get("timeout")) or 0 for e in ends)
    return f"{_f(timeouts)} of {_f(played)} rounds ran to the time limit (draws)"


def _proposals(proposals: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    groups = []
    for i, proposal in enumerate(proposals, 1):
        if not isinstance(proposal, Mapping):
            continue
        rnd = proposal.get("round")
        actions = _items(proposal.get("actions"))
        group = [f"  proposal {i}" + (f" (round {rnd}):" if _is_id(rnd) else ":")]
        group += [f"    {_action(a)}" for a in actions[:MAX_ACTIONS]]
        if len(actions) > MAX_ACTIONS:
            group.append(f"    ... {len(actions) - MAX_ACTIONS} more actions")
        groups.append([*group, "    " + _result(proposal)])
    return groups


def _action(action: Any) -> str:
    if not isinstance(action, Mapping):
        return "unknown action"
    kind = action.get("action")
    parts = [_word(kind, ACTION_KINDS) or "unknown action"]
    for key in sorted(k for k in action if k in PARAM_KEYS):
        if (value := _param(action[key])) is not None:
            parts.append(f"{key}={value}")
    return " ".join(parts)


def _param(value: Any) -> str | None:
    if isinstance(value, str):
        return _word(value, WORDS)
    if _num(value) is not None:
        return _f(value)
    items = _items(value)
    if 0 < len(items) <= MAX_POINTS:
        inner = [_param(v) for v in items]
        if None not in inner:
            return "(" + ", ".join(i for i in inner if i is not None) + ")"
    return None


def _result(proposal: Mapping[str, Any]) -> str:
    rules, play = _rules_of(proposal.get("check")), proposal.get("playtest")
    parts = []
    if rules:
        failing = [r for r in rules if r.get("passed") is False]
        ids = ", ".join(str(r["id"]) for r in failing) or "none"
        parts.append(f"failing rules {ids}")
    if isinstance(play, Mapping) and isinstance(play.get("normal"), Mapping):
        parts.append(
            f"spawn A's side wins {_pct(play.get('spawn_a_win_rate'))}, "
            f"kills near X {_pct(play.get('kills_near_x'))}"
        )
        if isinstance(play.get("fair"), bool):
            parts.append("fair" if play["fair"] else "not fair")
        if play.get("capped") is True and isinstance(play.get("swapped"), Mapping):
            parts.append(
                f"stopped at the bots' time budget, {_timeouts(play['normal'], play['swapped'])}"
            )
    return "result: " + "; ".join(parts) if parts else "result: not played"
