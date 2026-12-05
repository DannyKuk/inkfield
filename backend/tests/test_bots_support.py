"""Support walks its flankers' route when it is a different way to X than rush's lane."""

import dataclasses
import random

import pytest

from app.bots import Arena, play_round, sim
from app.bots import flank as fl
from app.bots.sim import flank_lanes, support_lanes
from tests.test_bots_flank import (
    _with,
    at_placements,
    found,
    one_door,
    open_ground,
    search,
    v3,
)
from tests.test_bots_sim import load
from tests.test_bots_spread import v2


@pytest.fixture(scope="module")
def v2_arenas() -> list[Arena]:
    return at_placements(v2())


@pytest.fixture(scope="module")
def paper() -> Arena:
    return at_placements(load("paper"))[0]


@pytest.fixture(scope="module")
def digital() -> Arena:
    return at_placements(load("digital"))[0]


@pytest.fixture(scope="module")
def whiteboard() -> list[Arena]:
    return at_placements(load("whiteboard"))


def today(arena: Arena, flanks: dict) -> dict:
    """Support as it was before: its own careful lane."""
    return {t: arena.lanes[t][1] for t in "AB"}


def draws(seed: int) -> dict[str, float]:
    d = random.Random(seed + 1)
    return {"A": d.random(), "B": d.random()}


def seed_where(arena: Arena, team: str, on_alt: bool) -> int:
    """A seed on which the team's flankers take the second route (or today's)."""
    mix = arena.flank_mix[team]
    assert mix is not None
    return next(s for s in range(5000) if (draws(s)[team] < mix.share) == on_alt)


# "distinct" is the flank mix's meaning


def test_a_lane_is_distinct_from_rush_when_it_passes_an_island_on_the_other_side(v2_arenas):
    a = v2_arenas[0]
    s, isl = search(a, "A"), found(a)
    rush, flank = a.lanes["A"][0], a.lanes["A"][2]
    assert fl.separation(rush, flank) > fl.SEPARATION_M
    assert fl.distinct(s, isl, rush, flank)
    assert not fl.distinct(s, isl, rush, rush)  # no distance
    assert not fl.distinct(s, [], rush, flank)  # no island to pass


def test_open_ground_is_not_a_second_way_however_far_apart_the_lanes_run():
    a = at_placements(open_ground("full"))[0]
    rush, flank = a.lanes["A"][0], a.lanes["A"][2]
    assert fl.separation(rush, flank) >= fl.SEPARATION_M
    assert a.flank_apart["A"] == (False, False)


def test_distinct_from_rush_agrees_with_the_flank_mix_s_own_test_on_its_candidates(v2_arenas):
    """A candidate is on the other side of its island by construction; the 6 m is what is left."""
    a = v2_arenas[0]
    for team in "AB":
        s, isl = search(a, team), found(a)
        for c in fl.candidates(s, isl):
            assert fl.distinct(s, isl, s.today, c.alt) == (c.sep_m >= fl.SEPARATION_M)


def test_a_parallel_corridor_less_than_6_m_away_is_not_distinct(v3_arenas):
    a = v3_arenas[1]
    s, isl = search(a, "A"), found(a)
    copy = min(fl.candidates(s, isl), key=lambda c: c.alt_cost)
    assert copy.sep_m < fl.SEPARATION_M
    assert not fl.distinct(s, isl, s.today, copy.alt)


@pytest.fixture(scope="module")
def v3_arenas() -> list[Arena]:
    return at_placements(v3())


# the case table: one way to X


@pytest.mark.parametrize("height", ["low", "full"])
@pytest.mark.parametrize("make", [open_ground, one_door])
def test_with_one_way_to_x_support_walks_today_s_lane_and_the_rounds_are_today_s(
    make, height, monkeypatch
):
    for a in at_placements(make(height))[:2]:
        assert a.flank_apart == {"A": (False, False), "B": (False, False)}
        for seed in range(30):
            got = support_lanes(a, flank_lanes(a, seed))
            assert all(got[t] is a.lanes[t][1] for t in "AB")
        built = [play_round(a, seed) for seed in range(30)]
        monkeypatch.setattr(sim, "support_lanes", today)
        assert [play_round(a, seed) for seed in range(30)] == built
        monkeypatch.undo()


def test_a_team_whose_flank_route_is_never_distinct_plays_today_s_rounds(v2_arenas, monkeypatch):
    """Whatever it draws, support stays on its lane: the same rounds as before, round for round."""
    a = _with(v2_arenas[0])
    a.flank_apart = {"A": (False, False), "B": (False, False)}
    built = [play_round(a, seed) for seed in range(30)]
    monkeypatch.setattr(sim, "support_lanes", today)
    assert [play_round(a, seed) for seed in range(30)] == built


# flankers on the cheapest route, on the alternative


def test_support_walks_with_the_flankers_on_the_cheapest_route(v2_arenas):
    for a in v2_arenas:
        for team in "AB":
            assert a.flank_apart[team] == (True, True)
            seed = seed_where(a, team, on_alt=False)
            flanks = flank_lanes(a, seed)
            assert flanks[team] is a.lanes[team][2]
            assert support_lanes(a, flanks)[team] is a.lanes[team][2]


def test_support_walks_with_the_flankers_on_the_alternative(v2_arenas):
    for a in v2_arenas:
        for team in "AB":
            mix = a.flank_mix[team]
            assert mix is not None
            flanks = flank_lanes(a, seed_where(a, team, on_alt=True))
            assert flanks[team] is mix.alt
            assert support_lanes(a, flanks)[team] is mix.alt


def test_a_tie_follows_the_flankers_draw_with_no_tie_break_of_its_own(whiteboard):
    a = whiteboard[1]  # B's two routes cost the same to 0.1 %
    mix = a.flank_mix["B"]
    assert mix is not None and abs(mix.delta) < 0.001 and abs(mix.share - 0.5) < 0.01
    got = {"today": 0, "alt": 0}
    for seed in range(200):
        flanks = flank_lanes(a, seed)
        assert support_lanes(a, flanks)["B"] is flanks["B"]
        got["alt" if flanks["B"] is mix.alt else "today"] += 1
    assert min(got.values()) > 60


def test_a_very_long_flank_route_is_walked_with_the_flankers_all_the_same(whiteboard):
    a = whiteboard[0]
    today_lane, rush = a.lanes["B"][2], a.lanes["B"][0]
    assert today_lane.length_m > 1.5 * rush.length_m
    flanks = flank_lanes(a, seed_where(a, "B", on_alt=False))
    assert support_lanes(a, flanks)["B"] is today_lane


# the flankers' route is not distinct from rush


def test_flankers_on_rush_s_lane_leave_support_on_its_own_and_an_alternative_takes_it(paper):
    """Paper B stands 12 m from X: today's flank lane is the rush lane, the alternative is not."""
    assert paper.flank_apart["B"] == (False, True)
    assert paper.lanes["B"][2].cells == paper.lanes["B"][0].cells
    flanks = flank_lanes(paper, seed_where(paper, "B", on_alt=False))
    assert support_lanes(paper, flanks)["B"] is paper.lanes["B"][1]
    mix = paper.flank_mix["B"]
    assert mix is not None
    flanks = flank_lanes(paper, seed_where(paper, "B", on_alt=True))
    assert support_lanes(paper, flanks)["B"] is mix.alt


def test_an_alternative_that_is_not_distinct_from_rush_leaves_support_on_its_own_lane(digital):
    """Digital A: today's flank lane is a way of its own, the alternative is not. Support doesn't
    switch to the lane the flankers left."""
    assert digital.flank_apart["A"] == (True, False)
    flanks = flank_lanes(digital, seed_where(digital, "A", on_alt=False))
    assert support_lanes(digital, flanks)["A"] is digital.lanes["A"][2]
    flanks = flank_lanes(digital, seed_where(digital, "A", on_alt=True))
    mix = digital.flank_mix["A"]
    assert mix is not None and flanks["A"] is mix.alt
    got = support_lanes(digital, flanks)["A"]
    assert got is digital.lanes["A"][1] and got is not digital.lanes["A"][2]


# the plans


def _walkers(arena: Arena, seed: int, roles: set[str], team: str = "A") -> tuple[int, set]:
    """How many of the team's bots of these roles there are, and the points they walked."""
    r = play_round(arena, seed, record=True)
    assert r.frames is not None
    ids = [i for i, (t, _, _, role) in enumerate(r.frames[0]) if t == team and role in roles]
    return len(ids), {frame[i][1] for frame in r.frames for i in ids}


@pytest.mark.parametrize(("plan", "on_route"), [("split", 3), ("rush", 2), ("default", 2)])
def test_every_plan_puts_support_and_the_flankers_on_the_flank_route(v2_arenas, plan, on_route):
    """Split: 1 rush, 3 on the flank route, the anchor. Rush: 3 rush, 2 on it. Default: 2 on it."""
    a = _with(v2_arenas[0], B=None)
    mix = a.flank_mix["A"]
    assert mix is not None
    always = _with(a, A=dataclasses.replace(mix, share=1.0))
    seed = next(s for s in range(60) if play_round(always, s).plans["A"] == plan)
    n, walked = _walkers(always, seed, {"support", "flank"})
    assert n == on_route
    assert walked <= {always.drawn(p) for p in mix.alt.xy}


def test_the_rush_lane_keeps_its_rushers(v2_arenas):
    a = _with(v2_arenas[0], B=None)
    mix = a.flank_mix["A"]
    assert mix is not None
    always = _with(a, A=dataclasses.replace(mix, share=1.0))
    seed = next(s for s in range(60) if play_round(always, s).plans["A"] == "rush")
    n, walked = _walkers(always, seed, {"rush"})
    assert n == 3
    assert walked <= {always.drawn(p) for p in a.lanes["A"][0].xy}


# the sides


def test_the_swapped_arena_swaps_what_is_distinct(paper):
    swapped = paper.swapped()
    assert swapped.flank_apart == {"A": paper.flank_apart["B"], "B": paper.flank_apart["A"]}
    assert paper.flank_apart["A"] != paper.flank_apart["B"]


def test_each_team_s_support_follows_its_own_routes_with_the_sides_swapped(paper):
    swapped = paper.swapped()
    for seed in range(40):
        flanks = flank_lanes(swapped, seed)
        got = support_lanes(swapped, flanks)
        # swapped A is paper's B: flank lane = rush lane, so support stays on its own lane
        # unless the flankers draw the distinct alternative
        mix = swapped.flank_mix["A"]
        assert mix is not None
        assert got["A"] is (mix.alt if flanks["A"] is mix.alt else swapped.lanes["A"][1])


def test_support_adds_no_draw_to_the_round(v2_arenas, monkeypatch):
    """The plans and the flank draw are the same wherever support walks."""
    a = v2_arenas[0]
    built = [play_round(a, seed).plans for seed in range(30)]
    monkeypatch.setattr(sim, "support_lanes", today)
    assert [play_round(a, seed).plans for seed in range(30)] == built
