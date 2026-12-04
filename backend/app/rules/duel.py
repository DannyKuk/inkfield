"""Far duels across X: where the two teams' ways to X see each other from far away."""

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from app.layout import Point
from app.rules.base import RuleContext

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


def route_ground(ctx: RuleContext, team: str, slack_m: float) -> np.ndarray:
    """(rows, cols) metres walked from the team's spawn on cells of a walk to X at most `slack_m`
    longer than the shortest, inf elsewhere."""
    from_spawn, from_x = ctx.walk_from[team], ctx.walk_from["X"]
    x_cell = ctx.map_grid.nearest_walkable(ctx.layout.markers.objective)
    if x_cell is None:
        return np.full(from_spawn.shape, np.inf)
    on = np.isfinite(from_spawn) & (from_spawn + from_x <= from_spawn[x_cell] + slack_m)
    return np.where(on, from_spawn, np.inf)


def approach(ctx: RuleContext, team: str, cfg: dict) -> Ground:
    """The team's route ground more than `spawn_zone_m` from its spawn and `x_zone_m` from X."""
    m = ctx.layout.markers
    spawn = m.spawn_a if team == "A" else m.spawn_b
    walk = route_ground(ctx, team, cfg["slack_m"])
    on = np.isfinite(walk)
    spots = ctx.map_grid.centres[on]
    keep = np.hypot(*(spots - spawn).T) > cfg["spawn_zone_m"]
    keep &= np.hypot(*(spots - m.objective).T) > cfg["x_zone_m"]
    return Ground(spots[keep], walk[on][keep])


def _lines(a: Ground, b: Ground, x: Point, cfg: dict) -> Iterator[tuple[np.ndarray, ...]]:
    """(i, j, length) of the lines from a spot of A to one of B, long enough and across X, a few
    rows of A at a time so a big open map never holds them all."""
    rows = max(1, CHUNK // max(1, len(b.spots)))
    for start in range(0, len(a.spots), rows):
        pa = a.spots[start : start + rows]
        dx = b.spots[None, :, 0] - pa[:, None, 0]
        dy = b.spots[None, :, 1] - pa[:, None, 1]
        wx, wy = x[0] - pa[:, None, 0], x[1] - pa[:, None, 1]
        d = np.hypot(dx, dy)
        t = np.clip((dx * wx + dy * wy) / np.maximum(d * d, 1e-12), 0.0, 1.0)  # nearest to X
        ok = d >= cfg["min_line_m"]
        ok &= np.hypot(t * dx - wx, t * dy - wy) <= cfg["across_m"]
        i, j = np.nonzero(ok)
        yield start + i, j, d[i, j]


class _Search:
    """Tests lines for sight: which metres of walk are in view, and the longest clear line."""

    def __init__(self, ctx: RuleContext, a: Ground, b: Ground):
        self.sight = ctx.sight
        (self.stand_a, self.ok_a), (self.stand_b, self.ok_b) = (
            self.sight.lookouts(a.spots),
            self.sight.lookouts(b.spots),
        )
        self.steps = {"A": np.floor(a.walk / STEP_M).astype(int), "B": np.floor(b.walk / STEP_M)}
        self.steps["B"] = self.steps["B"].astype(int)
        # per metre of walk, the first spot found on a clear line (-1: none)
        self.first = {t: np.full(int(self.steps[t].max()) + 1, -1) for t in TEAMS}
        self.best: tuple[float, int, int] | None = None  # (-length, i, j): smallest wins
        self.kept: list[tuple[np.ndarray, ...]] = []  # untested lines that might be longer

    def clear(self, i: np.ndarray, j: np.ndarray) -> np.ndarray:
        return self.sight.clear_pairs(self.stand_a[i], self.stand_b[j])

    def add(self, i: np.ndarray, j: np.ndarray, length: np.ndarray) -> None:
        """Tests the lines that add a metre of walk to A or B, in order, in growing batches."""
        keep = self.ok_a[i] & self.ok_b[j]
        i, j, length = i[keep], j[keep], length[keep]
        si, sj = self.steps["A"][i], self.steps["B"][j]
        tested = np.zeros(len(i), bool)
        batch = FIRST_BATCH
        while True:
            new = (self.first["A"][si] < 0) | (self.first["B"][sj] < 0)
            todo = np.flatnonzero(~tested & new)[:batch]
            if not todo.size:
                break
            tested[todo] = True
            seen = todo[self.clear(i[todo], j[todo])]
            for team, step, spot in (("A", si, i), ("B", sj, j)):
                found, at = np.unique(step[seen], return_index=True)
                fresh = self.first[team][found] < 0
                self.first[team][found[fresh]] = spot[seen][at][fresh]
            if seen.size:
                k = seen[np.argmax(length[seen])]  # the first of the longest: smallest (i, j)
                self._better((-float(length[k]), int(i[k]), int(j[k])))
            batch *= 2
        if self.best is not None:
            self.kept = [self._longer(*v) for v in self.kept]
        self.kept.append((i[~tested], j[~tested], length[~tested]))

    def longest(self) -> tuple[int, int]:
        """The longest clear line's spots; untested lines that might beat it go longest first."""
        i, j, length = (np.concatenate(v) for v in zip(*self.kept, strict=True))
        i, j, length = self._longer(i, j, length)
        order = np.lexsort((j, i, -length))
        start, batch = 0, FIRST_BATCH
        while start < len(order):
            k = order[start : start + batch]
            seen = k[self.clear(i[k], j[k])]
            if seen.size:
                self._better((-float(length[seen[0]]), int(i[seen[0]]), int(j[seen[0]])))
                break
            start, batch = start + batch, batch * 2
        assert self.best is not None
        return self.best[1], self.best[2]

    def _better(self, line: tuple[float, int, int]) -> None:
        if self.best is None or line < self.best:
            self.best = line

    def _longer(self, i: np.ndarray, j: np.ndarray, length: np.ndarray) -> tuple[np.ndarray, ...]:
        """The lines that would beat the best clear line if they were clear."""
        assert self.best is not None
        top, bi, bj = -self.best[0], self.best[1], self.best[2]
        keep = (length > top) | ((length == top) & ((i < bi) | ((i == bi) & (j < bj))))
        return i[keep], j[keep], length[keep]


def duel(ctx: RuleContext, cfg: dict) -> Duel:
    """The far duel across X between the two teams' approaches (see `Duel`)."""
    x = ctx.layout.markers.objective
    ground = {t: approach(ctx, t, cfg) for t in TEAMS}
    a, b = ground["A"], ground["B"]
    none = Duel({t: 0.0 for t in TEAMS}, {t: [] for t in TEAMS}, None)
    if not len(a.spots) or not len(b.spots):
        return none
    search = _Search(ctx, a, b)
    for lines in _lines(a, b, x, cfg):
        search.add(*lines)
    if search.best is None:
        return none
    best_i, best_j = search.longest()
    first = search.first
    return Duel(
        {t: float((first[t] >= 0).sum()) * STEP_M for t in TEAMS},
        {
            "A": [_pt(a.spots[k]) for k in first["A"][first["A"] >= 0]],
            "B": [_pt(b.spots[k]) for k in first["B"][first["B"] >= 0]],
        },
        (_pt(a.spots[best_i]), _pt(b.spots[best_j])),
    )


def _pt(p: np.ndarray) -> Point:
    return float(p[0]), float(p[1])
