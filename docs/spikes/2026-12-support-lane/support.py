"""Prototype, not the app's bots: the routes support could walk, using the flank-mix rule's islands."""

from dataclasses import dataclass

import numpy as np
from routes import (
    MIN_ISLAND_M,
    SEPARATION_M,
    Pair,
    descend,
    islands,
    layered_field,
    parity,
    second_route,
    separation,
)

from app.bots.arena import Arena, Lane


def careful_cost(a: Arena) -> np.ndarray:
    """Support's cost today: open ground costs up to 3x."""
    return 1.0 + 2.0 * a.open


def distinct(a: Arena, p: Lane, q: Lane) -> bool:
    """The flank-mix rule's test: an island passed on different sides, and 6 m apart somewhere."""
    if separation(p, q) < SEPARATION_M:
        return False
    return any(
        parity(p, a.cols, i) != parity(q, a.cols, i) for i in islands(a) if i.size_m >= MIN_ISLAND_M
    )


def median_apart(p: Lane, q: Lane) -> float:
    """Median distance from a point of p to the nearest point of q."""
    a, b = np.array(p.xy), np.array(q.xy)
    d = np.hypot(a[:, None, 0] - b[None, :, 0], a[:, None, 1] - b[None, :, 1])
    return float(np.median(d.min(axis=1)))


def own_route(a: Arena, team: str, cost: np.ndarray | None = None) -> tuple[Lane, float] | None:
    """The cheapest route distinct from the rush lane under support's cost, with its cost; or None."""
    cost = careful_cost(a) if cost is None else cost
    rush = a.lanes[team][0]
    spawn = a.spawn[team]
    best = None
    for isl in islands(a):
        if isl.size_m < MIN_ISLAND_M:
            continue
        f2 = layered_field(a, cost, isl)
        side = parity(rush, a.cols, isl)
        c = float(f2[1 - side][spawn])
        if not np.isfinite(c) or (best is not None and c >= best[1]):
            continue
        alt = descend(a, f2, spawn, 1 - side, isl)
        if separation(rush, alt) >= SEPARATION_M:
            best = (alt, c)
    return best


@dataclass
class Routes:
    """One arena-team's lanes: rush, today's support, today's flank, the flank pair, support's own."""

    rush: Lane
    careful: Lane
    flank: Lane
    pair: Pair | None
    own: Lane | None
    flank_distinct: bool  # today's flank lane is distinct from rush
    best_distinct: bool  # the flank pair's cheaper route is distinct from rush
    alt_distinct: bool  # the flank alternative is distinct from rush


def routes(a: Arena, team: str) -> Routes:
    lanes = a.lanes[team]
    pair = second_route(a, team)
    own = own_route(a, team)
    return Routes(
        lanes[0],
        lanes[1],
        lanes[2],
        pair,
        None if own is None else own[0],
        distinct(a, lanes[0], lanes[2]),
        pair is not None and distinct(a, lanes[0], pair.best),
        pair is not None and distinct(a, lanes[0], pair.alt),
    )
