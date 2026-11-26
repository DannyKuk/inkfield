"""Sanity: the bots measure balance (mirrored map fair, one-sided cover not)."""

import pytest

from app.bots import Arena, run
from app.layout import Layout
from tests.test_bots_sim import MIRROR_W, mirrored, rect

FAIR_ROUNDS = 2000  # per arrangement: one arrangement alone has a standard error of 1.1 points
PLANTED_ROUNDS = 500  # the planted gap is about 35 points wide
SEED = 0
FAIR_BAND = (0.45, 0.55)
B_SIDE_COVER = [(35, 24, 37, 26), (32, 27, 34, 29), (38, 20, 40, 22)]
OFF_LANE_ROUNDS = 300  # the gap is about 35 points wide
OFF_LANE_COVER = (22, 27.5, 23, 28.5)  # 2 m beside A's main fight spot, touching no lane
FIGHT_SPOT = (24.75, 26.25)  # where A's rushers meet B's, who stand at its mirror image


def only_b_has_cover() -> Layout:
    """The mirrored map with A's low cover removed and low cover on B's side of the middle."""
    data = mirrored().model_dump()
    data["covers"] = [
        c for c in data["covers"] if c["height"] == "full" or min(x for x, _ in c["points"]) > 30
    ]
    data["covers"] += [{"points": rect(*r), "height": "low"} for r in B_SIDE_COVER]
    return Layout.model_validate(data)


def only_b_has_off_lane_cover() -> Layout:
    """The mirrored map with its low covers swapped for one beside B's fight spot, off the lanes."""
    data = mirrored().model_dump()
    data["covers"] = [c for c in data["covers"] if c["height"] == "full"]
    x0, y0, x1, y1 = OFF_LANE_COVER
    data["covers"].append({"points": rect(MIRROR_W - x1, y0, MIRROR_W - x0, y1), "height": "low"})
    return Layout.model_validate(data)


@pytest.fixture(scope="module")
def fair():
    return run(mirrored(), rounds=FAIR_ROUNDS, seed=SEED)


@pytest.fixture(scope="module")
def planted():
    return run(only_b_has_cover(), rounds=PLANTED_ROUNDS, seed=SEED, workers=1)


def test_mirrored_map_is_fair_on_both_sides(fair):
    lo, hi = FAIR_BAND
    assert lo <= fair.spawn_a_win_rate <= hi
    assert lo <= fair.normal.a_win_rate <= hi
    assert lo <= fair.swapped.a_win_rate <= hi
    assert fair.normal.draws + fair.swapped.draws < 0.1 * 2 * FAIR_ROUNDS


def test_no_cover_on_a_side_gives_a_below_45_percent(planted):
    assert planted.spawn_a_win_rate < 0.45
    assert planted.spawn_a_win_ci95[1] < 0.45  # not a chance dip
    # the disadvantage follows the spawn: with the sides swapped, team A starts on the covered side
    assert planted.normal.a_win_rate < 0.45
    assert planted.swapped.a_win_rate > 0.55


def test_cover_off_the_lanes_counts_in_a_fight():
    layout = only_b_has_off_lane_cover()
    arena = Arena(layout)
    lanes = {i for team in "AB" for lane in arena.lanes[team].values() for i in lane.cells}
    assert not any(arena.cover.flat[i] for i in lanes)  # no bot ever walks next to it
    b_spot = arena.index(arena.grid.cell_of((MIRROR_W - FIGHT_SPOT[0], FIGHT_SPOT[1])))
    a_spot = arena.index(arena.grid.cell_of(FIGHT_SPOT))
    assert arena.in_cover(b_spot, a_spot) and not arena.in_cover(a_spot, b_spot)
    result = run(layout, rounds=OFF_LANE_ROUNDS, seed=SEED, workers=1)
    assert result.spawn_a_win_ci95[1] < 0.45
