"""Bot simulation: the same seed gives the same round."""

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from app.bots import Arena, play_round
from app.bots.arena import _pieces
from app.bots.sim import HP, ROLES, TIME_LIMIT_S
from app.layout import Layout
from app.rules.grid import Grid, point_in_polygon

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
    assert HP == 4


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


SPAWN_LOW = rect(14, 14, 21, 16.5)  # over spawn A; its cleared square is x 18.5 to 22, y 13.5 to 17
X_LOW = rect(35, 12, 42, 16)  # over X; cleared x 33.5 to 37, y 13.5 to 17
TOUCHING_LOW = rect(48, 12, 53, 13.5)  # its lower edge is the top of spawn B's cleared square
SPAWN_FULL = rect(44, 14, 51, 16.5)  # over spawn B
SEALING_LOW = rect(16, 11, 25, 20)  # over all of spawn A's cleared square, 2.5 m or more past it
SPAWN_WIDE = rect(8, 14, 25, 20)  # over spawn A's cleared square but its top row
X_WIDE = rect(30, 14, 48, 20)  # over X's cleared square but its top row
MARKER_COVERS = {
    "partly": [(SPAWN_LOW, "low"), (X_LOW, "low"), (TOUCHING_LOW, "low"), (SPAWN_FULL, "full")],
    "sealed": [(SEALING_LOW, "low")],
    "wide": [(SPAWN_WIDE, "low"), (X_WIDE, "low")],
}


@pytest.fixture(scope="module")
def marker_arenas() -> dict[str, Arena]:
    """60 x 30 m maps with low covers drawn over the markers: partly, sealing spawn A, or wide."""
    walls = [((2, 2), (58, 2)), ((58, 2), (58, 28)), ((58, 28), (2, 28)), ((2, 28), (2, 2))]
    markers = {"spawn_a": [20.25, 15.25], "spawn_b": [50.25, 15.25], "objective": [35.25, 15.25]}
    return {
        name: Arena(
            Layout.model_validate(
                {
                    "version": 1,
                    "size_m": [60.0, 30.0],
                    "walls": [{"a": list(a), "b": list(b)} for a, b in walls],
                    "covers": [{"points": p, "height": h} for p, h in covers],
                    "markers": markers,
                }
            )
        )
        for name, covers in MARKER_COVERS.items()
    }


# map, bot, shooter, low shape the bot stands in, shielded at its own cell, covered in a fight
INSIDE_LOW_COVER = {
    "inside, shooter 8 m away past the far edge": (
        "partly", (20.25, 15.25), (12.25, 15.25), SPAWN_LOW, True, True),
    "inside, shooter 17 m away past the far edge": (
        "partly", (20.25, 15.25), (3.25, 15.25), SPAWN_LOW, True, True),
    "inside, shooter at an angle past a far edge": (
        "partly", (20.25, 15.25), (8.25, 25.25), SPAWN_LOW, True, True),
    "inside, shooter past the near edge": (
        "partly", (20.25, 15.25), (30.25, 15.25), SPAWN_LOW, True, True),
    "inside, shooter inside the same shape": (
        "partly", (20.25, 15.25), (18.75, 15.25), SPAWN_LOW, False, True),
    "inside X's cover, shooter 18 m east": (
        "partly", (36.75, 13.75), (55.25, 13.75), X_LOW, True, True),
    "inside X's cover, shooter 9 m north": (
        "partly", (36.75, 13.75), (36.75, 4.25), X_LOW, True, True),
    "just outside, shooter on its side": (
        "partly", (22.25, 15.25), (30.25, 15.25), None, False, True),
    "just outside, shooter past the shape": (
        "partly", (22.25, 15.25), (8.25, 15.25), None, True, True),
    "4 m off the shape, shooter on its side": (
        "partly", (26.25, 15.25), (40.25, 20.25), None, False, False),
    "shape touching the cleared square, shooter past it": (
        "partly", (51.75, 13.75), (51.75, 5.25), None, True, True),
    "shape touching the cleared square, shooter on the bot's side": (
        "partly", (51.75, 13.75), (51.75, 25.25), None, False, False),
    "inside full cover": (
        "partly", (50.25, 15.25), (30.25, 22.25), None, False, False),
    "sealed in, shooter 14 m west": (
        "sealed", (20.25, 15.25), (6.25, 15.25), SEALING_LOW, True, True),
    "sealed in, shooter 15 m south-east": (
        "sealed", (20.25, 15.25), (30.25, 26.25), SEALING_LOW, True, True),
    "sealed in, corner cell, shooter 9.5 m north": (
        "sealed", (18.75, 13.75), (18.75, 4.25), SEALING_LOW, True, True),
    "sealed in, shooter 35 m east": (
        "sealed", (20.25, 15.25), (55.25, 15.25), SEALING_LOW, True, True),
    "wide over spawn, shooter nearly along the open side": (
        "wide", (20.25, 15.25), (4.25, 14.75), SPAWN_WIDE, True, True),
    "wide over X, shooter nearly along the open side": (
        "wide", (35.25, 16.75), (55.25, 14.75), X_WIDE, True, True),
}  # fmt: skip


@pytest.mark.parametrize(
    ("name", "bot", "shooter", "shape", "at_cell", "covered"),
    INSIDE_LOW_COVER.values(),
    ids=INSIDE_LOW_COVER.keys(),
)
def test_low_cover_over_a_spawn_or_x_shields_a_bot_inside_it(
    marker_arenas, name, bot, shooter, shape, at_cell, covered
):
    arena = marker_arenas[name]
    cell, gun = (arena.index(arena.grid.cell_of(p)) for p in (bot, shooter))
    assert not arena.blocked.flat[cell] and arena.xy(cell) == bot  # a walkable cell centre
    lows = [p for p, h in MARKER_COVERS[name] if h == "low" and point_in_polygon(*bot, p)]
    assert lows == ([shape] if shape else [])
    assert bool(arena._shielded(np.array([cell]), gun)[0]) == at_cell
    assert arena.in_cover(cell, gun) == covered


def u_shape(x0: float) -> list[tuple[float, float]]:
    """Arms 1.5 m wide from y 12 to 17.5, a 1.5 m notch open to the north; x0 is the west side."""
    a, b, c, d = x0, x0 + 1.5, x0 + 3, x0 + 4.5
    return [(a, 12), (b, 12), (b, 16), (c, 16), (c, 12), (d, 12), (d, 17.5), (a, 17.5)]


SAME_COVER_MAPS = {
    # a U over spawn A; a U over X with a crate in its notch; a U sealing spawn B, its notch
    # too thin to hold a cell centre
    "u": [(u_shape(18), "low"), (u_shape(33), "low"), (rect(34.75, 13.5, 35.25, 14), "low"),
          ([(46, 11), (50.05, 11), (50.05, 16), (50.2, 16), (50.2, 11), (55, 11), (55, 19.5),
            (46, 19.5)], "low")],
    # two separate covers over spawn A, two overlapping over X, two touching over spawn B
    "pairs": [(rect(16, 11, 20, 19.5), "low"), (rect(20.5, 11, 25, 19.5), "low"),
              (rect(31, 11, 35.5, 19.5), "low"), (rect(35, 11, 39.5, 19.5), "low"),
              (rect(46, 11, 50, 19.5), "low"), (rect(50, 11, 54.5, 19.5), "low")],
}  # fmt: skip


@pytest.fixture(scope="module")
def same_cover_arenas() -> dict[str, Arena]:
    walls = [((2, 2), (58, 2)), ((58, 2), (58, 28)), ((58, 28), (2, 28)), ((2, 28), (2, 2))]
    markers = {"spawn_a": [20.25, 15.25], "spawn_b": [50.25, 15.25], "objective": [35.25, 15.25]}
    return {
        name: Arena(
            Layout.model_validate(
                {
                    "version": 1,
                    "size_m": [60.0, 30.0],
                    "walls": [{"a": list(a), "b": list(b)} for a, b in walls],
                    "covers": [{"points": p, "height": h} for p, h in covers],
                    "markers": markers,
                }
            )
        )
        for name, covers in SAME_COVER_MAPS.items()
    }


# map, bot, shooter, low shapes holding the bot and the shooter, shielded at its cell, covered
SAME_COVER = {
    "U, arm to arm across the notch": ("u", (18.75, 13.75), (21.75, 13.75), 1, 1, False, True),
    "U, arm to base across the notch": ("u", (18.75, 13.75), (21.75, 16.75), 1, 1, False, True),
    "U, shooter in the notch": ("u", (18.75, 13.75), (20.25, 13.75), 1, 0, True, True),
    "U, bot in the notch": ("u", (20.25, 13.75), (18.75, 13.75), 0, 1, True, True),
    "U, arm to arm, a crate in the notch": ("u", (33.75, 13.75), (36.75, 13.75), 1, 1, True, True),
    "U sealing a spawn, thin notch": ("u", (49.75, 15.25), (50.75, 15.25), 1, 1, False, False),
    "overlapping, both in one": ("pairs", (33.75, 15.25), (34.25, 13.75), 1, 1, False, False),
    "overlapping, one in each": ("pairs", (33.75, 15.25), (36.75, 13.75), 1, 1, False, False),
    "overlapping, bot in both": ("pairs", (35.25, 15.25), (36.75, 15.25), 2, 1, False, False),
    "overlapping, other edge ahead": ("pairs", (34.25, 15.25), (35.25, 13.75), 1, 2, False, False),
    "touching, one in each": ("pairs", (49.25, 15.25), (51.25, 13.75), 1, 1, False, False),
    "separate, one in each": ("pairs", (19.25, 15.25), (21.25, 15.25), 1, 1, True, True),
}  # fmt: skip


@pytest.mark.parametrize(
    ("name", "bot", "shooter", "bot_in", "gun_in", "at_cell", "covered"),
    SAME_COVER.values(),
    ids=SAME_COVER.keys(),
)
def test_no_shield_inside_the_same_low_cover(
    same_cover_arenas, name, bot, shooter, bot_in, gun_in, at_cell, covered
):
    arena = same_cover_arenas[name]
    cell, gun = (arena.index(arena.grid.cell_of(p)) for p in (bot, shooter))
    for i, p in ((cell, bot), (gun, shooter)):
        assert not arena.blocked.flat[i] and arena.xy(i) == p  # a walkable cell centre
    lows = [p for p, h in SAME_COVER_MAPS[name] if h == "low"]
    holding = [sum(bool(point_in_polygon(*p, s)) for s in lows) for p in (bot, shooter)]
    assert holding == [bot_in, gun_in]
    assert bool(arena._shielded(np.array([cell]), gun)[0]) == at_cell
    assert arena.in_cover(cell, gun) == covered


def test_low_covers_that_overlap_or_touch_form_one_piece():
    shapes = [
        rect(0, 0, 4, 4),
        rect(1, 1, 2, 2),  # inside the first, no edge crossing
        rect(4, 4, 5, 5),  # touches the first at a corner
        rect(10, 0, 12, 2),
        rect(11, 1, 13, 3),  # overlaps the one before
        rect(12.5, 2.5, 14, 4),  # overlaps only the one before: a chain
        rect(20, 0, 21, 1),  # alone
    ]
    labels = _pieces([np.asarray(s, dtype=np.float64) for s in shapes])
    assert [labels.index(k) for k in labels] == [0, 0, 0, 3, 3, 3, 6]


def test_recording_a_round_does_not_change_it(digital: Arena) -> None:
    for seed in range(4):
        plain, kept = play_round(digital, seed), play_round(digital, seed, record=True)
        assert (plain.winner, plain.how, plain.t, plain.kills) == (
            kept.winner,
            kept.how,
            kept.t,
            kept.kills,
        )
        assert kept.frames and kept.shots and len(kept.shots) == len(kept.frames)
        assert plain.shots is None
        hits = sum(hit for tick in kept.shots for _, _, hit in tick)
        assert hits >= len(kept.kills)  # a kill takes HP hits
