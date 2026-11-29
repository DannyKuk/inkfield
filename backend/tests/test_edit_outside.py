"""A saved edit keeps an `outside` answer only while the ground it takes stays within what it
took."""

import pytest

from app.agent.edit import kept_outside, taken
from app.layout import Layout
from tests.test_map_area import SLANTED, SLANTED_LOST, answered, lost
from tests.test_rules_geometry import make

WALLS = SLANTED["walls"]
BASE = answered(make(**SLANTED))
(POINT,) = BASE.outside


def slanted(walls=WALLS, **markers) -> Layout:
    """SLANTED as edited, still carrying the base's answer."""
    return make(**{**SLANTED, "walls": walls, **markers}).model_copy(
        update={"outside": BASE.outside}
    )


def test_the_base_answer_takes_the_ground_under_the_slant() -> None:
    assert int(taken(BASE, POINT).sum()) == SLANTED_LOST


# Each row: the edit, kept or not, and the cells the point would take on the edited map.
CASES = {
    "O1 nothing near the gap": (slanted(WALLS + [((20.0, 8.0), (30.0, 8.0))]), True, 221),
    "O2 a wall covers the point": (
        slanted(WALLS + [((POINT[0] - 2, POINT[1]), (POINT[0] + 2, POINT[1]))]),
        False,
        0,
    ),
    "O3 a spawn moved into that ground": (slanted(a=POINT), False, 0),
    "O4 the gap drawn closed": (slanted(WALLS[:3] + [((8.0, 33.0), (5.0, 5.0))]), False, 0),
    "O4 the outline wall erased": (slanted(WALLS[:2] + WALLS[3:]), False, 0),
    "O5 the outline moved so the region shrinks": (
        slanted([*WALLS[:2], ((45.0, 36.0), (7.0, 33.0)), WALLS[3]]),
        True,
        209,
    ),
    "O6 the outline moved so the region grows": (
        slanted([*WALLS[:2], ((45.0, 36.0), (8.0, 32.0)), WALLS[3]]),
        False,
        299,
    ),
}


@pytest.mark.parametrize("edited, kept, cells", CASES.values(), ids=CASES.keys())
def test_an_answer_is_kept_only_while_its_ground_does_not_grow(
    edited: Layout, kept: bool, cells: int
) -> None:
    assert int(taken(edited, POINT).sum()) == cells
    out = kept_outside(edited, BASE)
    assert out.outside == (BASE.outside if kept else [])
    assert lost(out) == (cells if kept else 0)  # a dropped answer's ground stays on the map
    assert out.model_dump(exclude={"outside"}) == edited.model_dump(exclude={"outside"})


def test_o7_new_cut_off_ground_with_no_answer_stays_on_the_map() -> None:
    closed = make(**{**SLANTED, "walls": WALLS[:3] + [((8.0, 33.0), (5.0, 5.0))]})
    gap = make(**SLANTED)  # the edit opened the gap: ground is cut off, nobody answered it
    out = kept_outside(gap, closed)
    assert out.outside == [] and lost(out) == 0


def test_a_point_that_was_never_answered_is_dropped() -> None:
    unanswered = make(**SLANTED)
    edited = unanswered.model_copy(update={"outside": [POINT]})
    assert kept_outside(edited, unanswered).outside == []  # its ground was not asked about
