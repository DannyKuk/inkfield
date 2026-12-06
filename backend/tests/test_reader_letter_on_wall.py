"""A letter drawn with a lifted stroke, touching a wall, is cut out whole; wall shapes stay wall."""

import numpy as np
import pytest

from app.reader import read_sketch
from scripts.measure_letter_on_wall import (
    AT,
    SHAPES,
    _box,
    _canvas,
    _ink,
    _page,
    _scaled,
    _walls,
    measure,
)

SIDES = ("floor", "ceiling", "right", "left", "floor and right")
LIFTED = [
    *[("A, bar lifted", wall, 1.0, 3) for wall in SIDES],
    ("A, bar lifted", "floor", 1.5, 2),  # its loop 0.46 of the box, near the 0.5 limit
    *[("X, stroke lifted", wall, 1.0, 3) for wall in SIDES[:4]],
    ("B, stem lifted", "floor", 1.0, 3),
    ("B, stem lifted", "ceiling", 1.0, 3),
    ("B, stem lifted", "floor", 1.5, 5),
    ("B, stem lifted", "ceiling", 0.75, 2),
    ("B, stem lifted", "left", 1.0, 3),
]


@pytest.mark.parametrize(("shape", "wall", "scale", "pen"), LIFTED)
def test_a_letter_with_a_lifted_stroke_on_a_wall_is_one_mark(shape, wall, scale, pen) -> None:
    row = measure(shape, wall, scale, pen, False)
    assert row.marks == 1 and row.whole and row.as_wall < 0.2
    assert row.wall_kept > 0.7  # the letter's foot can leave a bump: two walls end to end


LOOK_ALIKES = [
    (shape, wall)
    for shape, (_, is_letter, walls) in SHAPES.items()
    if not is_letter and shape != "corner, dash under its arm"
    for wall in walls
]


@pytest.mark.parametrize(("shape", "wall"), LOOK_ALIKES)
def test_a_wall_shape_with_a_stroke_or_dot_by_it_stays_wall(shape, wall) -> None:
    row = measure(shape, wall, 1.0, 3, False)
    assert not row.whole and row.as_wall >= 0.4


@pytest.mark.parametrize(("scale", "pen"), [(s, p) for s in (0.75, 1.0, 1.5) for p in (2, 3, 5)])
def test_a_half_round_bay_with_a_stroke_inside_is_too_roomy_for_a_letter(scale, pen) -> None:
    """Its loop (0.53 to 0.68 of the box) is over the 0.5 an A's legs on a floor reach."""
    assert not measure("bay, stroke inside", "floor", scale, pen, False).whole


def test_a_corner_with_a_dash_under_its_arm_is_cut_out_with_its_lines_as_fallback() -> None:
    """A known wrong cut: arm end and dash ends are 3 free ends. Named "other", the cutout gives
    back the stub, the arm and the dash."""
    strokes = _scaled(SHAPES["corner, dash under its arm"][0](), 1.0)
    base = _canvas(False)
    ink = _ink(strokes, 3, base.shape[:2])
    wall = _ink(_walls("floor", _box(strokes), 3), 3, base.shape[:2])
    reading = read_sketch(_page(base, ink, wall))
    (cut,) = [c for c in reading.cutouts if abs(c.box_px[0] - AT[0]) < 10]
    assert cut.read_as == "marker" and cut.box_px[2] >= 60 and cut.box_px[3] >= 60
    scale = reading.size_m[0] / reading.pixels.size_px[0]
    lengths = sorted(
        float(np.hypot(*(np.array(w.b) - np.array(w.a)))) / scale for w in cut.fallback_walls
    )
    assert len(lengths) == 3 and lengths[0] > 15 and lengths[1] > 50


def test_a_b_pressed_on_a_side_wall_by_its_bowls_is_still_only_its_stem() -> None:
    """Known limit: the wall's cut splits the bowls into hooks, so the stem is the only mark."""
    row = measure("B, stem lifted", "right", 1.0, 3, False)
    assert row.marks == 1 and not row.whole


@pytest.mark.parametrize("pen", [3, 5])
@pytest.mark.parametrize("attached", [True, False])
def test_a_long_stroke_reaching_under_a_corner_is_no_lifted_stroke(pen, attached) -> None:
    """A 115 px stub ending under a corner's arm is judged on its whole length, not the bit
    near the corner: the corner stays wall and the stub keeps its length."""
    d = pen - 1
    corner = [[(700, 564), (700, 500), (760, 500)]]
    walls = [[(500, 564 + d), (960, 564 + d)]]
    if attached:  # coming off a side wall: a piece of the same part
        walls.append([(830, 350), (830, 564 + d)])
        stub = [[(830, 518), (720, 518)]]
    else:
        stub = [[(835, 518), (720, 518)]]
    base = _canvas(False)
    shape = base.shape[:2]
    reading = read_sketch(_page(base, _ink(corner + stub, pen, shape), _ink(walls, pen, shape)))
    assert not [c for c in reading.cutouts if c.read_as == "marker"]
    assert len(reading.walls) == (12 if attached else 9)


def test_a_stroke_leaving_the_wall_s_box_is_judged_whole() -> None:
    """The floor ends under the corner's arm, so most of the 115 px stroke lies outside the wall
    part's box: cut to that box it would pass as a short lifted stroke."""
    corner = [[(700, 564), (700, 500), (760, 500)], [(835, 518), (720, 518)]]
    base = _canvas(False)
    shape = base.shape[:2]
    floor = _ink([[(500, 566), (750, 566)]], 3, shape)
    reading = read_sketch(_page(base, _ink(corner, 3, shape), floor))
    assert not [c for c in reading.cutouts if c.read_as == "marker"]
    assert len(reading.walls) == 9
