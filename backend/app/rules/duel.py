"""Far duels across X: where the two teams' ways to X see each other from far away."""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from app.layout import Point
from app.rules.base import RuleContext
from app.rules.paths import distance_field

TEAMS = ("A", "B")
STEP_M = 1.0  # walk metres are counted in steps of this
CHUNK = 250_000  # spot pairs measured at once
FIRST_BATCH = 2_000  # lines tested for sight at once; doubles each time


@dataclass(frozen=True)
class Ground:
    """One team's approach: spots of its way to X outside both zones, and the walk to each."""

    spots: np.ndarray  # (n, 2) x, y in metres
    walk: np.ndarray  # (n,) metres walked from the spawn


@dataclass(frozen=True)
class Duel:
    """How much of each team's walk sees the other team's way across X from far away."""

    seen_m: dict[str, float]  # metres of each team's walk with a spot on a duel line
    stretches: dict[str, list[Point]]  # per team, a spot on a duel line for each metre in view
    longest: tuple[Point, Point] | None  # the longest duel line, A's end first

    @property
    def value(self) -> float:
        return min(self.seen_m.values())

    @property
    def longest_m(self) -> float | None:
        if self.longest is None:
            return None
        (ax, ay), (bx, by) = self.longest
        return float(np.hypot(bx - ax, by - ay))


def route_ground(ctx: RuleContext, spawn: Point, from_x: np.ndarray, slack_m: float) -> np.ndarray:
    """(rows, cols) metres walked from the spawn on cells of a walk to X at most `slack_m` longer
    than the shortest, inf elsewhere."""
    grid = ctx.map_grid
    from_spawn = distance_field(grid, spawn)
    x_cell = grid.nearest_walkable(ctx.layout.markers.objective)
    if x_cell is None:
        return np.full(grid.shape, np.inf)
    on = np.isfinite(from_spawn) & (from_spawn + from_x <= from_spawn[x_cell] + slack_m)
    return np.where(on, from_spawn, np.inf)


def approach(ctx: RuleContext, team: str, cfg: dict, from_x: np.ndarray) -> Ground:
    """The team's route ground more than `spawn_zone_m` from its spawn and `x_zone_m` from X."""
    m = ctx.layout.markers
    spawn = m.spawn_a if team == "A" else m.spawn_b
    walk = route_ground(ctx, spawn, from_x, cfg["slack_m"])
    on = np.isfinite(walk)
    spots = ctx.map_grid.centres[on]
    keep = np.hypot(*(spots - spawn).T) > cfg["spawn_zone_m"]
    keep &= np.hypot(*(spots - m.objective).T) > cfg["x_zone_m"]
    return Ground(spots[keep], walk[on][keep])


def _candidates(a: Ground, b: Ground, x: Point, cfg: dict) -> tuple[np.ndarray, ...]:
    """(i, j, length) of every line from a spot of A to one of B, long enough and across X."""
    rows = max(1, CHUNK // max(1, len(b.spots)))
    found = [(np.zeros(0, int), np.zeros(0, int), np.zeros(0))]
    for start in range(0, len(a.spots), rows):
        pa = a.spots[start : start + rows]
        dx = b.spots[None, :, 0] - pa[:, None, 0]
        dy = b.spots[None, :, 1] - pa[:, None, 1]
        wx, wy = x[0] - pa[:, None, 0], x[1] - pa[:, None, 1]
        d = np.hypot(dx, dy)
        along = dx * wx + dy * wy  # X's foot on the line lies between its ends
        ok = (d >= cfg["min_line_m"]) & (along >= 0) & (along <= d * d)
        ok &= np.abs(dx * wy - dy * wx) <= cfg["across_m"] * d
        i, j = np.nonzero(ok)
        found.append((start + i, j, d[i, j]))
    return tuple(np.concatenate(v) for v in zip(*found, strict=True))


def duel(ctx: RuleContext, cfg: dict) -> Duel:
    """The far duel across X between the two teams' approaches (see `Duel`)."""
    x = ctx.layout.markers.objective
    from_x = distance_field(ctx.map_grid, x)
    ground = {t: approach(ctx, t, cfg, from_x) for t in TEAMS}
    a, b = ground["A"], ground["B"]
    none = Duel({t: 0.0 for t in TEAMS}, {t: [] for t in TEAMS}, None)
    if not len(a.spots) or not len(b.spots):
        return none
    i, j, length = _candidates(a, b, x, cfg)
    (stand_a, on_a), (stand_b, on_b) = ctx.sight.standing(a.spots), ctx.sight.standing(b.spots)
    keep = on_a[i] & on_b[j]
    i, j, length = i[keep], j[keep], length[keep]
    steps = {t: np.floor(ground[t].walk / STEP_M).astype(int) for t in TEAMS}
    si, sj = steps["A"][i], steps["B"][j]
    covered = {t: np.zeros(int(steps[t].max()) + 1, bool) for t in TEAMS}
    tested, clear = np.zeros(len(i), bool), np.zeros(len(i), bool)

    def test(k: np.ndarray) -> np.ndarray:
        tested[k] = True
        clear[k] = ctx.sight.clear_pairs(stand_a[i[k]], stand_b[j[k]])
        return k[clear[k]]

    batch = FIRST_BATCH
    while True:  # only a line that adds a metre of walk to A or B is worth testing
        todo = np.flatnonzero(~tested & (~covered["A"][si] | ~covered["B"][sj]))[:batch]
        if not todo.size:
            break
        seen = test(todo)
        covered["A"][si[seen]] = True
        covered["B"][sj[seen]] = True
        batch *= 2
    if not clear.any():
        return none
    best = _longest(length, tested, clear, test)
    return Duel(
        {t: float(covered[t].sum()) * STEP_M for t in TEAMS},
        {"A": _stretch(a.spots[i[clear]], si[clear]), "B": _stretch(b.spots[j[clear]], sj[clear])},
        (_pt(a.spots[i[best]]), _pt(b.spots[j[best]])),
    )


def _longest(length: np.ndarray, tested: np.ndarray, clear: np.ndarray, test: Callable) -> int:
    """Index of the longest clear line, the first one on a tie. Untested lines at least as long as
    the longest clear one found so far are tested, longest first, until one is clear."""
    best = int(np.flatnonzero(clear)[np.argmax(length[clear])])
    rest = np.flatnonzero(~tested & (length >= length[best]))
    rest = rest[np.lexsort((rest, -length[rest]))]
    start, batch = 0, FIRST_BATCH
    while start < len(rest):
        seen = test(rest[start : start + batch])
        if seen.size:
            first = int(seen[0])
            if (-length[first], first) < (-length[best], best):
                best = first
            break
        start, batch = start + batch, batch * 2
    return best


def _stretch(spots: np.ndarray, steps: np.ndarray) -> list[Point]:
    """One spot per metre of walk in view, in walking order."""
    _, first = np.unique(steps, return_index=True)
    return [_pt(p) for p in spots[first]]


def _pt(p: np.ndarray) -> Point:
    return float(p[0]), float(p[1])
