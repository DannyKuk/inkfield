"""A stroke drawn again outside a kink in the outline is that outline drawn twice."""

import numpy as np
import pytest

from app.reader.outside import find_outside_questions
from app.rules.grid import Grid
from app.rules.map_area import _beside_joints, _doubled, _Walls
from tests.test_map_area import SLANTED, answered, assert_asked_as_drawn_whole, lost
from tests.test_rules_geometry import make

P, Q = np.array([45.0, 36.0]), np.array([8.0, 33.0])  # SLANTED's bottom wall
LENGTH = float(np.hypot(*(Q - P)))
U = (Q - P) / LENGTH
OUT = np.array([-U[1], U[0]]) * np.sign(U[0])  # below the slant: outside the map
CUTS = np.linspace(0.1, 0.9, 33)


def kink(t: float, turn: float) -> np.ndarray:
    """The point t along the bottom wall, pushed out (turn > 0) or in so the wall turns `turn`."""
    if turn == 0:
        return P + t * LENGTH * U
    lo, hi = 0.0, 20.0
    for _ in range(80):
        h = (lo + hi) / 2
        bent = np.degrees(np.arctan(h / (t * LENGTH)) + np.arctan(h / ((1 - t) * LENGTH)))
        lo, hi = (h, hi) if bent < abs(turn) else (lo, h)
    return P + t * LENGTH * U + np.sign(turn) * h * OUT


def pt(p) -> tuple[float, float]:
    return float(p[0]), float(p[1])


def kinked(
    t: float, turn: float, apart: float, gap: float = 0.0, side: float = 0.0, skew: float = 0.0
) -> list:
    """SLANTED with its bottom wall kinked at t, `gap` m between the pieces there (below 0: they
    overlap), the second piece moved `side` m outwards, and a straight 4 m stroke `apart` m
    outside the kink, half the turn off each piece (plus `skew` degrees)."""
    top, right, _, left = SLANTED["walls"]
    v = kink(t, turn)
    u1, u2 = (v - P) / np.hypot(*(v - P)), (Q - v) / np.hypot(*(Q - v))
    w = (u1 + u2) / np.hypot(*(u1 + u2))
    n = np.array([-w[1], w[0]]) * np.sign(w[0])
    bottom = [(pt(P), pt(v - gap / 2 * u1)), (pt(v + gap / 2 * u2 + side * n), pt(Q + side * n))]
    c = v + apart * n
    turned = np.radians(skew)
    s = np.array(
        [
            w[0] * np.cos(turned) - w[1] * np.sin(turned),
            w[0] * np.sin(turned) + w[1] * np.cos(turned),
        ]
    )
    return [top, right, *bottom, left, (pt(c - 2.0 * s), pt(c + 2.0 * s))]


def left_as_drawing(walls: list) -> int:
    """The stroke's samples the doubled-line check leaves as drawing (all cells near markers)."""
    layout = make(**dict(SLANTED, size=(50.0, 45.0), walls=walls))
    w, grid = _Walls(layout), Grid.from_layout(layout)
    loose = [np.zeros(len(t), bool) for t in w.t]
    i = len(walls) - 1
    _doubled(w, grid, np.ones(grid.shape, bool), loose, np.array([i]))
    return int((~loose[i]).sum())


@pytest.mark.parametrize("gap", [0.0, 0.3], ids=["joined", "gap"])
@pytest.mark.parametrize("apart", [0.8, 1.6, 2.5])
@pytest.mark.parametrize("turn", [0.0, 2.0, -2.0, 5.0, 10.0, -10.0, 15.0, 19.0])
def test_a_stroke_beside_a_kink_is_beside_the_outline_all_along(turn, apart, gap):
    # on the outer side the nearest point of the outline is the joint itself
    assert [left_as_drawing(kinked(t, turn, apart, gap)) for t in CUTS[::4]] == [0] * 9


@pytest.mark.parametrize("apart", [0.8, 1.6, 2.5])
@pytest.mark.parametrize("turn", [5.0, 10.0, 15.0, 19.0])
@pytest.mark.parametrize(
    "gap, side",
    [(0.2, 0.1), (0.2, 0.3), (0.0, 0.2), (-0.2, 0.0), (-0.3, 0.0), (-0.2, 0.2)],
    ids=["gap-side-0.1", "gap-side-0.3", "side-0.2", "overlap-0.1", "overlap-0.15", "overlap-side"],
)
def test_a_stroke_beside_a_joint_set_off_to_the_side_or_overlapping_is_beside_it(
    turn, apart, gap, side
):
    # the nearest point of the outline is on the gap or a piece's end, whichever way they lie
    walls = [kinked(t, turn, apart, gap, side) for t in CUTS[::4]]
    assert [left_as_drawing(w) for w in walls] == [0] * 9


@pytest.mark.parametrize("gap, side", [(0.0, 0.0), (0.3, 0.0), (0.2, 0.2), (-0.2, 0.0)])
def test_a_stroke_off_parallel_or_on_the_wall_at_a_joint_is_not_marked_by_it(gap, side):
    # 30 degrees off both pieces, or nearer the outline than a wall's thickness: still drawing
    for t in CUTS[::8]:
        for walls in (kinked(t, 10.0, 1.6, gap, side, skew=30.0), kinked(t, 10.0, 0.3, gap, side)):
            layout = make(**dict(SLANTED, size=(50.0, 45.0), walls=walls))
            w, grid = _Walls(layout), Grid.from_layout(layout)
            points = w.a[5] + w.t[5][:, None] * w.d[5]
            assert not _beside_joints(w, grid, np.ones(grid.shape, bool), 5, points).any()


@pytest.mark.parametrize("gap", [0.0, 0.3], ids=["joined", "gap"])
def test_a_stroke_round_the_outside_of_a_corner_is_still_drawing(gap):
    # 25 degrees is no straight run: past an outline wall's end the stroke is ink
    assert all(left_as_drawing(kinked(t, 25.0, 1.6, gap)) for t in CUTS[::4])


@pytest.mark.parametrize(
    "turn, t", [(0.0, 0.65), (2.0, 0.7), (2.0, 0.825), (5.0, 0.775), (10.0, 0.85)]
)
def test_a_stroke_beside_a_kink_gets_the_outside_asked_about(turn, t):
    # main kept the ground without asking: one sample facing the joint read as drawing
    layout = make(**dict(SLANTED, size=(50.0, 45.0), walls=kinked(t, turn, 0.8)))
    assert len(find_outside_questions(layout)) == 1
    assert lost(answered(layout)) > 0


def test_a_stroke_facing_an_exact_joint_is_beside_it_whatever_the_rounding():
    # the sample facing the joint has its foot 2e-16 past both pieces
    walls = kinked(0.65, 0.0, 0.8)
    stroke = make(size=(50.0, 45.0), walls=walls)
    w = _Walls(stroke)
    a, d, _ = w.segments
    sample = w.a[5] + w.t[5][len(w.t[5]) // 2] * w.d[5]
    t = [float((sample - a[j]) @ d[j] / np.hypot(*d[j]) ** 2) for j in (2, 3)]
    assert t[0] > 1.0 and t[1] < 0.0  # the case is real: past both pieces
    assert left_as_drawing(walls) == 0


@pytest.mark.parametrize(
    "seed, short, exact",
    [(5751, 0.3, False), (1814, 0.8, True), (5338, 0.8, True), (5443, 0.8, True)],
)
def test_ends_facing_away_in_a_wall_in_pieces_are_no_joint(seed, short, exact):
    # a short end piece and the piece before it: their outer ends lie under 0.4 m apart facing
    # opposite ways, but neither piece runs past the other's end, so the wall's free end is no joint
    assert_asked_as_drawn_whole(seed, short=short, exact=exact)
