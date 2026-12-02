"""A refused spawn, X or new cover or wall moved to the nearest spot validation accepts."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from math import dist, hypot, isfinite

from pydantic import ValidationError

from app.fixes.actions import (
    ActionRefused,
    AddCover,
    AddWall,
    FixAction,
    MoveObjective,
    MoveSpawn,
    apply_actions,
    check_round,
)
from app.fixes.config import load_config
from app.fixes.validate import (
    SpotRefused,
    check_change,
    check_spots,
)
from app.layout import Cover, Layout, Point, Wall
from app.rules.base import RuleContext, RuleResult, check
from app.rules.grid import WALL_THICKNESS_M, Grid, point_in_polygon
from app.rules.map_area import map_area
from app.rules.paths import walk_distance

_CFG = load_config()["validation"]
SNAP_MAX_M: float = _CFG["snap_max_m"]
_STEP_M = 0.1
_RULE_RUNS = 20  # spots per action that reach the rules check; past them, no snap
_EPS = 1e-6
_NOT_SPOT = "not a spot refusal"
_TOO_FAR = f"no valid spot within {SNAP_MAX_M:g} m"

Check = Callable[[Layout, Layout, list[RuleResult] | None], list[RuleResult]]


@dataclass(frozen=True)
class Snapped:
    """The proposal with its refused actions moved, the layout and rules after, and the note."""

    actions: list[FixAction]
    layout: Layout
    rules: list[RuleResult]
    asked: list[FixAction]
    why: dict[int, str]  # action index -> "off cover 1, to keep 2 m clear"

    @property
    def note(self) -> str:
        return self.note_for(self.actions)

    def note_for(self, actions: list[FixAction]) -> str:
        """What code moved in these actions (the snap or a variant of it), from the asked spots."""
        return "; ".join(
            f"{_m(dist(spot(self.asked[i]), spot(actions[i])))} m {why}"
            for i, why in self.why.items()
        )


def _m(value: float) -> str:
    return f"{round(value, 1) + 0.0:g}"


def spot(act: FixAction) -> Point:
    """Where an action puts its spawn, X, cover centre or wall middle."""
    if isinstance(act, MoveSpawn | MoveObjective):
        return act.to
    if isinstance(act, AddCover):
        xs, ys = zip(*act.outline(), strict=True)
        return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    assert isinstance(act, AddWall)
    return ((act.a[0] + act.b[0]) / 2, (act.a[1] + act.b[1]) / 2)


@cache
def _offsets() -> tuple[tuple[float, float, float], ...]:
    """Shifts on a 0.1 m grid within the bound, nearest first; ties by y, then x."""
    n = round(SNAP_MAX_M / _STEP_M)
    out = []
    for j in range(-n, n + 1):
        for i in range(-n, n + 1):
            dx, dy = i * _STEP_M, j * _STEP_M
            if 0 < (d := hypot(dx, dy)) <= SNAP_MAX_M + _EPS:
                out.append((round(d, 9), dy, dx))
    return tuple((dx, dy, d) for d, dy, dx in sorted(out))


def _r(value: float) -> float:
    return round(value, 6)


def _shifted(act: FixAction, dx: float, dy: float) -> FixAction | None:
    """The action moved by (dx, dy) as a whole; None when it leaves the action's own limits."""
    move = lambda p: (_r(p[0] + dx), _r(p[1] + dy))  # noqa: E731
    data = act.model_dump(exclude_none=True)
    match act:
        case MoveSpawn() | MoveObjective():
            data["to"] = move(act.to)
        case AddCover() if act.points is not None:
            data["points"] = [move(p) for p in act.points]
        case AddCover():
            data["centre"] = move(act.centre)
        case AddWall():
            data["a"], data["b"] = move(act.a), move(act.b)
    try:
        return type(act).model_validate(data)
    except ValidationError:
        return None


def _culprit(actions: list[FixAction], err: SpotRefused) -> int | None:
    """The action the refusal names: the last move of its marker, or the new cover or wall."""
    if err.kind != "keep_out":
        found = [
            i
            for i, a in enumerate(actions)
            if (isinstance(a, MoveSpawn) and f"spawn_{a.spawn}" == err.marker)
            or (isinstance(a, MoveObjective) and err.marker == "objective")
        ]
        return found[-1] if found else None
    shape = err.shape
    for i, a in enumerate(actions):
        if isinstance(shape, Cover) and isinstance(a, AddCover):
            if _same(a.outline(), shape.points):
                return i
        if isinstance(shape, Wall) and isinstance(a, AddWall):
            if _same([a.a, a.b], [shape.a, shape.b]) or _same([a.b, a.a], [shape.a, shape.b]):
                return i
    return None


def _same(ps: list[Point], qs: list[Point]) -> bool:
    return len(ps) == len(qs) and all(dist(p, q) < _EPS for p, q in zip(ps, qs, strict=True))


def _seg_gap(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2, 0), 1)
    return hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _outline_gap(p: Point, pts: list[Point]) -> float:
    if point_in_polygon(p[0], p[1], pts):
        return 0.0
    return min(_seg_gap(p, pts[i - 1], pts[i]) for i in range(len(pts)))


def _quick(before: Layout, act: FixAction, err: SpotRefused) -> Callable[[FixAction], bool]:
    """A cheap test every valid version of the action passes; the rest is validation's."""
    if isinstance(act, MoveSpawn | MoveObjective):
        key = f"spawn_{act.spawn}" if isinstance(act, MoveSpawn) else "objective"
        frm = getattr(before.markers, key)
        cap = _CFG["move_cap_fraction"] * max(before.size_m)
        half = WALL_THICKNESS_M / 2
        walls = [(w.a, w.b) for w in before.walls]
        covers = [c.points for c in before.covers]
        grid = Grid.from_layout(before)
        on_map = map_area(before, grid)
        width, depth = before.size_m

        def ok(version: FixAction) -> bool:
            p = version.to  # type: ignore[union-attr]
            if not (0 <= p[0] <= width and 0 <= p[1] <= depth):
                return False
            if hypot(p[0] - frm[0], p[1] - frm[1]) > cap + _EPS or not on_map[grid.cell_of(p)]:
                return False
            need = err.need - _EPS
            return all(_seg_gap(p, a, b) - half >= need for a, b in walls) and all(
                _outline_gap(p, c) >= need for c in covers
            )

        return ok
    markers = list(before.markers.model_dump().values())

    def clear(version: FixAction) -> bool:
        need = err.need - _EPS
        if isinstance(version, AddWall):
            return all(
                _seg_gap(m, version.a, version.b) - WALL_THICKNESS_M / 2 >= need for m in markers
            )
        return all(_outline_gap(m, version.outline()) >= need for m in markers)  # type: ignore[union-attr]

    return clear


def _nearest(
    before: Layout,
    round_no: int,
    actions: list[FixAction],
    i: int,
    err: SpotRefused,
    done: set[int],
    validate: Callable[[Layout], list[RuleResult]],
    asked_layout: Layout | None,
) -> tuple[list[FixAction], Layout | None, list[RuleResult] | SpotRefused] | None:
    """The nearest shift of action i that validation accepts, or that leaves only a spot refusal
    of another action still to move; None within the bound."""
    quick = _quick(before, actions[i], err)
    runs = 0
    for dx, dy, _ in _offsets():
        version = _shifted(actions[i], dx, dy)
        if version is None or not quick(version):
            continue
        trial = [*actions[:i], version, *actions[i + 1 :]]
        try:
            check_round(before, round_no, trial)
            after = apply_actions(before, round_no, trial)
            check_spots(before, after, asked_layout)
        except SpotRefused as later:
            if (j := _culprit(trial, later)) is not None and j != i and j not in done:
                return trial, None, later
            continue
        except ActionRefused:
            continue
        if runs >= _RULE_RUNS:
            return None
        runs += 1
        try:
            return trial, after, validate(after)
        except ActionRefused:
            continue
    return None


def snap(
    before: Layout,
    round_no: int,
    actions: list[FixAction],
    refused: ActionRefused,
    before_results: list[RuleResult] | None = None,
    check_fn: Check | None = None,
    asked: Layout | None = None,
) -> Snapped | str:
    """The proposal with each action refused for clearance, standing on a wall or cover, or
    keep-out moved to its nearest valid spot, or why not.

    The move is at most `snap_max_m`, walks round no wall, and leaves the same must rules failing
    as the proposal as asked. `check_fn` stands in for `check_change` as in `validated`."""
    results = before_results if before_results is not None else check(before)
    run = check_fn or (lambda b, a, r: check_change(b, a, r, asked))
    current, err, why = list(actions), refused, {}
    layout: Layout | None = None
    rules: list[RuleResult] = []
    while layout is None:
        if not isinstance(err, SpotRefused):
            return _NOT_SPOT
        i = _culprit(current, err)
        if i is None or i in why:
            return _NOT_SPOT
        found = _nearest(
            before,
            round_no,
            current,
            i,
            err,
            set(why),
            lambda after: run(before, after, results),
            asked,
        )
        if found is None:
            return _TOO_FAR
        current, layout, got = found
        why[i] = (
            f"off {err.name}" if err.kind == "on" else f"away from {err.name}"
        ) + f", to keep {err.need:g} m clear"
        if isinstance(got, SpotRefused):
            err = got
        else:
            rules = got
    grid = RuleContext(before).map_grid
    for i in why:
        a, b = spot(actions[i]), spot(current[i])
        walk, line = walk_distance(grid, a, b), dist(a, b)
        if not isfinite(walk) or walk > 1.5 * line + 1.0 + _EPS:
            shown = "no walk" if not isfinite(walk) else f"walk {_m(walk)} m"
            return f"the nearest valid spot is behind a wall ({shown} for {_m(line)} m)"
    as_asked = _failing(check(apply_actions(before, round_no, actions)))
    if (now := _failing(rules)) != as_asked:
        return f"the nearest valid spot changes the failing must rules: {as_asked} → {now}"
    return Snapped(current, layout, rules, list(actions), why)


def _failing(results: list[RuleResult]) -> list[int]:
    return sorted(r.id for r in results if r.kind == "must" and not r.passed)
