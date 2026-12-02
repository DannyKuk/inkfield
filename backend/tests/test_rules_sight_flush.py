"""A marker flush against a wall or full cover sees away from it, as one 1 mm off it does."""

import math

import numpy as np
import pytest

from app.bots.arena import PairSight
from app.rules.base import RuleContext, run_rule
from app.rules.sight import Sight
from tests.test_rules_geometry import make, rect

CRATE = (rect(8.0, 8.0, 12.0, 12.0), "full")
FACE = ((2.0, 9.8), (18.0, 9.8))  # face at y 10.0
SHORT = ((2.0, 9.8), (12.0, 9.8))
CORNER = [((7.8, 9.8), (18.0, 9.8)), ((7.8, 9.8), (7.8, 18.0))]
END = ((10.0, 2.0), (10.0, 9.8))  # round end reaches y 10.0
WOUND_BACK = (rect(8.0, 8.0, 12.0, 12.0)[::-1], "full")
SLANT = ((2.0, 2.0), (12.0, 12.0))
SIDE = 0.2 / math.sqrt(2)  # the slanted wall's face is this far off its line in x and in y
L_COVER = ([[8.0, 8.0], [16.0, 8.0], [16.0, 12.0], [12.0, 12.0], [12.0, 16.0], [8.0, 16.0]], "full")

# (walls, covers, flush point, the same 1 mm off, seen from it, hidden from it)
CASES = {
    "wall face": ([FACE], [], (10.0, 10.0), (10.0, 10.001), [(14.0, 16.0)], [(10.0, 4.0)]),
    "along the face past its end": (
        [SHORT],
        [],
        (8.0, 10.0),
        (8.0, 10.001),
        [(16.0, 10.0)],
        [(16.0, 9.0), (16.0, 9.99)],
    ),
    "another marker on the face": ([FACE], [], (6.0, 10.0), (6.0, 10.001), [(14.0, 10.0)], []),
    "crate side": ([], [CRATE], (12.0, 10.0), (12.001, 10.0), [(16.0, 10.0)], [(4.0, 10.0)]),
    "crate corner": (
        [],
        [CRATE],
        (12.0, 12.0),
        (12.0007, 12.0007),
        [(16.0, 16.0), (4.0, 12.0)],
        [(4.0, 11.9)],
    ),
    "crate wound the other way": (
        [],
        [WOUND_BACK],
        (12.0, 10.0),
        (12.001, 10.0),
        [(16.0, 10.0)],
        [(4.0, 10.0)],
    ),
    "slanted wall face": (
        [SLANT],
        [],
        (7.0 - SIDE, 7.0 + SIDE),
        (7.0 - SIDE - 0.0007, 7.0 + SIDE + 0.0007),
        [(2.0, 12.0), (1.0, 3.0)],
        [(12.0, 2.0)],
    ),
    "inner corner of an L-shaped cover": (
        [],
        [L_COVER],
        (12.0, 12.0),
        (12.0007, 12.0007),
        [(16.0, 16.0), (18.0, 13.0)],
        [(4.0, 4.0), (14.0, 10.0)],
    ),
    "crate pressed against a crate": (
        [],
        [CRATE, (rect(12.0, 8.0, 16.0, 10.0), "full")],
        (12.0, 10.0),
        (12.0007, 10.0007),
        [(17.0, 16.0)],
        [(4.0, 10.0), (14.0, 4.0)],
    ),
    "crate pressed against a wall face": (
        [FACE],
        [(rect(8.0, 10.0, 12.0, 12.0), "full")],
        (12.0, 10.0),
        (12.0007, 10.0007),
        [(17.0, 16.0)],
        [(4.0, 16.0), (12.0, 4.0)],
    ),
    "round end": (
        [END],
        [],
        (10.0, 10.0),
        (10.0, 10.001),
        [(10.0, 16.0), (16.0, 10.0)],
        [(16.0, 4.0)],
    ),
    "concave corner": (
        CORNER,
        [],
        (8.0, 10.0),
        (8.0007, 10.0007),
        [(14.0, 16.0), (14.0, 10.0)],
        [(4.0, 16.0), (14.0, 4.0)],
    ),
}


@pytest.mark.parametrize("name", CASES)
def test_a_flush_marker_sees_as_one_a_millimetre_off(name: str) -> None:
    walls, covers, flush, off, seen, hidden = CASES[name]
    sight = Sight.exact(make(size=(20.0, 20.0), walls=walls, covers=covers))
    for p in seen:
        assert sight.visible(flush, p) and sight.visible(p, flush) and sight.visible(off, p), p
    for p in hidden:
        assert not sight.visible(flush, p) and not sight.visible(off, p), p
    targets = np.array(seen + hidden + [flush])
    assert np.array_equal(sight.visible_from(off, targets), sight.visible_from(flush, targets))


def test_a_marker_pinched_between_two_crates_sees_nothing() -> None:
    other = (rect(12.0, 8.0, 16.0, 12.0), "full")
    sight = Sight.exact(make(size=(20.0, 20.0), covers=[CRATE, other]))
    assert not any(
        sight.visible((12.0, 10.0), p) for p in [(12.0, 16.0), (12.0, 4.0), (19.0, 10.0)]
    )


def test_a_marker_in_a_slit_thinner_than_the_step_sees_nothing() -> None:
    sliver = (rect(8.0, 10.0002, 12.0, 10.0005), "full")  # 0.3 mm thick, 0.2 mm off the face
    sight = Sight.exact(make(size=(20.0, 20.0), walls=[FACE], covers=[sliver]))
    assert not any(sight.visible((10.0, 10.0), p) for p in [(14.0, 16.0), (10.0, 16.0)])


def test_a_marker_where_two_crates_meet_corner_to_corner_sees_nothing() -> None:
    other = (rect(12.0, 12.0, 16.0, 16.0), "full")
    sight = Sight.exact(make(size=(20.0, 20.0), covers=[CRATE, other]))
    assert not any(sight.visible((12.0, 12.0), p) for p in [(16.0, 8.0), (8.0, 16.0)])


def test_a_marker_just_inside_a_wall_still_sees_nothing() -> None:
    sight = Sight.exact(make(size=(20.0, 20.0), walls=[FACE]))
    assert not sight.visible((10.0, 9.999), (14.0, 16.0))


def test_rules_2_and_5_read_a_flush_marker_as_one_a_millimetre_off() -> None:
    def results(**kw):
        layout = make(size=(20.0, 20.0), **kw)
        return [(r.passed, r.value) for r in (run_rule(n, layout) for n in (2, 3, 5))]

    spawn = dict(walls=[FACE], b=(14.0, 16.0), x=(10.0, 4.0))
    assert results(a=(10.0, 10.0), **spawn)[0] == (False, 1.0)  # the spawns see each other
    assert results(a=(10.0, 10.0), **spawn) == results(a=(10.0, 10.001), **spawn)
    x = dict(covers=[CRATE], a=(16.0, 10.0), b=(4.0, 10.0))
    assert results(x=(12.0, 10.0), **x)[2] == (False, 1.0)  # spawn A sees X
    assert results(x=(12.0, 10.0), **x) == results(x=(12.001, 10.0), **x)


@pytest.mark.parametrize("name", CASES)
def test_the_bots_pair_sight_stands_off_as_the_rules_do(name: str) -> None:
    walls, covers, flush, _, seen, hidden = CASES[name]
    ctx = RuleContext(make(size=(20.0, 20.0), walls=walls, covers=covers))
    pair, sight = PairSight(ctx.layout, ctx.grid), ctx.sight
    targets = np.array(seen + hidden + [flush])
    for p in seen + hidden:
        assert pair.visible(flush, p) == sight.visible(flush, p), p
    assert np.array_equal(pair.visible_cells(flush), sight.visible_cells(flush))
    assert np.array_equal(pair.visible_from(flush, targets), sight.visible_from(flush, targets))
    pairs = np.ones((1, len(targets)), bool)
    assert np.array_equal(
        pair.visible_pairs(np.array([flush]), targets, pairs)[0], pair.visible_from(flush, targets)
    )
