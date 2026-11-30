"""Playing for X: when the anchor leaves to retake X, fight numbers, and the tick cap."""

import math

import pytest

from app.agent.fix_contract import FixOption
from app.bots import Arena, run
from app.bots.sim import HP, Bot, hit_chance, play_round, retake
from app.fixes import cards, describe, rank
from app.fixes.actions import MoveSpawn
from tests.test_bots_objective import FAR_A, FAR_B, X, bot_at, box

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


def test_a_bot_takes_four_hits():
    assert HP == 4


def test_the_tick_cap_stops_an_option_whose_rounds_time_out():
    result = run(rooms(), rounds=100, seed=0, max_ticks=2 * 100 * 120)
    assert result.capped
    # pairs of 2 x 360 ticks; the pair that reaches 24000 ticks is the last one
    assert result.rounds == result.normal.rounds == result.swapped.rounds == 34
    assert result.normal.endings == {"timeout": 34}
    assert result.to_dict()["capped"] is True


def test_the_tick_cap_changes_nothing_below_it():
    layout = box((30.5, 20.5), spawn_a=(5.25, 10.25), spawn_b=(25.25, 10.25))
    capped = run(layout, rounds=40, seed=2, max_ticks=2 * 40 * 120)
    assert not capped.capped
    assert capped == run(layout, rounds=40, seed=2, workers=1)


def test_a_fix_round_option_is_capped():
    failing, result = rank._play(rooms().model_dump_json(), 200, 5)
    assert result.capped and result.rounds == 67  # 48000 ticks in pairs of 720
    line = "  Stopped at the bots' time budget; 134 of 134 rounds ran to the time limit (draws)."
    assert line in describe._playtest(result.to_dict())
    assert line not in describe._playtest({**result.to_dict(), "capped": False})


def test_a_capped_option_says_so_on_its_card():
    layout = rooms()
    failing, result = rank._play(layout.model_dump_json(), 50, 5)
    move = MoveSpawn(action="move_spawn", spawn="b", to=(25.25, 11.25))
    option = rank.Option(0, 0, [move], layout, 1.0, failing, result)
    shown = FixOption.model_validate(cards.card(1, option, layout, [], "why"))
    assert shown.capped
