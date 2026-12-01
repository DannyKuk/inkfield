"""The walk grid reads a small gap at a wall joint as wall, as the wall drawn whole."""

import numpy as np
import pytest

from app.rules.grid import CELL_M, WALL_THICKNESS_M, Grid, _mark_capsule, _mark_polygon
from app.rules.map_area import _walls_closings
from tests.test_map_area import gapped, in_pieces, loose_outline
from tests.test_rules_geometry import make

SHEET = (30.0, 30.0)


def blocked(walls: list, covers: list = ()) -> np.ndarray:
    covers = [(c, "low") for c in covers]
    layout = make(size=SHEET, walls=walls, covers=covers, a=(1, 1), b=(29, 29), x=(1, 29))
    return Grid.from_layout(layout).blocked


def marked(walls: list, covers: list = (), size: tuple = SHEET) -> np.ndarray:
    """Each wall and cover marked on its own: no gap filled."""
    cells = np.zeros((int(size[1] / CELL_M), int(size[0] / CELL_M)), bool)
    for a, b in walls:
        _mark_capsule(cells, CELL_M, a, b, WALL_THICKNESS_M / 2)
    for c in covers:
        _mark_polygon(cells, CELL_M, c)
    return cells


def placements(deg: float, turn: float = 0.0):
    """A 10 m wall at `deg` with a joint at its middle, the second piece turned `turn` degrees,
    moved 0 to 0.5 m along and across so every cell line position comes up: (joint, u1, u2, n)."""
    u1 = np.array([np.cos(np.radians(deg)), np.sin(np.radians(deg))])
    u2 = np.array([np.cos(np.radians(deg + turn)), np.sin(np.radians(deg + turn))])
    n = np.array([-u1[1], u1[0]])
    for along in np.arange(0.0, 0.5, 0.02):
        for across in np.arange(0.0, 0.5, 0.05):
            yield np.array([15.0, 15.0]) + along * u1 + across * n, u1, u2, n


def pt(p) -> tuple[float, float]:
    return float(p[0]), float(p[1])


def split(v, u1, u2, gap: float) -> list:
    """The two pieces either side of the joint v, each stopping gap / 2 short of it."""
    return [(pt(v - 5 * u1), pt(v - gap / 2 * u1)), (pt(v + gap / 2 * u2), pt(v + 5 * u2))]


@pytest.mark.parametrize("gap", [0.04, 0.2, 0.34, 0.39])
@pytest.mark.parametrize("deg", [0.0, 10.0, 30.0, 45.0])
def test_a_gap_at_a_joint_blocks_the_cells_of_the_wall_drawn_whole(deg, gap):
    differ = 0
    for v, u1, _, _ in placements(deg):
        pieces = split(v, u1, u1, gap)
        assert np.array_equal(blocked(pieces), blocked([(pieces[0][0], pieces[1][1])]))
        differ += not np.array_equal(marked(pieces), blocked(pieces))
    if deg and gap >= 0.34:  # the case is real: marked on their own, the pieces leave a cell open
        assert differ


@pytest.mark.parametrize("deg", [10.0, 30.0, 45.0])
def test_a_gap_over_a_walls_thickness_is_two_strokes_and_stays_open(deg):
    differ = 0
    for v, u1, _, _ in placements(deg):
        pieces = split(v, u1, u1, 0.41)
        assert np.array_equal(blocked(pieces), marked(pieces))
        differ += not np.array_equal(blocked(pieces), blocked([(pieces[0][0], pieces[1][1])]))
    assert differ


def test_pieces_a_rounding_error_apart_block_the_wall_drawn_whole():
    a, b = (10.0, 12.3), (20.0, 17.9)
    joint = (15.0, 15.1)
    nudged = (float(np.nextafter(joint[0], 99.0)), joint[1])
    assert np.array_equal(blocked([(a, joint), (nudged, b)]), blocked([(a, b)]))


@pytest.mark.parametrize("turn", [2.0, -10.0, 19.0])
def test_the_gap_at_a_kinked_joint_is_filled_along_the_line_between_the_ends(turn):
    differ = 0
    for v, u1, u2, _ in placements(30.0, turn):
        pieces = split(v, u1, u2, 0.34)
        between = (pieces[0][1], pieces[1][0])
        assert np.array_equal(blocked(pieces), marked([*pieces, between]))
        differ += not np.array_equal(marked(pieces), marked([*pieces, between]))
    assert differ  # the case is real: unfilled, some placement leaves a cell open


@pytest.mark.parametrize("turn", [25.0, 90.0])
def test_a_gap_at_a_corner_is_not_a_joint_and_stays_as_drawn(turn):
    differ = 0
    for v, u1, u2, _ in placements(45.0, turn):
        pieces = split(v, u1, u2, 0.34)
        assert np.array_equal(blocked(pieces), marked(pieces))
        differ += not np.array_equal(
            marked(pieces), marked([*pieces, (pieces[0][1], pieces[1][0])])
        )
    # at 90 degrees the ends' discs already cover the line between them
    assert differ or turn == 90.0  # the case is real: filled, a placement would block a cell


@pytest.mark.parametrize("off", [0.0, 1e-4])
def test_ends_tied_for_nearest_both_fill_and_a_nearer_one_alone(off):
    # two pieces start 0.38 m on and 0.1 m either side of a wall's end: a tie fills both gaps
    differ = 0
    for v, u, _, n in placements(30.0):
        a = (pt(v - 5 * u), pt(v))
        b = (pt(v + 0.38 * u + 0.1 * n), pt(v + 5 * u + 0.1 * n))
        c = (pt(v + (0.38 + off) * u - 0.1 * n), pt(v + 5 * u - 0.1 * n))
        both = marked([a, b, c, (a[1], b[0]), (a[1], c[0])])
        nearer = marked([a, b, c, (a[1], b[0])])
        assert np.array_equal(blocked([a, b, c]), nearer if off else both)
        differ += not np.array_equal(both, nearer)
    assert differ  # the case is real


@pytest.mark.parametrize("deg", [30.0, 45.0])
def test_a_gap_beside_a_cover_blocks_the_wall_drawn_whole_and_the_cover(deg):
    for v, u1, _, n in placements(deg):
        c = v + 0.3 * n  # a 1 m square whose corner sits 0.3 m off the gap's middle
        cover = [pt(c), pt(c + n), pt(c + n + u1), pt(c + u1)]
        pieces = split(v, u1, u1, 0.34)
        whole = [(pieces[0][0], pieces[1][1])]
        assert np.array_equal(blocked(pieces, [cover]), blocked(whole, [cover]))


def test_a_wall_ending_short_of_a_cover_is_no_joint():
    cover = [(15.3, 13.0), (17.0, 13.0), (17.0, 17.0), (15.3, 17.0)]
    wall = [((5.0, 12.6), (15.0, 15.1))]
    assert np.array_equal(blocked(wall, [cover]), marked(wall, [cover]))


def test_a_stroke_ending_beside_a_joint_is_not_joined_across_to_it():
    # random map 1337: a stroke at 15 degrees ends 0.25 m from a piece end in the gap, the other
    # piece's end 0.248 m away; filled to the stroke too, a cell drawn whole leaves open was wall
    wall = [((54.56, 6.3), (47.914, 6.3)), ((47.666, 6.3), (44.3, 6.3))]
    stroke = ((45.61, 5.93), (47.79, 6.52))
    pieces = make(size=(70.0, 60.0), walls=[*wall, stroke])
    whole = make(size=(70.0, 60.0), walls=[((54.56, 6.3), (44.3, 6.3)), stroke])
    filled = marked([*wall, stroke, ((47.914, 6.3), (47.666, 6.3))], size=(70.0, 60.0))
    assert np.array_equal(Grid.from_layout(pieces).blocked, filled)
    assert np.array_equal(filled, Grid.from_layout(whole).blocked)
    across = marked([*wall, stroke, (stroke[1], (47.914, 6.3))], size=(70.0, 60.0))
    assert not np.array_equal(across | filled, filled)  # the case is real


@pytest.mark.parametrize("seed", [914, 1302, 1559, 5683])
def test_a_stroke_ending_by_a_cut_in_a_wall_in_short_pieces_blocks_the_cells_drawn_whole(seed):
    # each wall in 2.5 m pieces: a stroke's end lies straight on, under 0.4 m, from a cut
    whole = loose_outline(seed)
    split = make(size=whole.size_m, walls=in_pieces([(w.a, w.b) for w in whole.walls]))
    assert np.array_equal(Grid.from_layout(split).blocked, Grid.from_layout(whole).blocked)


@pytest.mark.parametrize("seed", [1695, 2064, 3690, 3870, 4250])
def test_the_map_area_reads_the_walls_as_the_walk_grid_does(seed):
    whole = loose_outline(seed)
    walls = gapped([(w.a, w.b) for w in whole.walls], seed)
    layout = make(size=whole.size_m, walls=walls)
    grid = Grid.from_layout(layout)
    assert np.array_equal(_walls_closings(layout, grid, 4.0)[0], grid.blocked)
    assert np.array_equal(grid.blocked, Grid.from_layout(whole).blocked)
