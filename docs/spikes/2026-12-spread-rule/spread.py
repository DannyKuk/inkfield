"""Prototype of the spread: X and both spawns moved by a fixed offset table, one set per arena."""

import argparse
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from app.bots.arena import SPAWN_CLEAR_CELLS, Arena, placed
from app.bots.playtest import PLACEMENTS, _summarise, round_seeds
from app.bots.sim import play_round
from app.layout import Layout
from app.rules.grid import Grid
from app.rules.map_area import map_area

MARKERS = ("objective", "spawn_a", "spawn_b")
SPREAD_M = 0.5
TABLE_SEED = 647


def offsets(
    k: int, spread: float = SPREAD_M, seed: int = TABLE_SEED, only_x: bool = False
) -> np.ndarray:
    """(k, 3, 2): each coordinate of each marker takes k evenly spaced values in ±spread,
    shuffled once with a fixed seed, so the moves average to the drawn spot."""
    if k == 1 or spread == 0:
        return np.zeros((k, 3, 2))
    levels = np.linspace(-spread, spread, k)
    rng = np.random.default_rng(seed)
    out = np.empty((k, 3, 2))
    for m in range(3):
        for d in range(2):
            out[:, m, d] = rng.permutation(levels)
    if only_x:
        out[:, 1:] = 0
    return out


def _square(grid: Grid, bad: np.ndarray, p) -> set[tuple[int, int]]:
    r, c = grid.cell_of(p)
    s = SPAWN_CLEAR_CELLS
    rows, cols = grid.shape
    return {
        (i, j)
        for i in range(r - s, r + s + 1)
        for j in range(c - s, c + s + 1)
        if not (0 <= i < rows and 0 <= j < cols) or bad[i, j]
    }


def moved(layout: Layout, offs: np.ndarray) -> tuple[Layout, int]:
    """The layout with each marker moved, unless its cleared square would open a wall, cover or
    off-map cell the drawn spot's square doesn't: that marker stays. Also returns the kept count."""
    grid = Grid.from_layout(layout)
    w, h = layout.size_m
    bad = grid.blocked | ~map_area(layout, grid)
    m = layout.markers
    update, stayed = {}, 0
    for name, (dx, dy) in zip(MARKERS, offs, strict=True):
        x, y = getattr(m, name)
        p = (x + dx, y + dy)
        on_sheet = 0 <= p[0] < w and 0 <= p[1] < h
        if (
            on_sheet
            and not bad[grid.cell_of(p)]
            and _square(grid, bad, p) <= _square(grid, bad, (x, y))
        ):
            update[name] = p
        else:
            stayed += 1
    return layout.model_copy(update={"markers": m.model_copy(update=update)}), stayed


def spread_arenas(
    layout: Layout, k: int, spread: float, seed: int = TABLE_SEED, only_x: bool = False
) -> tuple[list[Arena], int]:
    table = offsets(k, spread, seed, only_x)
    out, stayed = [], 0
    for i in range(k):
        lay, s = moved(layout, table[i])
        stayed += s
        p = PLACEMENTS[i % len(PLACEMENTS)]
        out.append(Arena(placed(lay, p), offset=p))
    return out, stayed


_played: list[Arena] = []
_other: list[Arena] = []


def _init(layout_json: str, k: int, spread: float, seed: int, only_x: bool) -> None:
    global _played, _other
    _played, _ = spread_arenas(Layout.model_validate_json(layout_json), k, spread, seed, only_x)
    _other = [a.swapped() for a in _played]


def _chunk(jobs):
    n = len(_played)
    return [(sw, i, play_round((_other if sw else _played)[i % n], s)) for sw, i, s in jobs]


def play(
    layout: Layout,
    k: int,
    spread: float,
    rounds: int,
    seeds: list[int],
    workers: int,
    table: int = TABLE_SEED,
    only_x: bool = False,
) -> dict:
    t0 = time.time()
    results = []  # (swapped, pair, RoundResult)
    with ProcessPoolExecutor(
        workers, initializer=_init, initargs=(layout.model_dump_json(), k, spread, table, only_x)
    ) as ex:
        for seed in seeds:
            normal, swapped = round_seeds(seed, rounds)
            jobs = [(False, i, s) for i, s in enumerate(normal)] + [
                (True, i, s) for i, s in enumerate(swapped)
            ]
            size = max(1, math.ceil(len(jobs) / (workers * 4)))
            for part in ex.map(_chunk, [jobs[i : i + size] for i in range(0, len(jobs), size)]):
                results += part
    secs = time.time() - t0
    offs = offsets(k, spread, table, only_x)
    stayed = sum(moved(layout, offs[i])[1] for i in range(k)) if spread else 0
    normal = [r for sw, _, r in results if not sw]
    swapped = [r for sw, _, r in results if sw]
    total = _summarise(layout, seeds[0], normal, swapped)
    per = []
    for v in range(k):
        a = sum(r.winner == "A" for sw, i, r in results if not sw and i % k == v)
        a += sum(r.winner == "B" for sw, i, r in results if sw and i % k == v)
        n = sum(r.winner in ("A", "B") for sw, i, r in results if i % k == v)
        per.append((a, n))
    shares = [a / n for a, n in per]
    arr = {}
    for name, sw in (("normal", False), ("swapped", True)):
        rows = []
        for v in range(k):
            got = [r for s_, i, r in results if s_ == sw and i % k == v]
            a = sum(r.winner == "A" for r in got)
            n = sum(r.winner in ("A", "B") for r in got)
            rows.append(a / n if n else None)
        arr[name] = rows
    noise = float(np.mean([p * (1 - p) / n for p, (_, n) in zip(shares, per, strict=True)]))
    between = math.sqrt(max(0.0, float(np.var(shares, ddof=1)) - noise)) if k > 1 else 0.0
    return {
        "k": k,
        "table": table,
        "only_x": only_x,
        "spread": spread,
        "seeds": seeds,
        "rounds": rounds,
        "pooled": total.spawn_a_win_rate,
        "normal": total.normal.a_win_rate,
        "swapped": total.swapped.a_win_rate,
        "variants": shares,
        "variants_normal": arr["normal"],
        "variants_swapped": arr["swapped"],
        "min": min(shares),
        "max": max(shares),
        "noise_sd": math.sqrt(noise),
        "between_sd": between,
        "stayed": stayed,
        "s": round(secs, 1),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("layout")
    p.add_argument("--x", help="JSON [x, y]: X moved here first")
    p.add_argument("--k", default="4", help="comma list of variant counts")
    p.add_argument("--spread", type=float, default=SPREAD_M)
    p.add_argument("--seeds", default="1250", help="comma list; '8-11' style also works")
    p.add_argument("--rounds", type=int, default=4000)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--name", default="")
    p.add_argument("--only-x", action="store_true")
    p.add_argument("--tables", default=str(TABLE_SEED), help="comma list of offset-table seeds")
    a = p.parse_args()
    layout = Layout.model_validate_json(open(a.layout).read())
    if a.x:
        x = tuple(json.loads(a.x))
        layout = layout.model_copy(
            update={"markers": layout.markers.model_copy(update={"objective": x})}
        )
    if "-" in a.seeds:
        lo, hi = map(int, a.seeds.split("-"))
        seeds = list(range(lo, hi + 1))
    else:
        seeds = [int(s) for s in a.seeds.split(",")]
    for t in [int(v) for v in a.tables.split(",")]:
        for k in [int(v) for v in a.k.split(",")]:
            r = play(layout, k, a.spread, a.rounds, seeds, a.workers, t, a.only_x)
            print(json.dumps({"map": a.name or a.layout.rsplit("/", 1)[-1], **r}), flush=True)


if __name__ == "__main__":
    sys.exit(main())
