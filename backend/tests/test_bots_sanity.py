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
OFF_LANE_ROUNDS = 300  # the gap is about 25 points wide
OFF_LANE_COVER = (28.75, 26.5, 29.75, 27.5)  # A's; B's mirror copy is about 2 m off B's lane
B_SPOT, A_SHOOTER = (35.25, 26.75), (24.75, 26.25)  # B's rushers are most often shot here


def only_b_has_cover() -> Layout:
    """The mirrored map with A's low cover removed and low cover on B's side of the middle."""
    data = mirrored().model_dump()
    data["covers"] = [
        c for c in data["covers"] if c["height"] == "full" or min(x for x, _ in c["points"]) > 30
    ]
    data["covers"] += [{"points": rect(*r), "height": "low"} for r in B_SIDE_COVER]
    return Layout.model_validate(data)


def only_b_has_off_lane_cover() -> Layout:
    """The mirrored map with low cover off the lanes near the middle; A's removed."""
    data = mirrored(OFF_LANE_COVER).model_dump()
    data["covers"] = [
        c for c in data["covers"] if c["height"] == "full" or min(x for x, _ in c["points"]) > 30
    ]
    return Layout.model_validate(data)


def off_lane_cover_for(sides: str) -> Layout:
    """The mirrored map with the off-lane low cover kept for the sides named ("A", "B" or "")."""
    data = mirrored(OFF_LANE_COVER).model_dump()
    keep = {"A": lambda x: x < 30, "B": lambda x: x > 30}
    data["covers"] = [
        c
        for c in data["covers"]
        if c["height"] == "full" or any(keep[s](min(x for x, _ in c["points"])) for s in sides)
    ]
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
    b_spot, a_shooter = (arena.index(arena.grid.cell_of(p)) for p in (B_SPOT, A_SHOOTER))
    east = arena.index(arena.grid.cell_of((MIRROR_W - A_SHOOTER[0] + 10, A_SHOOTER[1])))
    # a short walk west puts B's cover between the bot and A's shooter, never one behind it
    assert arena.in_cover(b_spot, a_shooter) and not arena.in_cover(b_spot, east)
    result = run(layout, rounds=OFF_LANE_ROUNDS, seed=SEED, workers=1)
    assert result.spawn_a_win_ci95[1] < 0.45


def test_cover_off_the_lanes_on_a_side_moves_its_share_up():
    only_a = run(off_lane_cover_for("A"), rounds=OFF_LANE_ROUNDS, seed=SEED, workers=1)
    neither = run(off_lane_cover_for(""), rounds=OFF_LANE_ROUNDS, seed=SEED, workers=1)
    assert only_a.spawn_a_win_ci95[0] > neither.spawn_a_win_ci95[1]  # intervals apart


def test_low_cover_shields_only_from_the_front():
    arena = Arena(only_b_has_off_lane_cover())
    x1, y0, y1 = MIRROR_W - OFF_LANE_COVER[0], OFF_LANE_COVER[1], OFF_LANE_COVER[3]
    behind = arena.index(arena.grid.cell_of((x1 + 0.75, (y0 + y1) / 2)))  # just east of B's cover
    west, east = (arena.index(arena.grid.cell_of((x, (y0 + y1) / 2))) for x in (20.25, 50.25))
    assert arena.cover.flat[behind]
    assert arena.in_cover(behind, west) and not arena.in_cover(behind, east)
