"""Flankers mix two distinct routes: islands, the rule's cases, the draw, and exact pruning."""

import dataclasses
import random

import numpy as np
import pytest

from app.bots import Arena, play_round, run
from app.bots import flank as fl
from app.bots.arena import _islands, placed
from app.bots.playtest import PLACEMENTS
from app.bots.sim import flank_lanes
from app.layout import Layout
from app.rules.grid import Grid
from tests.test_bots_sim import load
from tests.test_bots_spread import FIXTURES, v2, v3

# the hand-built maps of the rule's case table


def _box(w: float, h: float, m: float = 0.5) -> list[dict]:
    p = [(m, m), (w - m, m), (w - m, h - m), (m, h - m)]
    return [{"a": p[i], "b": p[(i + 1) % 4]} for i in range(4)]


def _square(cx: float, cy: float, s: float, height: str) -> dict:
    h = s / 2
    return {"points": [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h)],
            "height": height}  # fmt: skip


def open_ground(height: str, size: float = 1.0) -> Layout:
    """Open ground, a 1 m crate or pillar on the straight line from spawn A to X."""
    return Layout.model_validate({
        "version": 1, "size_m": (60.0, 40.0), "walls": _box(60, 40),
        "covers": [_square(19.0, 26.0, size, height)],
        "markers": {"spawn_a": (8.0, 32.0), "spawn_b": (52.0, 8.0), "objective": (30.0, 20.0)},
    })  # fmt: skip


def one_door(height: str) -> Layout:
    """X in a room whose only door is 4 m wide, a 1.5 m crate or pillar inside."""
    door = [{"a": (45.0, 0.5), "b": (45.0, 18.0)}, {"a": (45.0, 22.0), "b": (45.0, 39.5)}]
    return Layout.model_validate({
        "version": 1, "size_m": (60.0, 40.0), "walls": _box(60, 40) + door,
        "covers": [_square(50.0, 20.0, 1.5, height)],
        "markers": {"spawn_a": (8.0, 10.0), "spawn_b": (8.0, 30.0), "objective": (54.0, 20.0)},
    })  # fmt: skip


def at_placements(layout: Layout) -> list[Arena]:
    """The map at the four placements, unnudged: the spread would blur the case table's numbers."""
    return [Arena(placed(layout, off), offset=off) for off in PLACEMENTS]


def found(arena: Arena) -> list[fl.Island]:
    g = Grid.from_layout(arena.layout)
    return _islands(arena.layout, g, arena.blocked, arena.outside)


def search(arena: Arena, team: str) -> fl.Search:
    """The search `Arena` ran, rebuilt from its rush lane and openness."""
    near = np.zeros(arena.blocked.shape, bool)
    for i in arena.lanes[team][0].cells:
        y, x = divmod(i, arena.cols)
        near[max(0, y - 8) : y + 9, max(0, x - 8) : x + 9] = True
    cost = 1.0 + 4.0 * near + 1.0 * arena.open
    return fl.Search(arena, team, cost, arena.field(arena.x, cost))


@pytest.fixture(scope="module")
def v2_arenas() -> list[Arena]:
    return at_placements(v2())


@pytest.fixture(scope="module")
def v3_arenas() -> list[Arena]:
    return at_placements(v3())


# islands


def _islands_of(grid: list[str]) -> list[fl.Island]:
    cells = np.array([[c == "#" for c in row] for row in grid])
    return fl.islands(cells, 0.5)


def test_an_island_is_8_connected_and_off_the_sheets_edge():
    found = _islands_of([
        "#.......",
        "........",
        "..#.....",
        "...#....",
        "......##",
        "........",
    ])  # fmt: skip
    assert len(found) == 1  # the corner and right-edge groups touch the edge
    (isl,) = found
    assert (isl.top, isl.col, isl.bottom, isl.bottom_col) == (2, 2, 3, 3)
    assert isl.size_m == 1.0  # two cells diagonally: a 2-cell box


def test_low_cover_is_no_island_but_walls_full_cover_and_holes_are():
    blocked = np.array([[1, 1, 1, 1, 1]], bool)
    off_map = np.array([[0, 0, 0, 1, 1]], bool)
    walls_full = np.array([[1, 0, 1, 0, 0]], bool)  # the second is low cover
    # the last cell is low cover and off the map: ground off the map always counts
    assert fl.sight_blockers(blocked, off_map, walls_full).tolist() == [
        [True, False, True, True, True]
    ]


def test_the_share_is_half_at_a_tie_and_falls_with_the_extra_cost():
    assert fl.share(0.0) == 0.5
    assert fl.share(0.016) == pytest.approx(0.443, abs=1e-3)
    assert fl.share(0.3) < 0.02 < fl.share(0.27)
    assert fl.share(-0.002) > 0.5


# the case table


def test_v2_a_takes_the_other_side_of_the_wall_in_two_rounds_of_five(v2_arenas):
    for a in v2_arenas:
        mix = a.flank_mix["A"]
        assert mix is not None
        today = a.lanes["A"][2]
        assert 35.5 < today.length_m < 36.5  # west of the wall
        assert 53.0 < mix.alt.length_m < 54.0  # round its east end
        assert 0.015 < mix.delta < 0.039
        assert 0.36 < mix.share < 0.45
        assert fl.separation(today, mix.alt) > 12


def test_v2_b_takes_the_other_end_of_the_full_cover(v2_arenas):
    for a in v2_arenas:
        mix = a.flank_mix["B"]
        assert mix is not None
        assert 0.008 < mix.delta < 0.028
        assert 0.40 <= mix.share <= 0.48
        assert 9.3 < fl.separation(a.lanes["B"][2], mix.alt) < 9.8


@pytest.mark.parametrize("height", ["low", "full"])
def test_a_crate_or_pillar_in_open_ground_gives_no_second_route(height):
    for a in at_placements(open_ground(height)):
        assert all(i.size_m < fl.MIN_ISLAND_M for i in found(a))
        assert a.flank_mix == {"A": None, "B": None}


@pytest.mark.parametrize("height", ["low", "full"])
def test_one_door_to_x_gives_no_second_route(height):
    for a in at_placements(one_door(height)):
        assert a.flank_mix == {"A": None, "B": None}


def test_a_6_m_low_cover_is_no_island_but_a_6_m_full_cover_is():
    (low,) = at_placements(open_ground("low", 6.0))[:1]
    (full,) = at_placements(open_ground("full", 6.0))[:1]
    assert found(low) == []
    assert [round(i.size_m, 1) for i in found(full)] == [6.0]


@pytest.mark.parametrize(("height", "wins"), [("low", (98, 100)), ("full", (101, 100))])
def test_a_map_with_no_second_route_plays_main_s_rounds(height, wins):
    """Pinned from main before the mix: the same wins for both arrangements, round for round."""
    r = run(one_door(height), rounds=200, seed=0, workers=1)
    assert (r.normal.a_wins, r.swapped.a_wins) == wins


def test_a_parallel_corridor_behind_one_wall_is_not_a_second_route(v3_arenas):
    a = v3_arenas[1]
    s = search(a, "A")
    near = {c.island: c for c in fl.candidates(s, found(a))}
    copy = min(near.values(), key=lambda c: c.alt_cost)  # the cheapest other side of anything
    assert copy.sep_m < fl.SEPARATION_M and 4.5 < copy.sep_m < 4.7
    assert 0.010 < copy.delta < 0.012
    mix = a.flank_mix["A"]
    assert mix is not None and mix.island != copy.island  # the next one, past the 6 m line
    assert near[mix.island].sep_m > 11 and 0.011 < mix.delta < 0.013


def test_a_second_route_30_percent_costlier_plays_in_a_few_rounds():
    for a in at_placements(load("paper")):
        mix = a.flank_mix["B"]
        assert mix is not None
        assert 0.26 < mix.delta < 0.38
        assert 0.004 < mix.share < 0.025
        assert 13.9 < fl.separation(a.lanes["B"][2], mix.alt) < 14.6


def test_the_second_route_may_cost_less_than_todays_flank_lane(v3_arenas):
    """Today's lane walks the field greedily, so the other side can come out a little cheaper."""
    mix = v3_arenas[0].flank_mix["A"]
    assert mix is not None and -0.003 < mix.delta < 0 and mix.share > 0.5


# exact search


@pytest.mark.parametrize("name", ["paper", "digital", "whiteboard", "arena.layout.json"])
def test_pruning_never_changes_the_pick(name):
    layout = (
        load(name) if "." not in name else Layout.model_validate_json((FIXTURES / name).read_text())
    )
    for a in at_placements(layout):
        isl = found(a)
        for team in "AB":
            s = search(a, team)
            full = fl.second_route(s, isl, prune=False)
            fast = fl.second_route(s, isl)
            assert (full is None) == (fast is None)
            if full and fast:
                assert (fast.island, fast.alt.cells) == (full.island, full.alt.cells)
                assert fast.delta == pytest.approx(full.delta, abs=1e-12)
            mix = a.flank_mix[team]
            assert (mix and mix.alt.cells) == (full and full.alt.cells)


def test_today_s_side_walked_on_the_two_layer_field_is_today_s_lane(v2_arenas):
    """Both routes walk one field, so a route keeps its lane when the two swap places."""
    for a in v2_arenas:
        for team in "AB":
            s = search(a, team)
            mix = a.flank_mix[team]
            assert mix is not None
            isl = next(i for i in found(a) if i.id == mix.island)
            f2 = s.field(isl, s.limit)
            side = s.parity(s.today, isl)
            assert s.descend(f2, side, isl).cells == s.today.cells
            assert s.descend(f2, 1 - side, isl).cells == mix.alt.cells


def test_a_lower_bound_never_exceeds_the_route_it_bounds(v2_arenas):
    for a in v2_arenas:
        isl = found(a)
        for team in "AB":
            s = search(a, team)
            bounds = dict(zip((i.id for i in isl), s.lower_bounds(isl), strict=True))
            for c in fl.candidates(s, isl):
                assert bounds[c.island] <= c.alt_cost * (1 + 1e-9)


# the draw


def test_the_swapped_arena_swaps_the_second_routes(v2_arenas):
    a = v2_arenas[0]
    assert a.swapped().flank_mix == {"A": a.flank_mix["B"], "B": a.flank_mix["A"]}


def test_each_team_draws_once_a_round_from_its_own_generator(v2_arenas):
    a = v2_arenas[0]
    for seed in range(20):
        draw = random.Random(seed + 1)
        lanes = flank_lanes(a, seed)
        for team in "AB":
            mix = a.flank_mix[team]
            assert mix is not None
            want = mix.alt if draw.random() < mix.share else a.lanes[team][2]
            assert lanes[team] is want


def _with(arena: Arena, **mix) -> Arena:
    other = Arena.__new__(Arena)
    other.__dict__.update(arena.__dict__)
    other.flank_mix = {**arena.flank_mix, **mix}
    return other


def test_a_team_without_a_second_route_plays_today_s_rounds(v2_arenas):
    """The draw never touches the round's own dice: a second route that never plays (share 0)
    gives the same rounds as none, and with none at all the rounds are today's."""
    a = v2_arenas[0]
    mix = a.flank_mix["B"]
    assert mix is not None
    none = _with(a, A=None, B=None)
    never = _with(a, A=None, B=dataclasses.replace(mix, share=0.0))
    for seed in range(30):
        assert flank_lanes(none, seed) == {t: a.lanes[t][2] for t in "AB"}
        assert play_round(never, seed) == play_round(none, seed)


def test_the_flankers_of_a_team_all_walk_the_drawn_route(v2_arenas):
    a = _with(v2_arenas[0], B=None)
    mix = a.flank_mix["A"]
    assert mix is not None
    always = _with(a, A=dataclasses.replace(mix, share=1.0))
    for seed in range(10):
        r = play_round(always, seed, record=True)
        if r.plans["A"] == "split":  # two flankers
            break
    else:
        pytest.fail("no split plan in 10 seeds")
    assert r.frames is not None
    flankers = [
        i for i, (team, _, _, role) in enumerate(r.frames[0]) if team == "A" and role == "flank"
    ]
    assert len(flankers) == 2
    alt = {a.drawn(p) for p in mix.alt.xy}
    today = {a.drawn(p) for p in a.lanes["A"][2].xy}
    walked = {frame[i][1] for frame in r.frames for i in flankers}
    assert walked <= alt and not walked <= today
