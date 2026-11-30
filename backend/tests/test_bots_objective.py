"""Objective rules: who is on X, the hold clocks, capture, elimination and timeout."""

import pytest

from app.bots import Arena, play_round, sim
from app.bots.arena import Lane
from app.bots.sim import DT, Bot, on_x, settle
from app.layout import Layout
from tests.test_bots_sim import rect

X = (15.25, 10.25)  # a cell centre
FAR_A, FAR_B = (3.25, 10.25), (27.25, 10.25)  # the spawns, well away from X


def box(size, walls=(), covers=(), spawn_a=FAR_A, spawn_b=FAR_B, objective=X) -> Layout:
    w, h = size
    outline = [((1, 1), (w - 1, 1)), ((w - 1, 1), (w - 1, h - 1)), ((w - 1, h - 1), (1, h - 1))]
    outline.append(((1, h - 1), (1, 1)))
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [w, h],
            "walls": [{"a": list(a), "b": list(b)} for a, b in [*outline, *walls]],
            "covers": [{"points": rect(*r), "height": height} for r, height in covers],
            "markers": {"spawn_a": spawn_a, "spawn_b": spawn_b, "objective": objective},
        }
    )


@pytest.fixture(scope="module")
def arena() -> Arena:
    """Open ground west of X; a wall east, a full cover north and a low cover south, 3 m away."""
    return Arena(
        box(
            (30.5, 20.5),
            walls=[((17.0, 8.0), (17.0, 12.5))],
            covers=[((14.5, 7.6, 16.0, 8.0), "full"), ((14.5, 12.5, 16.0, 12.9), "low")],
        )
    )


def bot_at(arena: Arena, team: str, p, i: int = 0) -> Bot:
    cell = arena.index(arena.grid.cell_of(p))
    assert arena.xy(cell) == p  # on a cell centre
    return Bot(i, team, "rush", Lane((cell,), (arena.xy(cell),), (0.0,)))


def ticks(arena: Arena, bots: list[Bot], hold: dict[str, float], n: int):
    """Settle n ticks; the tick (0-based) and outcome of the first that ends the round."""
    for i in range(n):
        ended = settle(arena, bots, hold)
        if ended:
            return i, ended
    return None


def test_on_x_is_a_circle_under_4_m_round_x_cell_centre(arena):
    assert arena.x_xy == X
    near = [(X[0] - 3.5, X[1]), (X[0] - 3.5, X[1] + 1.5), X]  # 3.5 m, 3.81 m, X's own cell
    assert all(on_x(arena, bot_at(arena, "A", p)) for p in near)
    assert not on_x(arena, bot_at(arena, "A", (X[0] - 4.0, X[1])))  # 4.0 m


def test_on_x_needs_sight_of_x_and_low_cover_does_not_block_it(arena):
    behind_wall, behind_full, behind_low = (X[0] + 3, X[1]), (X[0], X[1] - 3), (X[0], X[1] + 3)
    assert not on_x(arena, bot_at(arena, "A", behind_wall))
    assert not on_x(arena, bot_at(arena, "A", behind_full))
    assert on_x(arena, bot_at(arena, "A", behind_low))


def test_nobody_is_on_an_x_drawn_inside_a_full_cover():
    arena = Arena(box((30.5, 20.5), covers=[((14.75, 9.75, 15.75, 10.75), "full")]))
    assert not arena.blocked[arena.x]  # the cleared square makes X's cell walkable
    assert not any(on_x(arena, bot_at(arena, "A", p)) for p in [X, (X[0] - 2, X[1])])


def test_a_dead_bot_is_not_on_x_and_a_fighting_one_is(arena):
    bot = bot_at(arena, "A", X)
    bot.moving = False  # standing to shoot
    assert on_x(arena, bot)
    bot.hp = 0
    assert not on_x(arena, bot)


def test_eight_seconds_alone_on_x_captures(arena):
    bots = [bot_at(arena, "A", X, 0), bot_at(arena, "B", FAR_B, 1)]
    hold = {"A": 0.0, "B": 0.0}
    assert ticks(arena, bots, hold, 32) == (31, ("A", "capture"))  # tick 31 is start + 7.75 s
    assert 32 * DT == sim.CAPTURE_TIME_S


def test_a_contest_pauses_both_clocks(arena):
    a, b_far, b_on = (
        bot_at(arena, "A", X, 0),
        bot_at(arena, "B", FAR_B, 1),
        bot_at(arena, "B", X, 2),
    )
    hold = {"A": 0.0, "B": 0.0}
    assert ticks(arena, [a, b_far], hold, 20) is None
    assert hold == {"A": 5.0, "B": 0.0}
    assert ticks(arena, [a, b_far, b_on], hold, 40) is None  # both on X for 10 s
    assert hold == {"A": 5.0, "B": 0.0}
    b_on.hp = 0  # shot in this tick: A's clock runs again in it
    assert ticks(arena, [a, b_far, b_on], hold, 20) == (11, ("A", "capture"))  # death + 2.75 s


@pytest.mark.parametrize("leave", ["dies", "walks off"])
def test_leaving_x_drops_the_clock_to_zero(arena, leave):
    a, a_far, b = (
        bot_at(arena, "A", X, 0),
        bot_at(arena, "A", FAR_A, 1),
        bot_at(arena, "B", FAR_B, 2),
    )
    hold = {"A": 0.0, "B": 0.0}
    assert ticks(arena, [a, a_far, b], hold, 20) is None
    off = bot_at(arena, "A", (X[0] - 4.0, X[1]), 0)
    if leave == "dies":
        a.hp = 0
    team = [a, a_far, b] if leave == "dies" else [off, a_far, b]
    assert ticks(arena, team, hold, 4) is None  # X stays empty a second
    assert hold == {"A": 0.0, "B": 0.0}
    assert ticks(arena, [bot_at(arena, "A", X, 0), a_far, b], hold, 32) == (31, ("A", "capture"))


@pytest.mark.parametrize(
    ("hold", "dead", "outcome"),
    [
        ({"A": 0.0, "B": 7.75}, "B", ("A", "elimination")),
        ({"A": 7.75, "B": 0.0}, "B", ("A", "elimination")),
        ({"A": 7.75, "B": 0.0}, "A", ("B", "elimination")),
        ({"A": 7.75, "B": 0.0}, "AB", (None, "elimination")),
    ],
    ids=["B holds, B wiped out", "A holds, B wiped out", "A holds, A wiped out", "both wiped out"],
)
def test_elimination_is_checked_before_capture(arena, hold, dead, outcome):
    a, b = bot_at(arena, "A", X, 0), bot_at(arena, "B", FAR_B, 1)
    for bot in (a, b):
        bot.hp = 0 if bot.team in dead else bot.hp
    assert settle(arena, [a, b], dict(hold)) == outcome


@pytest.fixture(scope="module")
def corridor() -> Arena:
    """A's spawn 3 m from X in sight; B's spawn 115 m away, out of sight for the whole capture."""
    return Arena(
        box((130.5, 10.5), spawn_a=(6.25, 5.25), spawn_b=(124.25, 5.25), objective=(9.25, 5.25))
    )


def test_a_spawn_next_to_x_captures_at_7_75_s(corridor):
    for seed in range(5):
        r = play_round(corridor, seed)
        assert (r.winner, r.how, r.t, r.first_contact, r.kills) == ("A", "capture", 7.75, None, [])


def test_the_last_tick_is_played_in_full(corridor, monkeypatch):
    monkeypatch.setattr(sim, "TIME_LIMIT_S", 8.0)  # the capture lands in the last tick
    assert (play_round(corridor, 0).how, play_round(corridor, 0).t) == ("capture", 7.75)
    monkeypatch.setattr(sim, "TIME_LIMIT_S", 7.75)  # one tick short
    r = play_round(corridor, 0)
    assert (r.winner, r.how, r.t) == (None, "timeout", 7.75)


def test_no_capture_and_no_elimination_is_a_timeout_at_90_s():
    rooms = [
        ((2, 6), (8, 6)), ((8, 6), (8, 14)), ((8, 14), (2, 14)), ((2, 14), (2, 6)),  # around A
        ((22.5, 6), (28.5, 6)), ((28.5, 6), (28.5, 14)), ((28.5, 14), (22.5, 14)),
        ((22.5, 14), (22.5, 6)),  # around B; X between them, out of reach and out of sight
    ]  # fmt: skip
    arena = Arena(box((30.5, 20.5), walls=rooms, spawn_a=(5.25, 10.25), spawn_b=(25.25, 10.25)))
    r = play_round(arena, 0)
    assert (r.winner, r.how, r.t, r.kills) == (None, "timeout", sim.TIME_LIMIT_S, [])
