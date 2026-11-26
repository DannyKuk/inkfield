"""Bot simulation: the same seed gives the same round."""

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from app.bots import Arena, play_round
from app.bots.sim import HP, ROLES, TIME_LIMIT_S
from app.layout import Layout
from app.rules.grid import Grid

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}-sketch.layout.json").read_text())


@pytest.fixture(scope="module")
def paper() -> Arena:
    return Arena(load("paper"))


@pytest.fixture(scope="module")
def digital() -> Arena:
    return Arena(load("digital"))


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


MIRROR_W = 60.5  # the axis x = 30.25 is the centre of a grid cell, so the grid mirrors exactly


def mirrored(low: tuple[float, float, float, float] = (24, 16, 26, 19)) -> Layout:
    """A 60.5 x 40 m arena, left half mirrored onto the right; markers on cell centres."""
    x0, y0, x1, y1 = low  # the left low cover
    left = [((20, 5), (20, 17)), ((20, 23), (20, 35)), ((12, 12), (20, 12)), ((12, 28), (20, 28))]
    outline = [
        ((2, 2), (MIRROR_W - 2, 2)),
        ((MIRROR_W - 2, 2), (MIRROR_W - 2, 38)),
        ((MIRROR_W - 2, 38), (2, 38)),
        ((2, 38), (2, 2)),
    ]
    right = [((MIRROR_W - a[0], a[1]), (MIRROR_W - b[0], b[1])) for a, b in left]
    walls = left + right + outline
    covers = [
        {"points": rect(x0, y0, x1, y1), "height": "low"},
        {"points": rect(MIRROR_W - x1, y0, MIRROR_W - x0, y1), "height": "low"},
        {"points": rect(28.25, 14, 32.25, 26), "height": "full"},
    ]
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [MIRROR_W, 40.0],
            "walls": [{"a": list(a), "b": list(b)} for a, b in walls],
            "covers": covers,
            "markers": {
                "spawn_a": [6.25, 20.25],
                "spawn_b": [MIRROR_W - 6.25, 20.25],
                "objective": [30.25, 31.25],
            },
        }
    )


def test_same_seed_same_round(paper, digital):
    for arena in (paper, digital):
        for seed in (0, 1, 7, 123):
            assert play_round(arena, seed) == play_round(arena, seed)


def test_same_seed_same_round_on_a_fresh_arena():
    # nothing leaks between arenas or from a warm line-of-sight cache
    first, second = Arena(load("digital")), Arena(load("digital"))
    for seed in range(5):
        play_round(first, seed + 100)  # warm only one of them
    for seed in range(10):
        assert play_round(first, seed, record=True) == play_round(second, seed, record=True)


def test_round_order_does_not_matter(digital):
    forward = [play_round(digital, s) for s in range(8)]
    backward = [play_round(digital, s) for s in reversed(range(8))][::-1]
    assert forward == backward


def test_seeds_differ(digital):
    rounds = [play_round(digital, s) for s in range(30)]
    assert len({(r.t, r.plans["A"], r.plans["B"], len(r.kills)) for r in rounds}) > 5
    assert {r.winner for r in rounds} >= {"A", "B"}


def test_round_result_makes_sense(digital):
    for seed in range(20):
        r = play_round(digital, seed)
        assert r.how in ("elimination", "capture", "timeout")
        assert 0 <= r.t <= TIME_LIMIT_S
        assert all(isinstance(k.pos[0], float) and 0 <= k.t <= r.t for k in r.kills)
        assert r.plans["A"] in ROLES and r.plans["B"] in ROLES
        lost = {team: sum(k.victim == team for k in r.kills) for team in "AB"}
        assert all(n <= 5 for n in lost.values())
        if r.how == "elimination" and r.winner:
            loser = "B" if r.winner == "A" else "A"
            assert lost[loser] == 5
        assert r.frames is None
    assert len(play_round(digital, 3, record=True).frames[0]) == 10
    assert HP == 3


def test_lanes_are_float64_metres_on_free_cells(paper):
    for team in "AB":
        for lane in paper.lanes[team].values():
            assert all(isinstance(v, float) for v in lane.along_m)
            assert all(not paper.blocked.flat[i] for i in lane.cells)
            for (p, q), (a, b) in zip(
                zip(lane.xy, lane.xy[1:], strict=False),
                zip(lane.along_m, lane.along_m[1:], strict=False),
                strict=False,
            ):
                step = math.dist(p, q)
                assert step in (pytest.approx(0.5), pytest.approx(0.5 * 2**0.5))
                assert b - a == pytest.approx(step)
    assert paper.field(paper.x, np.ones(paper.blocked.shape)).dtype == np.float64


def test_static_walks_on_the_paper_sketch(paper):
    assert paper.static_path_m == {
        "A": pytest.approx(29.5, abs=1.0),
        "B": pytest.approx(12.0, abs=1.0),
    }


def test_mirrored_map_is_symmetric_where_it_should_be():
    arena = Arena(mirrored())
    assert arena.static_path_m["A"] == pytest.approx(arena.static_path_m["B"], abs=0.5)
    wins = [play_round(arena, s).winner for s in range(60)]
    assert {"A", "B"} <= set(wins)


def test_mirrored_map_is_mirror_symmetric_on_the_grid():
    layout = mirrored()
    arena = Arena(layout)
    cols = arena.cols
    assert np.array_equal(
        Grid.from_layout(layout).blocked, Grid.from_layout(layout).blocked[:, ::-1]
    )
    assert np.array_equal(arena.blocked, arena.blocked[:, ::-1])
    assert np.array_equal(arena.cover, arena.cover[:, ::-1])
    (ra, ca), (rb, cb) = arena.spawn["A"], arena.spawn["B"]
    assert (ra, ca + cb) == (rb, cols - 1)
    assert arena.x[1] == cols // 2  # X's cell is the middle column


@pytest.mark.parametrize("low", [(24, 16, 26, 19), (28.75, 26.5, 29.75, 27.5)])  # no fight, a fight
def test_mirrored_map_gives_no_spawn_an_edge(low):
    # the same seed from the other spawn plays the mirror image of the round
    arena = Arena(mirrored(low))
    swapped, cols = arena.swapped(), arena.cols

    def mirror(cells: tuple[int, ...]) -> tuple[int, ...]:
        return tuple(r * cols + cols - 1 - c for r, c in (divmod(i, cols) for i in cells))

    for key, lane in arena.lanes["A"].items():
        assert mirror(lane.cells) == arena.lanes["B"][key].cells
    for seed in range(100):
        normal, other = play_round(arena, seed), play_round(swapped, seed)
        kills = [dataclasses.replace(k, pos=(MIRROR_W - k.pos[0], k.pos[1])) for k in normal.kills]
        assert dataclasses.replace(normal, kills=kills) == other


def test_layout_is_not_changed():
    layout = load("digital")
    before = layout.model_dump()
    play_round(Arena(layout), 1)
    assert layout.model_dump() == before
    assert dataclasses.is_dataclass(play_round(Arena(layout), 1))
