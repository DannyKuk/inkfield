"""The random proposer: draws valid changes by a fixed prior, no model; a seed fixes the draws."""

import math
import random
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field

import numpy as np

from app.fixes.actions import (
    MAX_ACTIONS,
    ROUND_KINDS,
    ActionRefused,
    FixAction,
    apply_actions,
    check_round,
    parse_actions,
    removed_covers,
    settle_cuts,
    settle_new_walls,
)
from app.fixes.answer import PROPOSALS, Proposal, RoundLimits
from app.fixes.config import load_config
from app.fixes.overlap import trim_new_walls
from app.fixes.propose import Proposed
from app.fixes.snap import ROUND_RULE_RUNS, SPOT_CHECKS
from app.fixes.validate import check_no_regression, check_spots
from app.layout import Layout, Point
from app.rules.base import RuleResult, check
from app.rules.grid import Grid
from app.rules.map_area import map_area

_CONFIG = load_config()
_DRAW = _CONFIG["random_proposer"]
GRID_M: float = _DRAW["grid_m"]
FLOOR_M: float = _DRAW["floor_m"]
WEIGHTS: tuple[float, ...] = tuple(_DRAW["action_weights"])
_RESIZE_STEP: float = _DRAW["resize_step"]
_RESIZE_BY: tuple[float, float] = tuple(_DRAW["resize_by"])  # type: ignore[assignment]
_SIDE = _CONFIG["add_cover"]
_WALL = _CONFIG["add_wall"]
_GAP = _CONFIG["open_gap"]
_SPAWNS = ("a", "b")
_COVER_KINDS = ("move_cover", "resize_cover", "set_cover_height", "remove_cover")
_WALL_KINDS = ("shorten_wall", "open_gap", "remove_wall")
_EPS = 1e-9
EMPTY_SLOT = "no valid draw"
RULES_USED_UP = "rules_budget"  # the reason counted for a draw that could not be checked


@dataclass(frozen=True)
class Drawn(Proposed):
    """A call's draws: `Proposed` as the round reads it, plus what the eval logs."""

    draws: int = 0
    refused_draws: dict[str, int] = field(default_factory=dict)  # draws refused, by reason code
    empty_slots: int = 0
    rule_runs: int = 0  # rules checks spent, the accepted draws' too


def call_seed(base: int, round_no: int, call: int) -> int:
    """A call's seed from the run's base (10,000 per case plus 1,000 per repeat)."""
    return base + 100 * round_no + 10 * call


class _NoDraw(Exception):
    """An action that can't be formed on this layout."""


class _Dice:
    """The draws, built on `random()` alone so a seed means the same on every Python."""

    def __init__(self, seed: int) -> None:
        self._rng = random.Random(seed)

    def unit(self) -> float:
        return self._rng.random()

    def pick[T](self, items: Sequence[T]) -> T:
        return items[min(int(self.unit() * len(items)), len(items) - 1)]

    def weighted(self, weights: Sequence[float]) -> int:
        at, total = self.unit() * sum(weights), 0.0
        for i, w in enumerate(weights):
            total += w
            if at < total:
                return i
        return len(weights) - 1

    def length(self, lo: float, hi: float) -> float:
        """Log-uniform from `lo` to `hi` on the grid; _NoDraw when the range holds nothing."""
        top = math.floor(hi / GRID_M + _EPS) * GRID_M
        if top < lo - _EPS:
            raise _NoDraw
        x = math.exp(math.log(lo) + self.unit() * (math.log(top) - math.log(lo)))
        return min(max(round(x, 1), lo), round(top, 1))

    def turn(self) -> tuple[float, float]:
        angle = self.unit() * 2 * math.pi
        return math.cos(angle), math.sin(angle)


def _at(start: Point, d: float, direction: tuple[float, float]) -> list[float]:
    return [round(start[0] + d * direction[0], 2), round(start[1] + d * direction[1], 2)]


def _wall_length(wall) -> float:
    return math.hypot(wall.b[0] - wall.a[0], wall.b[1] - wall.a[1])


class _Drawer:
    def __init__(self, layout: Layout, round_no: int, limits: RoundLimits, dice: _Dice) -> None:
        self.layout, self.round_no, self.dice = layout, round_no, dice
        self.cap = limits.move_cap_fraction * max(layout.size_m)
        self._open: np.ndarray | None = None
        self._grid = Grid.from_layout(layout)
        self.lengths = [_wall_length(w) for w in layout.walls]

    @property
    def open_cells(self) -> np.ndarray:
        """(n, 2) rows and columns of the floor cells of the map area with no wall or cover."""
        if self._open is None:
            grid = self._grid
            self._open = np.argwhere(map_area(self.layout, grid) & grid.walkable)
        return self._open

    def _floor_spot(self) -> list[float]:
        cells = self.open_cells
        row, col = cells[min(int(self.dice.unit() * len(cells)), len(cells) - 1)]
        x, y = self._grid.centre_of((int(row), int(col)))
        return [x, y]

    def _can(self, kind: str) -> bool:
        layout = self.layout
        if kind in _COVER_KINDS:
            return bool(layout.covers)
        if kind in ("add_cover", "add_wall"):
            return len(self.open_cells) > 0
        if kind == "remove_wall":
            return bool(layout.walls)
        if kind in _WALL_KINDS:  # a cut leaves two pieces of at least the floor
            return any(n >= 2 * FLOOR_M - _EPS for n in self.lengths)
        return True

    def count(self) -> int:
        """1, 2 or 3 actions by the prior, cut to the round's most."""
        most = {1: len(_SPAWNS), 2: 1}.get(self.round_no, MAX_ACTIONS)
        return min(1 + self.dice.weighted(WEIGHTS), most)

    def actions(self) -> list[dict]:
        n = self.count()
        if self.round_no == 1:
            spawns = list(_SPAWNS) if n == 2 else [self.dice.pick(_SPAWNS)]
            return [self._move_spawn(s) for s in spawns]
        kinds = [k for k in ROUND_KINDS[self.round_no] if self._can(k)]
        if not kinds:
            raise _NoDraw
        return [getattr(self, "_" + self.dice.pick(kinds))() for _ in range(n)]

    def _move(self, start: Point) -> list[float]:
        d = self.dice.length(FLOOR_M, self.cap)
        to = _at(start, d, self.dice.turn())
        if math.hypot(to[0] - start[0], to[1] - start[1]) > self.cap + _EPS:
            raise _NoDraw  # rounding the spot put it past the cap
        return to

    def _move_spawn(self, spawn: str) -> dict:
        return {
            "action": "move_spawn",
            "spawn": spawn,
            "to": self._move(getattr(self.layout.markers, f"spawn_{spawn}")),
        }

    def _move_objective(self) -> dict:
        return {"action": "move_objective", "to": self._move(self.layout.markers.objective)}

    def _cover(self) -> int:
        return min(int(self.dice.unit() * len(self.layout.covers)), len(self.layout.covers) - 1)

    def _add_cover(self) -> dict:
        lo, hi = _SIDE["min_side_m"], _SIDE["max_side_m"]
        centre = self._floor_spot()
        size = [self.dice.length(lo, hi), self.dice.length(lo, hi)]
        return {
            "action": "add_cover",
            "centre": centre,
            "size": size,
            "height": self.dice.pick(("low", "full")),
        }

    def _move_cover(self) -> dict:
        index = self._cover()
        d = self.dice.length(FLOOR_M, self.cap)
        by = _at((0.0, 0.0), d, self.dice.turn())
        if math.hypot(*by) > self.cap + _EPS:
            raise _NoDraw
        return {"action": "move_cover", "index": index, "by": by}

    def _resize_cover(self) -> dict:
        index = self._cover()
        lo, hi = (round(b / _RESIZE_STEP) for b in _RESIZE_BY)
        steps = lo + min(int(self.dice.unit() * (hi - lo + 1)), hi - lo)
        sign = self.dice.pick((-1, 1))
        factor = round(1 + sign * steps * _RESIZE_STEP, 2)
        return {"action": "resize_cover", "index": index, "factor": factor}

    def _set_cover_height(self) -> dict:
        index = self._cover()
        other = "full" if self.layout.covers[index].height == "low" else "low"
        return {"action": "set_cover_height", "index": index, "height": other}

    def _add_wall(self) -> dict:
        a = self._floor_spot()
        d = self.dice.length(_WALL["min_length_m"], _WALL["max_length_m"])
        return {"action": "add_wall", "a": a, "b": _at((a[0], a[1]), d, self.dice.turn())}

    def _wall(self, at_least: float) -> int:
        """A wall index, even among the walls at least `at_least` long."""
        fit = [i for i, n in enumerate(self.lengths) if n >= at_least - _EPS]
        return self.dice.pick(fit)

    def _shorten_wall(self) -> dict:
        index = self._wall(2 * FLOOR_M)
        end = self.dice.pick(("a", "b"))
        by = self.dice.length(FLOOR_M, self.lengths[index] - FLOOR_M)
        return {"action": "shorten_wall", "index": index, "end": end, "by_m": by}

    def _open_gap(self) -> dict:
        index = self._wall(_GAP["min_width_m"])
        total = self.lengths[index]
        width = self.dice.length(_GAP["min_width_m"], min(_GAP["max_width_m"], total))
        lo, hi = width / 2, total - width / 2
        at = min(max(round(lo + self.dice.unit() * (hi - lo), 1), lo), hi)
        return {"action": "open_gap", "index": index, "at_m": at, "width_m": width}

    def _remove_cover(self) -> dict:
        return {"action": "remove_cover", "index": self._cover()}

    def _remove_wall(self) -> dict:
        return {"action": "remove_wall", "index": self.dice.pick(range(len(self.layout.walls)))}


def _settled(layout: Layout, round_no: int, raw: list[dict]) -> list[FixAction]:
    """The draw read and settled as a model's proposal is, then round-checked."""
    cuts = settle_cuts(layout, parse_actions(round_no, raw))
    typed = trim_new_walls(layout, settle_new_walls(layout, cuts))
    check_round(layout, round_no, typed, drawn=cuts)
    return typed


def draw_call(
    layout: Layout,
    round_no: int,
    *,
    seed: int,
    played: Collection[str] = (),
    before_results: list[RuleResult] | None = None,
    asked: Layout | None = None,
    limits: RoundLimits | None = None,
    slots: int = PROPOSALS,
    spot_checks: int = SPOT_CHECKS,
    rule_runs: int = ROUND_RULE_RUNS,
    checker: Callable[[Layout, Layout, list[RuleResult]], list[RuleResult]] | None = None,
) -> Drawn:
    """One call's proposals: each slot drawn until valid, within its `spot_checks` draws and the
    call's shared `rule_runs`; a slot that runs out stays empty.

    `played`: JSON of layouts the round already played, which are redrawn like a refusal.
    `before_results`: the rules on `layout`; `asked`: the map the `outside` questions were asked
    on. `checker` replaces the rules check (as `check_no_regression` gives it), for a test."""
    limits = limits or RoundLimits()
    asked = layout if asked is None else asked
    before_results = before_results if before_results is not None else check(layout)
    rules_check = checker or (lambda b, a, r: check_no_regression(b, a, r))
    drawer = _Drawer(layout, round_no, limits, _Dice(seed))
    seen = {layout.model_dump_json(), *played}
    refused: Counter[str] = Counter()
    proposals: list[Proposal] = []
    refusals: list[str] = []
    draws = runs = 0
    out_of_runs = False
    for slot in range(1, slots + 1):
        made = None
        for _ in range(0 if out_of_runs else spot_checks):
            draws += 1
            try:
                typed = _settled(layout, round_no, drawer.actions())
                after = apply_actions(layout, round_no, typed)
                key = after.model_dump_json()
                if key in seen:  # changes nothing, or the round played it already
                    raise ActionRefused("played already", "played")
                check_spots(layout, after, asked, removed_covers(typed))
                if runs >= rule_runs:
                    refused[RULES_USED_UP] += 1
                    out_of_runs = True
                    break
                runs += 1
                rules_check(layout, after, before_results)
            except _NoDraw:
                refused["no_draw"] += 1
            except ActionRefused as err:
                refused[err.code] += 1
            else:
                seen.add(key)
                made = Proposal(typed, [], "A random draw")
                break
        if made is None:
            refusals.append(f"slot {slot}: {EMPTY_SLOT}")
        else:
            proposals.append(made)
    note = f"{draws} draws, {runs} rules checks; refused: " + (
        ", ".join(f"{k} {n}" for k, n in sorted(refused.items())) or "none"
    )
    return Drawn(
        diagnosis="",
        proposals=proposals,
        refusals=refusals,
        notes=[note],
        cost_usd=0.0,
        model_calls=0,
        tool_calls=0,
        draws=draws,
        refused_draws=dict(refused),
        empty_slots=slots - len(proposals),
        rule_runs=runs,
    )
