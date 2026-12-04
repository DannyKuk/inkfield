"""Playtest a layout: many seeded rounds, then again with the sides swapped, summarised."""

import math
import os
import statistics
import threading
from collections import Counter, OrderedDict
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass

import numpy as np

from app.bots.arena import SPAWN_CLEAR_CELLS, Arena, OpenCounts, on_drawn_sheet, placed
from app.bots.sim import RoundResult, play_round
from app.layout import Layout
from app.rules.grid import CELL_M, Grid
from app.rules.map_area import map_area

NEAR_X_M = 8.0  # a kill this close to the objective counts as "near X"
KILL_ZONE_CELL_M = 2.0
PARALLEL_MIN_ROUNDS = 100  # fewer rounds in total run in this process
CHUNKS_PER_WORKER = 4
DEFAULT_WORKERS = min(os.cpu_count() or 1, 8)  # processes when `workers` is not given
# Each axis at four quarter-cell positions, so a reading doesn't hang on where walls meet the grid.
_QUARTERS = ((0, 0), (0.25, 0.5), (0.5, 0.75), (0.75, 0.25))
PLACEMENTS = tuple((x * CELL_M, y * CELL_M) for x, y in _QUARTERS)
# A larger map plays as drawn: four arenas per option would cost a fix round too much time.
PLACED_MAX_CELLS = 40_000
PLACED_MAX_BLOCKERS = 150  # walls and cover edges
# A placeable map plays as 16 versions, X and both spawns nudged, each placement 4 times: a share
# then doesn't hang on which of two near-equal routes the flankers pick.
VERSIONS = 16
SPREAD_M = 0.5
_NUDGED = ("objective", "spawn_a", "spawn_b")
_NUDGE_SEED = 647  # fixed: every map, option and seed plays the same nudges
LIKELY_Z = 1.96

Interval = tuple[float, float]


@dataclass(frozen=True)
class SideResult:
    """Rounds played from one arrangement of spawns; team A starts at `spawn`."""

    spawn: str  # "spawn_a" or "spawn_b": the marker team A starts at
    rounds: int
    a_wins: int
    b_wins: int
    draws: int
    a_win_rate: float | None  # a_wins / (a_wins + b_wins); None if every round was a draw
    a_win_ci95: Interval | None  # Wilson interval of the same share
    kills: int
    kills_near_x: float | None  # share of kills within NEAR_X_M of the objective
    first_contact_s: float | None  # mean over rounds where the teams met
    first_contact_rounds: int
    round_s: float  # mean round length
    endings: dict[str, int]  # elimination, capture, timeout


@dataclass(frozen=True)
class KillZones:
    """Kills per cell of a grid over the map, row-major, origin top-left, in metres."""

    cell_m: float
    cols: int
    rows: int
    counts: list[list[int]]  # counts[row][col]


@dataclass(frozen=True)
class PlaytestResult:
    seed: int
    rounds: int  # per arrangement
    normal: SideResult
    swapped: SideResult
    spawn_a_win_rate: float | None  # the spawn_a side across both arrangements
    spawn_a_win_ci95: Interval | None
    kills_near_x: float | None  # both arrangements
    first_contact_s: float | None
    round_s: float
    kill_zones: KillZones
    near_x_m: float = NEAR_X_M
    capped: bool = False  # stopped at the tick cap: `rounds` is what was played
    versions: list[list[int]] | None = None  # per version: the spawn_a side's wins, decided rounds
    spawn_a_likely: Interval | None = None  # `likely_range` of the spawn_a side's share

    def to_dict(self) -> dict:
        return asdict(self)


def wilson(wins: int, n: int, z: float = 1.96) -> Interval | None:
    """Wilson score interval for wins out of n; None when n is 0."""
    if n == 0:
        return None
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def round_seeds(seed: int, rounds: int) -> tuple[list[int], list[int]]:
    """Per-round seeds for both arrangements, independent of worker count."""
    normal, swapped = (
        [int(s) for s in child.generate_state(rounds, dtype=np.uint64)]
        for child in np.random.SeedSequence(seed).spawn(2)
    )
    return normal, swapped


def placeable(layout: Layout) -> bool:
    """Is the map small enough to play at the placements?"""
    w, h = layout.size_m
    cells = math.ceil(w / CELL_M) * math.ceil(h / CELL_M)
    blockers = len(layout.walls) + sum(len(c.points) for c in layout.covers)
    return cells < PLACED_MAX_CELLS and blockers <= PLACED_MAX_BLOCKERS


def _nudge_table() -> np.ndarray:
    """(VERSIONS, 3, 2): each coordinate of each marker takes VERSIONS evenly spaced values in
    ±SPREAD_M, shuffled, so the nudges average to the drawn spot."""
    levels = np.linspace(-SPREAD_M, SPREAD_M, VERSIONS)
    rng = np.random.default_rng(_NUDGE_SEED)
    out = np.empty((VERSIONS, len(_NUDGED), 2))
    for m in range(len(_NUDGED)):
        for d in range(2):
            out[:, m, d] = rng.permutation(levels)
    return out


NUDGES = _nudge_table()


def _cleared(grid: Grid, bad: np.ndarray, p) -> set[tuple[int, int]]:
    """The bad cells (and cells off the sheet) of the square the arena clears around a marker."""
    r, c = grid.cell_of(p)
    s = SPAWN_CLEAR_CELLS
    rows, cols = grid.shape
    return {
        (i, j)
        for i in range(r - s, r + s + 1)
        for j in range(c - s, c + s + 1)
        if not (0 <= i < rows and 0 <= j < cols) or bad[i, j]
    }


def nudged(layout: Layout) -> list[Layout]:
    """The map's VERSIONS versions. A marker stays at its drawn spot in a version when its nudge
    would leave the sheet, or its cleared square would open a wall, cover or off-map cell the
    drawn spot's square doesn't, both on the grid of the placement the version plays at."""
    w, h = layout.size_m
    m = layout.markers
    drawn = {name: getattr(m, name) for name in _NUDGED}
    sheets = []
    for off in PLACEMENTS:
        there = placed(layout, off)
        grid = Grid.from_layout(there)
        bad = grid.blocked | ~map_area(there, grid) | ~on_drawn_sheet(grid, off)
        squares = {name: _cleared(grid, bad, getattr(there.markers, name)) for name in _NUDGED}
        sheets.append((off, grid, bad, squares))
    out = []
    for k, table in enumerate(NUDGES):
        off, grid, bad, squares = sheets[k % len(PLACEMENTS)]
        update = {}
        for name, (dx, dy) in zip(_NUDGED, table, strict=True):
            x, y = drawn[name]
            p = (x + dx, y + dy)
            q = (p[0] + off[0], p[1] + off[1])
            if (
                0 <= p[0] < w
                and 0 <= p[1] < h
                and not bad[grid.cell_of(q)]
                and _cleared(grid, bad, q) <= squares[name]
            ):
                update[name] = p
        out.append(layout.model_copy(update={"markers": m.model_copy(update=update)}))
    return out


def arenas(layout: Layout, counts: OpenCounts | None = None) -> list[Arena]:
    """The arenas a playtest plays on, pair `i` of its rounds on `i % len`: the map's versions,
    version `k` at placement `k % 4`, or as drawn on a map too large for them (`placeable`)."""
    if not placeable(layout):
        return [Arena(layout, counts=counts)]
    n = len(PLACEMENTS)
    probes: list[dict] = [{} for _ in PLACEMENTS]  # a placement's versions share their probes
    return [
        Arena(placed(v, PLACEMENTS[k % n]), offset=PLACEMENTS[k % n], probes=probes[k % n])
        for k, v in enumerate(nudged(layout))
    ]


def version_count(layout: Layout) -> int:
    """How many arenas `arenas` builds."""
    return VERSIONS if placeable(layout) else 1


def likely_range(share: float | None, versions: list[list[int]] | None) -> Interval | None:
    """The share ± LIKELY_Z standard errors of the versions' shares, each version compared only
    with the others at its placement: the placements are fixed, so their differences don't move
    the share. None without at least two versions at every placement."""
    n = len(PLACEMENTS)
    if share is None or not versions or len(versions) % n:
        return None
    groups = [[w / d for w, d in versions[g::n] if d] for g in range(n)]
    if any(len(g) < 2 for g in groups):
        return None
    se = math.sqrt(sum(statistics.variance(g) / len(g) for g in groups)) / n
    return (max(0.0, share - LIKELY_Z * se), min(1.0, share + LIKELY_Z * se))


_KEPT = 4  # layouts whose arenas a process keeps for later parts of the same option
_kept = threading.local()  # per thread, so concurrent runs never share an arena


def _kept_arenas(layout: Layout, counts: OpenCounts | None) -> tuple[list[Arena], list[Arena]]:
    """`arenas` and their swapped ones, kept for a few layouts: an option's parts often meet again.

    Kept arenas only carry warmer sight caches, which never change a round."""
    if counts is not None:  # a large map's arena is built from the round's counts
        played = arenas(layout, counts)
        return played, [a.swapped() for a in played]
    kept = getattr(_kept, "arenas", None)
    if kept is None:
        kept = _kept.arenas = OrderedDict()
    key = layout.model_dump_json()
    if key in kept:
        kept.move_to_end(key)
        return kept[key]
    played = arenas(layout)
    kept[key] = played, [a.swapped() for a in played]
    while len(kept) > _KEPT:
        kept.popitem(last=False)
    return kept[key]


# set only inside pool worker processes
_arenas: list[Arena] = []
_arenas_swapped: list[Arena] = []

Job = tuple[bool, int, int]  # swapped, pair index, round seed


def _init_worker(layout_json: str) -> None:
    global _arenas, _arenas_swapped
    _arenas = arenas(Layout.model_validate_json(layout_json))
    _arenas_swapped = [a.swapped() for a in _arenas]


def _play_jobs(played: list[Arena], swapped: list[Arena], jobs: list[Job]) -> list[RoundResult]:
    n = len(played)
    return [play_round((swapped if sw else played)[i % n], s) for sw, i, s in jobs]


def _play_chunk(jobs: list[Job]) -> list[RoundResult]:
    assert _arenas and _arenas_swapped
    return _play_jobs(_arenas, _arenas_swapped, jobs)


def run(
    layout: Layout,
    rounds: int = 600,
    seed: int = 0,
    workers: int | None = None,
    max_ticks: int | None = None,
) -> PlaytestResult:
    """Play `rounds` rounds as laid out and `rounds` with the sides swapped.

    With `max_ticks`, rounds are played in this process in pairs (one of each arrangement) and
    stop after the pair that reaches it. The result depends only on layout, rounds, seed and
    `max_ticks`, never on `workers`."""
    if rounds < 1:
        raise ValueError("rounds must be at least 1")
    if max_ticks is not None:
        part = play_pairs(layout, rounds, seed, 0, rounds, max_ticks)
        normal, swapped, _ = capped_prefix([part], max_ticks)
        return summarise(layout, seed, rounds, normal, swapped)
    results = runs(layout, rounds, [seed], workers)
    try:
        return next(results)
    finally:
        results.close()  # ends the pool now


def runs(
    layout: Layout, rounds: int, seeds: Iterable[int], workers: int | None = None
) -> Iterator[PlaytestResult]:
    """`run` for each seed in turn, on one pool: each worker builds its arena once for all seeds.

    On a large map the arena and the first sight checks cost far more than the rounds."""
    if rounds < 1:
        raise ValueError("rounds must be at least 1")
    n = workers if workers is not None else DEFAULT_WORKERS
    if 2 * rounds < PARALLEL_MIN_ROUNDS or n <= 1:
        played = arenas(layout)  # local, so concurrent runs in threads never share state
        other = [a.swapped() for a in played]
        for seed in seeds:
            jobs = _jobs(rounds, seed)
            yield _summarise(layout, seed, *_halves(_play_jobs(played, other, jobs), rounds))
        return
    with ProcessPoolExecutor(
        n, initializer=_init_worker, initargs=(layout.model_dump_json(),)
    ) as ex:
        for seed in seeds:
            jobs = _jobs(rounds, seed)
            size = max(1, math.ceil(len(jobs) / (n * CHUNKS_PER_WORKER)))
            chunks = [jobs[i : i + size] for i in range(0, len(jobs), size)]
            played = [r for part in ex.map(_play_chunk, chunks) for r in part]
            yield _summarise(layout, seed, *_halves(played, rounds))


def _jobs(rounds: int, seed: int) -> list[Job]:
    normal_seeds, swapped_seeds = round_seeds(seed, rounds)
    return [(False, i, s) for i, s in enumerate(normal_seeds)] + [
        (True, i, s) for i, s in enumerate(swapped_seeds)
    ]


def _halves(results: list[RoundResult], rounds: int) -> tuple[list[RoundResult], list[RoundResult]]:
    return results[:rounds], results[rounds:]


Pairs = tuple[list[RoundResult], list[RoundResult]]


def play_pairs(
    layout: Layout,
    rounds: int,
    seed: int,
    start: int,
    stop: int,
    max_ticks: float,
    counts: OpenCounts | None = None,
) -> Pairs:
    """Pairs `start` to `stop` of a capped run's seeds, stopping once their own ticks reach
    `max_ticks`: the ticks before `start` only add to that, so the run stops no later."""
    normal_seeds, swapped_seeds = round_seeds(seed, rounds)
    played, other = _kept_arenas(layout, counts)
    normal: list[RoundResult] = []
    swapped: list[RoundResult] = []
    ticks = 0
    for i in range(start, min(stop, rounds)):
        if ticks >= max_ticks:
            break
        k = i % len(played)
        normal.append(play_round(played[k], normal_seeds[i]))
        swapped.append(play_round(other[k], swapped_seeds[i]))
        ticks += normal[-1].ticks + swapped[-1].ticks
    return normal, swapped


def capped_prefix(parts: list[Pairs], max_ticks: float) -> tuple[list, list, int]:
    """The pairs a capped run plays, from consecutive parts: up to the pair that reaches
    `max_ticks`, or all of them if they end before; with their ticks."""
    normal: list[RoundResult] = []
    swapped: list[RoundResult] = []
    ticks = 0
    for part in parts:
        for a, b in zip(*part, strict=True):
            if ticks >= max_ticks:
                return normal, swapped, ticks
            normal.append(a)
            swapped.append(b)
            ticks += a.ticks + b.ticks
    return normal, swapped, ticks


def summarise(
    layout: Layout, seed: int, rounds: int, normal: list[RoundResult], swapped: list[RoundResult]
) -> PlaytestResult:
    """A capped run's result from the pairs it played."""
    return _summarise(layout, seed, normal, swapped, capped=len(normal) < rounds)


def _summarise(
    layout: Layout,
    seed: int,
    normal: list[RoundResult],
    swapped: list[RoundResult],
    capped: bool = False,
) -> PlaytestResult:
    x = layout.markers.objective
    zones = np.zeros(_zone_shape(layout), dtype=np.int64)
    sides = []
    for spawn, rounds in (("spawn_a", normal), ("spawn_b", swapped)):
        sides.append(_side(spawn, rounds, x))
        for r in rounds:
            for k in r.kills:
                col = min(zones.shape[1] - 1, max(0, int(k.pos[0] // KILL_ZONE_CELL_M)))
                row = min(zones.shape[0] - 1, max(0, int(k.pos[1] // KILL_ZONE_CELL_M)))
                zones[row, col] += 1
    both = normal + swapped
    kills = [k for r in both for k in r.kills]
    contacts = [r.first_contact for r in both if r.first_contact is not None]
    a_side_wins = sides[0].a_wins + sides[1].b_wins  # the spawn_a side, whichever team it was
    decided = sum(s.a_wins + s.b_wins for s in sides)
    versions = [[0, 0] for _ in range(version_count(layout))]
    for i, (a, b) in enumerate(zip(normal, swapped, strict=True)):
        v = versions[i % len(versions)]
        v[0] += (a.winner == "A") + (b.winner == "B")
        v[1] += (a.winner is not None) + (b.winner is not None)
    share = a_side_wins / decided if decided else None
    return PlaytestResult(
        seed=seed,
        rounds=len(normal),
        normal=sides[0],
        swapped=sides[1],
        spawn_a_win_rate=share,
        spawn_a_win_ci95=wilson(a_side_wins, decided),
        kills_near_x=_near_x(kills, x),
        first_contact_s=float(np.mean(contacts)) if contacts else None,
        round_s=float(np.mean([r.t for r in both])),
        kill_zones=KillZones(KILL_ZONE_CELL_M, zones.shape[1], zones.shape[0], zones.tolist()),
        capped=capped,
        versions=versions,
        spawn_a_likely=likely_range(share, versions),
    )


def _zone_shape(layout: Layout) -> tuple[int, int]:
    w, h = layout.size_m
    return math.ceil(h / KILL_ZONE_CELL_M), math.ceil(w / KILL_ZONE_CELL_M)


def _near_x(kills, x) -> float | None:
    if not kills:
        return None
    return sum(math.dist(k.pos, x) <= NEAR_X_M for k in kills) / len(kills)


def _side(spawn: str, rounds: list[RoundResult], x) -> SideResult:
    a = sum(r.winner == "A" for r in rounds)
    b = sum(r.winner == "B" for r in rounds)
    kills = [k for r in rounds for k in r.kills]
    contacts = [r.first_contact for r in rounds if r.first_contact is not None]
    return SideResult(
        spawn=spawn,
        rounds=len(rounds),
        a_wins=a,
        b_wins=b,
        draws=len(rounds) - a - b,
        a_win_rate=a / (a + b) if a + b else None,
        a_win_ci95=wilson(a, a + b),
        kills=len(kills),
        kills_near_x=_near_x(kills, x),
        first_contact_s=float(np.mean(contacts)) if contacts else None,
        first_contact_rounds=len(contacts),
        round_s=float(np.mean([r.t for r in rounds])),
        endings=dict(Counter(r.how for r in rounds)),
    )
