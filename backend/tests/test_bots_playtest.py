"""Playtest: summary numbers, sides swapped, kill zones, same seed same result."""

import json
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from app.bots import Arena, play_round, run
from app.bots.arena import placed
from app.bots.playtest import (
    KILL_ZONE_CELL_M,
    NEAR_X_M,
    PLACED_MAX_BLOCKERS,
    PLACED_MAX_CELLS,
    PLACEMENTS,
    VERSIONS,
    arenas,
    capped_prefix,
    placeable,
    play_pairs,
    round_seeds,
    summarise,
    wilson,
)
from app.layout import MAX_SIDE_M, Layout, Wall

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}-sketch.layout.json").read_text())


def played(layout: Layout, seed: int, rounds: int):
    """A run's rounds one by one, as laid out then swapped: pair i on arena i % len."""
    normal, swapped = round_seeds(seed, rounds)
    ours = arenas(layout)
    theirs = [a.swapped() for a in ours]
    return [
        play_round(on[i % len(on)], s)
        for on, seeds in ((ours, normal), (theirs, swapped))
        for i, s in enumerate(seeds)
    ]


@pytest.fixture(scope="module")
def paper() -> Layout:
    return load("paper")


@pytest.fixture(scope="module")
def result(paper):
    return run(paper, rounds=120, seed=5)


def test_wilson_interval():
    lo, hi = wilson(50, 100)
    assert (lo, hi) == (pytest.approx(0.4038, abs=1e-3), pytest.approx(0.5962, abs=1e-3))
    assert wilson(0, 10)[0] == 0.0 and wilson(10, 10)[1] == 1.0
    assert wilson(0, 0) is None


def test_numbers_add_up(result):
    r = result
    assert r.rounds == 120
    for side in (r.normal, r.swapped):
        assert side.rounds == 120
        assert side.a_wins + side.b_wins + side.draws == 120
        lo, hi = side.a_win_ci95
        assert lo <= side.a_win_rate <= hi
        assert side.a_win_rate == pytest.approx(side.a_wins / (side.a_wins + side.b_wins))
        assert sum(side.endings.values()) == 120
        assert 0 < side.round_s <= 90
        assert side.first_contact_rounds <= 120
    assert r.normal.spawn == "spawn_a" and r.swapped.spawn == "spawn_b"
    pooled = (r.normal.a_wins + r.swapped.b_wins) / sum(
        s.a_wins + s.b_wins for s in (r.normal, r.swapped)
    )
    assert r.spawn_a_win_rate == pytest.approx(pooled)
    assert r.spawn_a_win_ci95[0] <= pooled <= r.spawn_a_win_ci95[1]
    assert r.near_x_m == NEAR_X_M


def test_kill_zones_cover_every_kill(result, paper):
    zones = result.kill_zones
    w, h = paper.size_m
    assert zones.cell_m == KILL_ZONE_CELL_M
    assert zones.cols == math.ceil(w / zones.cell_m) and zones.rows == math.ceil(h / zones.cell_m)
    assert len(zones.counts) == zones.rows and all(len(r) == zones.cols for r in zones.counts)
    assert sum(map(sum, zones.counts)) == result.normal.kills + result.swapped.kills > 0


def test_kills_are_binned_by_position(paper):
    r = run(paper, rounds=20, seed=1)
    expect = [[0] * r.kill_zones.cols for _ in range(r.kill_zones.rows)]
    for x in played(paper, 1, 20):
        for k in x.kills:
            expect[int(k.pos[1] // KILL_ZONE_CELL_M)][int(k.pos[0] // KILL_ZONE_CELL_M)] += 1
    assert r.kill_zones.counts == expect


def test_near_x_and_first_contact_are_recomputed_from_rounds():
    layout = load("digital")
    r = run(layout, rounds=40, seed=2)
    rounds = played(layout, 2, 40)
    kills = [k for x in rounds for k in x.kills]
    near = sum(math.dist(k.pos, layout.markers.objective) <= NEAR_X_M for k in kills)
    contacts = [x.first_contact for x in rounds if x.first_contact is not None]
    assert 0 < near < len(kills)
    assert r.kills_near_x == pytest.approx(near / len(kills))
    assert r.first_contact_s == pytest.approx(sum(contacts) / len(contacts))
    assert r.first_contact_s > 0
    assert r.round_s == pytest.approx(sum(x.t for x in rounds) / len(rounds))
    assert r.normal.kills_near_x == pytest.approx(
        sum(
            math.dist(k.pos, layout.markers.objective) <= NEAR_X_M
            for x in rounds[:40]
            for k in x.kills
        )
        / sum(len(x.kills) for x in rounds[:40])
    )


def test_concurrent_runs_on_different_layouts_do_not_mix(monkeypatch):
    layouts = [load("paper"), load("digital")]
    expected = [run(lay, rounds=10, seed=i, workers=1) for i, lay in enumerate(layouts)]

    # hold each run at its first round until both runs have built their arenas
    barrier = threading.Barrier(2, timeout=30)
    first = threading.local()

    def waiting_play_round(*args, **kwargs):
        if not getattr(first, "done", False):
            first.done = True
            barrier.wait()
        return play_round(*args, **kwargs)

    monkeypatch.setattr("app.bots.playtest.play_round", waiting_play_round)
    with ThreadPoolExecutor(2) as ex:
        got = list(ex.map(lambda a: run(a[1], rounds=10, seed=a[0], workers=1), enumerate(layouts)))
    assert got == expected


def test_result_is_json(result):
    again = json.loads(json.dumps(result.to_dict()))
    assert again["normal"]["a_win_ci95"][0] <= again["normal"]["a_win_rate"]
    assert again["kill_zones"]["counts"] == result.kill_zones.counts


def test_same_seed_same_result(paper, result):
    assert run(paper, rounds=120, seed=5) == result
    assert run(paper, rounds=120, seed=6) != result


def test_worker_count_does_not_change_the_result(paper):
    serial = run(paper, rounds=60, seed=3, workers=1)
    assert run(paper, rounds=60, seed=3, workers=2) == serial
    assert run(paper, rounds=60, seed=3, workers=3) == serial


class Ticks:
    def __init__(self, ticks: int):
        self.ticks = ticks


def pairs(*ticks: int) -> tuple[list[Ticks], list[Ticks]]:
    return [Ticks(t) for t in ticks], [Ticks(0) for _ in ticks]


@pytest.mark.parametrize(
    ("cap", "kept", "ticks"),
    [
        (25, 3, 30),  # reached inside the second part: the pair that reaches it is the last
        (20, 2, 20),  # reached on the last pair of the first part
        (60, 5, 60),  # reached on the very last pair
        (100, 5, 60),  # never reached: every pair
    ],
)
def test_the_capped_prefix_of_parts_is_the_pairs_a_capped_run_plays(cap, kept, ticks):
    normal, swapped, got = capped_prefix([pairs(10, 10), pairs(10, 10, 20)], cap)
    assert [r.ticks for r in normal] == [10, 10, 10, 10, 20][:kept]
    assert len(swapped) == kept and got == ticks


@pytest.mark.parametrize(("cap", "capped"), [(400, True), (1500, True), (10**9, False)])
def test_a_capped_run_played_in_parts_is_the_run(paper, cap, capped):
    whole = run(paper, rounds=40, seed=3, workers=1, max_ticks=cap)
    bound = [play_pairs(paper, 40, 3, a, b, cap) for a, b in ((0, 13), (13, 27), (27, 40))]
    normal, swapped, _ = capped_prefix(bound, cap)
    assert summarise(paper, 3, 40, normal, swapped) == whole
    assert whole.capped == capped


def test_round_seeds_are_distinct_and_stable():
    a, b = round_seeds(9, 50)
    assert round_seeds(9, 50) == (a, b)
    assert len(set(a) | set(b)) == 100
    assert round_seeds(9, 10)[0] == a[:10]


@pytest.mark.parametrize("name", ["paper", "digital"])
def test_swapped_arena_matches_one_built_from_swapped_spawns(name):
    layout = load(name)
    m = layout.markers
    flipped = layout.model_copy(
        update={"markers": m.model_copy(update={"spawn_a": m.spawn_b, "spawn_b": m.spawn_a})}
    )
    swapped, built = Arena(layout).swapped(), Arena(flipped)
    assert swapped.lanes == built.lanes
    assert all(play_round(swapped, s) == play_round(built, s) for s in range(20))


def moved(layout: Layout, dx: float, dy: float) -> Layout:
    d = layout.model_dump()
    for w in d["walls"]:
        w["a"], w["b"] = [w["a"][0] + dx, w["a"][1] + dy], [w["b"][0] + dx, w["b"][1] + dy]
    for c in d["covers"]:
        c["points"] = [[x + dx, y + dy] for x, y in c["points"]]
    d["markers"] = {k: [x + dx, y + dy] for k, (x, y) in d["markers"].items()}
    d["outside"] = [[x + dx, y + dy] for x, y in d["outside"]]
    return Layout.model_validate(d)


def test_placed_moves_everything_on_a_sheet_a_cell_larger(paper):
    dx, dy = PLACEMENTS[3]
    p = placed(paper, (dx, dy))
    assert p.size_m == (paper.size_m[0] + 0.5, paper.size_m[1] + 0.5)
    assert p.walls[0].a == (paper.walls[0].a[0] + dx, paper.walls[0].a[1] + dy)
    x, y = paper.covers[0].points[1]
    assert p.covers[0].points[1] == (x + dx, y + dy)
    assert p.markers.objective == (paper.markers.objective[0] + dx, paper.markers.objective[1] + dy)
    assert p.outside == [(x + dx, y + dy) for x, y in paper.outside]
    edge = paper.model_copy(update={"walls": [Wall(a=(80.0, 0.0), b=(80.0, 60.0))]})
    assert placed(edge, (dx, dy)).walls[0].a == (80.0 + dx, dy)  # on the sheet's edge, still inside


def test_kills_are_where_they_happen_on_the_drawing(paper):
    offset = PLACEMENTS[1]
    arena = Arena(placed(paper, offset), offset=offset)
    kills = [k for s in range(10) for k in play_round(arena, s).kills]
    assert kills
    for k in kills:  # a cell centre of the moved drawing, moved back
        there = (k.pos[0] + offset[0], k.pos[1] + offset[1])
        assert arena.xy(arena.grid.cell_of(there)) == pytest.approx(there)


def test_frames_are_where_the_bots_are_on_the_drawing(paper):
    offset = PLACEMENTS[1]
    arena = Arena(placed(paper, offset), offset=offset)
    frames = play_round(arena, 3, record=True).frames
    assert frames
    for frame in frames:
        for _team, pos, _alive, _role in frame:  # a cell centre of the moved drawing, moved back
            there = (pos[0] + offset[0], pos[1] + offset[1])
            assert arena.xy(arena.grid.cell_of(there)) == pytest.approx(there)


@pytest.mark.parametrize(
    "name", ["paper-sketch", "digital-sketch", "planted-no-cover-a", "planted-x-near-b"]
)
def test_the_first_placement_plays_as_drawn(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    assert PLACEMENTS[0] == (0.0, 0.0)
    drawn, first = Arena(layout), Arena(placed(layout, PLACEMENTS[0]), offset=PLACEMENTS[0])
    rows, cols = drawn.blocked.shape
    assert first.blocked.shape == (rows + 1, cols + 1)
    assert np.array_equal(first.blocked[:rows, :cols], drawn.blocked)
    assert first.blocked[rows].all() and first.blocked[:, cols].all()  # the extra cell is off
    assert np.array_equal(first.open[:rows, :cols], drawn.open)
    for team in "AB":
        for key, lane in drawn.lanes[team].items():
            assert first.lanes[team][key].xy == lane.xy
    for a, b in ((drawn, first), (drawn.swapped(), first.swapped())):
        assert all(play_round(a, s) == play_round(b, s) for s in range(40))


def test_a_large_map_plays_as_drawn(monkeypatch):
    built = []

    class Built:
        def __init__(self, layout, counts=None, offset=None, probes=None):
            built.append((layout.size_m, offset))

    monkeypatch.setattr("app.bots.playtest.Arena", Built)
    side = math.ceil(math.sqrt(PLACED_MAX_CELLS)) * 0.5
    big = load("paper").model_copy(update={"size_m": (side, side)})
    arenas(big)
    assert built == [((side, side), None)]
    built.clear()
    small = load("paper").model_copy(update={"size_m": (side - 1, side - 1)})
    arenas(small)
    assert built == [((side - 0.5, side - 0.5), PLACEMENTS[k % 4]) for k in range(VERSIONS)]


def test_a_map_over_the_blocker_cap_plays_as_drawn(paper, monkeypatch):
    def with_blockers(n: int) -> Layout:
        edges = len(paper.walls) + sum(len(c.points) for c in paper.covers)
        return paper.model_copy(update={"walls": paper.walls + paper.walls[:1] * (n - edges)})

    built = []
    monkeypatch.setattr(
        "app.bots.playtest.Arena",
        lambda layout, counts=None, offset=None, probes=None: built.append(offset),
    )
    assert placeable(with_blockers(PLACED_MAX_BLOCKERS))
    arenas(with_blockers(PLACED_MAX_BLOCKERS))
    assert built == [PLACEMENTS[k % 4] for k in range(VERSIONS)]
    built.clear()
    assert not placeable(with_blockers(PLACED_MAX_BLOCKERS + 1))
    arenas(with_blockers(PLACED_MAX_BLOCKERS + 1))
    assert built == [None]


def test_a_thin_sheet_at_the_side_cap_plays_on_its_placements():
    w, h = MAX_SIDE_M, 20.0
    corners = [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [w, h],
            "walls": [{"a": corners[i - 1], "b": corners[i]} for i in range(4)],
            "covers": [],
            "markers": {
                "spawn_a": [5.0, 10.0],
                "spawn_b": [245.0, 10.0],
                "objective": [125.0, 10.0],
            },
        }
    )
    assert [a.layout.size_m for a in arenas(layout)] == [(w + 0.5, h + 0.5)] * VERSIONS
    assert run(layout, rounds=4, seed=0).rounds == 4


def test_the_digital_sample_reads_alike_when_moved_less_than_a_cell():
    """As drawn it read 44.5%, moved 0.2 m down 53.4%, 0.3 by 0.4 m 43.2% (4000 per side)."""
    digital = load("digital")
    shares = [
        run(moved(digital, dx, dy), rounds=500, seed=0, workers=2).spawn_a_win_rate
        for dx, dy in ((0, 0), (0, 0.2), (0.3, 0.4))
    ]
    assert max(shares) - min(shares) < 0.05


def test_rounds_must_be_positive(paper):
    with pytest.raises(ValueError):
        run(paper, rounds=0)


@pytest.mark.skipif(os.environ.get("CI") == "true", reason="timing depends on the machine")
@pytest.mark.serial
def test_600_rounds_and_swapped_under_ten_seconds(paper):
    start = time.perf_counter()
    result = run(paper, rounds=600, seed=0)
    assert time.perf_counter() - start < 10
    assert result.normal.rounds == result.swapped.rounds == 600
