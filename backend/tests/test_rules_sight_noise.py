"""Line of sight and rules 2, 3 and 5 give the same answer when a map moves by a few ulps."""

import math
import random

import pytest

from app.bots.arena import PairSight
from app.layout import Layout
from app.rules.base import RuleContext, run_rule
from app.rules.sight import Sight
from tests.test_rule9_edge_noise import nudged, snapped
from tests.test_rules_geometry import make, rect
from tests.test_rules_sightlines import random_map

ULPS = [-3, -2, -1, 0, 1, 2, 3]


def moved(v: float, ulps: int) -> float:
    for _ in range(abs(ulps)):
        v = math.nextafter(v, math.inf if ulps > 0 else -math.inf)
    return v


def sees(walls=(), covers=(), a=(1.0, 1.0), b=(9.0, 9.0)) -> bool:
    return Sight.exact(make(walls=walls, covers=[(c, "full") for c in covers])).visible(a, b)


@pytest.mark.parametrize("ulps", ULPS)
@pytest.mark.parametrize("end_ulps", [-2, 0, 2])
def test_a_line_tangent_to_a_wall_end_is_blocked(ulps: int, end_ulps: int) -> None:
    wall = ((5.0, 0.0), (5.0, moved(3.8, end_ulps)))  # rounded end reaches y 4.0
    y = moved(4.0, ulps)
    assert not sees(walls=[wall], a=(1.0, y), b=(9.0, moved(4.0, -ulps)))
    assert sees(walls=[wall], a=(1.0, 4.0 + 1e-6), b=(9.0, 4.0 + 1e-6))
    assert not sees(walls=[wall], a=(1.0, 4.0 - 1e-6), b=(9.0, 4.0 - 1e-6))


@pytest.mark.parametrize("ulps", ULPS)
def test_a_line_along_a_walls_face_is_blocked(ulps: int) -> None:
    wall = ((3.0, 3.8), (7.0, 3.8))  # face at y 4.0
    assert not sees(walls=[wall], a=(1.0, moved(4.0, ulps)), b=(9.0, moved(4.0, -ulps)))
    assert sees(walls=[wall], a=(1.0, 4.0 + 1e-6), b=(9.0, 4.0 + 1e-6))


@pytest.mark.parametrize("ulps", ULPS)
def test_a_marker_on_a_walls_face_sees_away_from_it(ulps: int) -> None:
    wall = ((0.0, 3.8), (10.0, 3.8))  # face at y 4.0
    assert sees(walls=[wall], a=(5.0, moved(4.0, ulps)), b=(8.0, 9.0))
    assert not sees(walls=[wall], a=(5.0, moved(4.0, ulps)), b=(8.0, 1.0))
    assert sees(walls=[wall], a=(5.0, 4.0 + 1e-6), b=(8.0, 9.0))


@pytest.mark.parametrize("ulps", ULPS)
def test_a_marker_on_a_covers_edge_sees_away_from_it(ulps: int) -> None:
    box = rect(2.0, 2.0, 4.0, 4.0)
    assert sees(covers=[box], a=(moved(4.0, ulps), 3.0), b=(9.0, 8.0))
    assert not sees(covers=[box], a=(moved(4.0, ulps), 3.0), b=(1.0, 3.0))
    assert sees(covers=[box], a=(4.0 + 1e-6, 3.0), b=(9.0, 8.0))


@pytest.mark.parametrize("ulps", ULPS)
@pytest.mark.parametrize("corner_ulps", [-2, 0, 2])
def test_a_line_through_a_cover_corner_is_blocked(ulps: int, corner_ulps: int) -> None:
    box = rect(4.0, moved(4.0, corner_ulps), 6.0, 6.0)  # y = x - 2 touches the corner (6, 4)
    assert not sees(covers=[box], a=(4.0, moved(2.0, ulps)), b=(9.0, moved(7.0, -ulps)))
    assert sees(covers=[box], a=(4.0, 2.0 - 1e-6), b=(9.0, 7.0 - 1e-6))


@pytest.mark.parametrize("ulps", ULPS)
def test_a_target_on_a_cover_corner_is_seen_from_outside_only(ulps: int) -> None:
    box = rect(4.0, 4.0, 6.0, 6.0)
    corner = (moved(6.0, ulps), moved(4.0, -ulps))
    assert sees(covers=[box], a=(9.0, 1.0), b=corner)
    assert sees(covers=[box], a=(3.0, 4.0), b=corner)  # along its side, as from 1 mm off
    assert not sees(covers=[box], a=(1.0, 9.0), b=corner)


INSIDE = {"spawn_a": [30.0, 25.0], "spawn_b": [50.0, 35.0], "objective": [40.0, 30.0]}


def layout_of(kind: str, seed: int) -> dict:
    if kind == "snapped":
        return snapped(seed)
    d = random_map(40, seed, covers=12).model_dump()
    return {**d, "markers": INSIDE} if kind == "inside" else d


def results(d: dict) -> list[tuple]:
    layout = Layout.model_validate(d)
    return [(r.passed, r.value) for r in (run_rule(n, layout) for n in (2, 3, 5))]


# each moved a sight line that touches a blocker exactly (a wall end or face at 0.2 m, a cover
# corner or edge, a marker on one) to a hair clear of it; the last number seeds the move
TRACED = [
    ("random", 251, ""),
    ("random", 233, "-1"),
    ("inside", 556, "-0"),
    *(("snapped", s, "") for s in (168, 193, 209, 253, 332, 393, 648)),
    *(("snapped", s, "-0") for s in (268, 269, 668, 682)),
    ("snapped", 580, "-1"),
]


@pytest.mark.parametrize("kind, seed, salt", TRACED)
def test_sight_rules_are_the_same_after_float_noise(kind: str, seed: int, salt: str) -> None:
    d = layout_of(kind, seed)
    assert results(nudged(d, random.Random(f"{kind}-{seed}{salt}"))) == results(d)


@pytest.mark.parametrize("kind, seed, salt", TRACED)
def test_the_bots_pair_sight_sees_as_the_rules_after_float_noise(kind, seed, salt) -> None:
    d = nudged(layout_of(kind, seed), random.Random(f"{kind}-{seed}{salt}"))
    ctx = RuleContext(Layout.model_validate(d))
    pair, m = PairSight(ctx.layout, ctx.grid), ctx.layout.markers
    for a, b in [(m.spawn_a, m.spawn_b), (m.spawn_a, m.objective), (m.spawn_b, m.objective)]:
        assert pair.visible(a, b) == ctx.sight.visible(a, b)
