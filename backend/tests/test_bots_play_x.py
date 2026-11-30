"""Playing for X: when the anchor leaves to retake X, fight numbers, and the tick cap."""

import dataclasses
import math
import statistics

import pytest

from app.agent.fix_contract import FixOption
from app.bots import Arena, run
from app.bots.playtest import round_seeds
from app.bots.sim import HP, Bot, hit_chance, play_round, retake, take_hits
from app.fixes import cards, config, describe, rank
from app.fixes import round as fix_round
from app.fixes.actions import MoveSpawn
from app.layout import Layout
from tests.test_bots_objective import FAR_A, FAR_B, X, bot_at, box
from tests.test_bots_sim import load

ROOMS = [
    ((2, 6), (8, 6)), ((8, 6), (8, 14)), ((8, 14), (2, 14)), ((2, 14), (2, 6)),  # around A
    ((22.5, 6), (28.5, 6)), ((28.5, 6), (28.5, 14)), ((28.5, 14), (22.5, 14)),
    ((22.5, 14), (22.5, 6)),  # around B: nobody meets and nobody reaches X
]  # fmt: skip


def rooms():
    return box((30.5, 20.5), walls=ROOMS, spawn_a=(5.25, 10.25), spawn_b=(25.25, 10.25))


@pytest.fixture(scope="module")
def arena() -> Arena:
    return Arena(box((30.5, 20.5)))


def anchor_at(arena: Arena, p, i: int = 0) -> Bot:
    bot = bot_at(arena, "A", p, i)
    bot.role, bot.phase = "anchor", "hold"
    return bot


@pytest.mark.parametrize(
    ("b_clock", "a_on_x", "a_left", "leaves"),
    [
        (0.0, False, 3, False),  # nobody on X: the anchor watches
        (3.75, False, 3, False),  # B holds, under half way: rushers retake first
        (4.0, False, 3, True),  # half way to B's capture: the anchor goes too
        (5.0, True, 3, False),  # an A bot contests X: not lost
        (0.0, False, 1, True),  # the anchor is A's last bot
    ],
    ids=["watching", "B under half way", "B half way", "A contests", "last bot"],
)
def test_the_anchor_leaves_its_spot_only_to_retake_x(arena, b_clock, a_on_x, a_left, leaves):
    anchor = anchor_at(arena, FAR_A, 0)
    mates = [bot_at(arena, "A", X if a_on_x else FAR_A, i) for i in range(1, a_left)]
    enemy = bot_at(arena, "B", X, 9)
    alive = [anchor, *mates, enemy]
    assert retake(arena, anchor, alive, {"A": 0.0, "B": b_clock}) is leaves


def test_bots_in_sight_stand_and_shoot():
    arena = Arena(box((30.5, 20.5), spawn_a=(5.25, 10.25), spawn_b=(25.25, 10.25)))
    frames = play_round(arena, 0, record=True).frames
    assert [b[1] for b in frames[0]] == [b[1] for b in frames[1]]  # everyone sees an enemy


@pytest.mark.parametrize(("d", "p"), [(0, 0.70), (10, 0.23), (29, 0.06), (40, 0.06)])
def test_hit_chance_falls_with_distance_to_a_floor(arena, d, p):
    shooter, target = bot_at(arena, "A", FAR_A, 0), bot_at(arena, "B", FAR_B, 1)
    shooter.moving = target.moving = False
    assert hit_chance(arena, shooter, target, d) == pytest.approx(p, abs=0.005)
    assert hit_chance(arena, shooter, target, d) == pytest.approx(max(0.06, 0.7 * math.exp(-d / 9)))


def test_a_bot_survives_three_hits_and_dies_on_the_fourth(arena):
    bot = bot_at(arena, "B", FAR_B)
    assert bot.hp == HP == 4
    for _ in range(3):
        assert take_hits([bot]) == []
    assert take_hits([bot]) == [bot] and bot.hp == 0
    twice = bot_at(arena, "B", FAR_B, 1)
    twice.hp = 2
    assert take_hits([twice, twice]) == [twice]  # two shooters in one tick: two hits, one death


def standoff() -> Layout:
    """Spawns 48 m apart in sight behind long low covers: every bot fights from the first tick."""
    a, b = (6.25, 15.25), (54.25, 15.25)
    strips = [((8.75, 5, 9.25, 25.5), "low"), ((51.25, 5, 51.75, 25.5), "low")]
    return box((60.5, 30.5), covers=strips, spawn_a=a, spawn_b=b, objective=(30.25, 15.25))


def serpent() -> Layout:
    """A walks a 1.6 km zigzag all round to an X inside a full cover; B waits in a closed room."""
    zigzag = [((121, 1), (121, 61.5))]
    for k, y in enumerate(range(6, 60, 4)):
        zigzag.append(((1, y), (115, y)) if k % 2 == 0 else ((7, y), (121, y)))
    room = [((123, 3), (128, 3)), ((128, 3), (128, 8)), ((128, 8), (123, 8)), ((123, 8), (123, 3))]
    return box(
        (130.5, 62.5),
        walls=[*zigzag, *room],
        covers=[((59.25, 59.25, 61.25, 61.25), "full")],
        spawn_a=(3.25, 3.25),
        spawn_b=(125.75, 5.75),
        objective=(60.25, 60.25),
    )


CAP = 120  # ticks per round, as `max_ticks_per_round` in the fix-round config


def test_the_tick_cap_stops_an_option_whose_rounds_time_out():
    result = run(rooms(), rounds=100, seed=0, max_ticks=2 * 100 * CAP)
    assert result.capped
    # pairs of 2 x 360 ticks; the pair that reaches 24000 ticks is the last one
    assert result.rounds == result.normal.rounds == result.swapped.rounds == 34
    assert result.normal.endings == {"timeout": 34}
    assert result.to_dict()["capped"] is True


def test_the_tick_cap_bounds_the_work_where_bots_walk_all_round():
    layout = serpent()
    arena = Arena(layout)
    assert arena.lanes["A"][0].length_m > 90 * 5.0 * 1.15  # still walking at the time limit
    rounds = 20
    result = run(layout, rounds=rounds, seed=0, max_ticks=2 * rounds * CAP)
    assert result.capped and result.normal.endings == {"timeout": result.rounds}
    played = 2 * result.rounds * 360
    assert 2 * rounds * CAP <= played <= 2 * rounds * CAP + 2 * 360  # at most one pair over
    assert config.load_config()["bots"]["max_ticks_per_round"] == CAP == rank.MAX_TICKS_PER_ROUND


def test_a_capped_run_reports_the_rounds_it_played_and_ranks_by_them():
    layout, rounds = standoff(), 60
    capped = run(layout, rounds=rounds, seed=3, max_ticks=2 * rounds * CAP)
    played = capped.rounds
    assert capped.capped and 0 < played < rounds
    # the same seeds as a shorter run: shares come from the rounds played, nothing else
    assert capped == dataclasses.replace(run(layout, rounds=played, seed=3, workers=1), capped=True)
    side = capped.normal
    assert side.a_wins + side.b_wins + side.draws == played and side.a_wins + side.b_wins > 0
    assert side.a_win_rate == side.a_wins / (side.a_wins + side.b_wins)
    # ranking reads the shares only: a capped option ranks as the same numbers uncapped would
    move = MoveSpawn(action="move_spawn", spawn="b", to=(54.25, 16.25))
    as_capped = rank.Option(0, 0, [move], layout, 1.0, 0, capped)
    as_full = rank.Option(1, 0, [move], layout, 1.0, 0, dataclasses.replace(capped, capped=False))
    assert (as_capped.misses, as_capped.gap) == (as_full.misses, as_full.gap)
    assert rank.rank([as_full, as_capped]) == [as_full, as_capped]  # a tie keeps the order


def test_the_tick_cap_changes_nothing_below_it():
    layout = box((30.5, 20.5), spawn_a=(5.25, 10.25), spawn_b=(25.25, 10.25))
    capped = run(layout, rounds=40, seed=2, max_ticks=2 * 40 * CAP)
    assert not capped.capped
    assert capped == run(layout, rounds=40, seed=2, workers=1)


def test_luna_reads_that_an_earlier_option_was_capped():
    layout = rooms()
    failing, result = rank._play(layout.model_dump_json(), 200, 5)
    assert result.capped and result.rounds == 67  # 48000 ticks in pairs of 720
    move = MoveSpawn(action="move_spawn", spawn="b", to=(25.25, 11.25))
    option = rank.Option(0, 0, [move], layout, 1.0, failing, result)
    said = "stopped at the bots' time budget, 134 of 134 rounds ran to the time limit (draws)"
    assert said in describe.describe_map(layout, proposals=[fix_round._measured(1, option)])
    full = rank.Option(
        0, 0, [move], layout, 1.0, failing, dataclasses.replace(result, capped=False)
    )
    assert said not in describe.describe_map(layout, proposals=[fix_round._measured(1, full)])


def test_a_capped_option_says_so_on_its_card():
    layout = rooms()
    failing, result = rank._play(layout.model_dump_json(), 50, 5)
    move = MoveSpawn(action="move_spawn", spawn="b", to=(25.25, 11.25))
    option = rank.Option(0, 0, [move], layout, 1.0, failing, result)
    shown = FixOption.model_validate(cards.card(1, option, layout, [], "why"))
    assert shown.capped and shown.rounds_played == result.rounds


@pytest.mark.parametrize("name", ["paper", "digital"])
def test_a_median_round_lasts_at_least_20_s_on_the_samples(name):
    arena = Arena(load(name))
    normal, swapped = round_seeds(0, 300)
    lengths = [play_round(arena, s).t for s in normal]
    lengths += [play_round(arena.swapped(), s).t for s in swapped]
    assert statistics.median(lengths) >= 20.0
