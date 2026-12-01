"""Playtest: summary numbers, sides swapped, kill zones, same seed same result."""

import json
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.bots import Arena, play_round, run
from app.bots.playtest import (
    KILL_ZONE_CELL_M,
    NEAR_X_M,
    capped_prefix,
    play_pairs,
    round_seeds,
    summarise,
    wilson,
)
from app.layout import Layout

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}-sketch.layout.json").read_text())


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
    arena = Arena(paper)
    expect = [[0] * r.kill_zones.cols for _ in range(r.kill_zones.rows)]
    normal, swapped = round_seeds(1, 20)
    for a, seeds in ((arena, normal), (arena.swapped(), swapped)):
        for s in seeds:
            for k in play_round(a, s).kills:
                expect[int(k.pos[1] // KILL_ZONE_CELL_M)][int(k.pos[0] // KILL_ZONE_CELL_M)] += 1
    assert r.kill_zones.counts == expect


def test_near_x_and_first_contact_are_recomputed_from_rounds():
    layout = load("digital")
    r = run(layout, rounds=40, seed=2)
    arena = Arena(layout)
    normal, swapped = round_seeds(2, 40)
    rounds = [
        play_round(a, s)
        for a, seeds in ((arena, normal), (arena.swapped(), swapped))
        for s in seeds
    ]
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
