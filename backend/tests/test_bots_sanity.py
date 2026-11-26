"""Sanity: the bots measure balance (mirrored map fair, one-sided cover not)."""

import pytest

from app.bots import run
from app.layout import Layout
from tests.test_bots_sim import mirrored, rect

FAIR_ROUNDS = 2000  # per arrangement: one arrangement alone has a standard error of 1.1 points
PLANTED_ROUNDS = 500  # the planted gap is about 30 points wide
SEED = 0
FAIR_BAND = (0.45, 0.55)
B_SIDE_COVER = [(35, 24, 37, 26), (32, 27, 34, 29), (38, 20, 40, 22)]


def only_b_has_cover() -> Layout:
    """The mirrored map with A's low cover removed and low cover on B's side of the middle."""
    data = mirrored().model_dump()
    data["covers"] = [
        c for c in data["covers"] if c["height"] == "full" or min(x for x, _ in c["points"]) > 30
    ]
    data["covers"] += [{"points": rect(*r), "height": "low"} for r in B_SIDE_COVER]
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
