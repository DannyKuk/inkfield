"""A wall end on the small gap at another wall's joint is joined, as on that wall drawn whole."""

import numpy as np
import pytest

from app.reader.outside import find_outside_questions
from app.rules.border import open_edges
from app.rules.map_area import _closings, _wall_ends
from tests.test_map_area import SLANTED, answered, lost
from tests.test_rules_geometry import make


def pt(p) -> tuple[float, float]:
    return float(p[0]), float(p[1])


def stem_end(gap: float | None, along: float, off: float, deg: float = 90.0, wall: float = 0.0):
    """A 20 m wall through (15, 10) at `wall` degrees, cut there with `gap` m between the pieces
    (None: drawn whole), and a 5 m stem leaving at `deg` from a point `along` the wall from the
    gap's middle and `off` across it: whether the stem's end is joined, and its closings."""
    u = np.array([np.cos(np.radians(wall)), np.sin(np.radians(wall))])
    n = np.array([-u[1], u[0]])
    mid = np.array([15.0, 10.0])
    a, b = mid - 10 * u, mid + 10 * u
    walls = [(a, b)] if gap is None else [(a, mid - gap / 2 * u), (mid + gap / 2 * u, b)]
    end = mid + along * u + off * n
    walls.append((end, end + 5 * (np.cos(np.radians(deg)) * u + np.sin(np.radians(deg)) * n)))
    walls = [(pt(p), pt(q)) for p, q in walls]
    layout = make(size=(40.0, 30.0), walls=walls, a=(2, 2), b=(38, 28), x=(2, 28))
    ends = _wall_ends(layout)
    closed = [c for c in _closings(layout, 4.0, ends) if np.allclose(c[0], end)]
    return bool(ends.joined[len(walls) - 1]), closed


@pytest.mark.parametrize(
    "gap, along, off",
    [
        (0.2, 0.0, 0.39),
        (0.3, 0.0, 0.39),
        (0.34, 0.0, 0.37),
        (0.34, 0.0, 0.39),
        (0.39, 0.0, 0.35),
        (0.39, 0.0, 0.39),
        (0.39, 0.1, 0.39),
        (0.04, 0.0, 0.39),
        (0.3, 0.1, 0.37),
    ],
)
def test_an_end_on_the_gap_at_a_joint_is_joined_as_drawn_whole(gap, along, off):
    assert stem_end(None, along, off) == (True, [])
    assert stem_end(gap, along, off) == (True, [])


@pytest.mark.parametrize(
    "kw",
    [dict(deg=45.0), dict(deg=135.0), dict(deg=160.0), dict(wall=37.0), dict(off=-0.39, deg=-90.0)],
    ids=["stem-45", "stem-135", "stem-160", "wall-37", "other-side"],
)
def test_an_end_on_the_gap_is_joined_whichever_way_the_walls_run(kw):
    kw = {"along": 0.0, "off": 0.39, **kw}
    assert stem_end(None, **kw) == stem_end(0.34, **kw) == (True, [])


def test_an_end_past_a_walls_thickness_off_the_gap_stays_free():
    for gap in (None, 0.2, 0.34):
        joined, closed = stem_end(gap, 0.0, 0.41)
        assert not joined and len(closed) == 1


def test_pieces_over_a_walls_thickness_apart_are_two_strokes_and_the_end_stays_free():
    # drawn whole it is joined; 0.41 m apart the pieces are no joint, so there is no gap to sit on
    assert stem_end(None, 0.0, 0.39) == (True, [])
    joined, closed = stem_end(0.41, 0.0, 0.39)
    assert not joined and len(closed) == 1


def overshot_onto(gap: float | None, by: float) -> list:
    """SLANTED with its right wall running `by` m past the bottom corner, ending 0.39 m from a
    stroke drawn again under the slant, that stroke with a `gap` at the end's foot."""
    top, _, bottom, left = SLANTED["walls"]
    end = np.array([45.0, 36.0 + by])
    u = np.array([-37.0, -3.0]) / np.hypot(37.0, 3.0)
    n = np.array([-u[1], u[0]]) * np.sign(u[0])
    foot = end + 0.39 * n
    a, b = foot + 0.6 / u[0] * u, foot + 25.0 * u  # from 0.6 m past the right wall
    stroke = [(a, b)] if gap is None else [(a, foot - gap / 2 * u), (foot + gap / 2 * u, b)]
    return [top, ((45.0, 5.0), pt(end)), bottom, left, *((pt(p), pt(q)) for p, q in stroke)]


@pytest.mark.parametrize("by", [1.0, 2.5])
def test_an_outline_end_on_a_gapped_stroke_reads_as_on_that_stroke_drawn_whole(by):
    # main closed it 0.39 m to the foot in the gap; the questions and open edges were the same
    readings = []
    for gap in (None, 0.34):
        layout = make(**dict(SLANTED, size=(50.0, 45.0), walls=overshot_onto(gap, by)))
        cuts = [(q.area_m2, q.point) for q in find_outside_questions(layout)]
        edges = [round(e.length_m, 6) for e in open_edges(layout)]
        readings.append((len(_closings(layout, 4.0)), cuts, lost(answered(layout)), edges))
    assert readings[0] == readings[1]
    assert readings[0][0] == 3
