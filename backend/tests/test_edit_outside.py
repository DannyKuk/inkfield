"""A saved edit keeps an `outside` answer only while the ground it takes stays within what it
took."""

import numpy as np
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


def test_answers_that_together_take_new_shared_ground_are_all_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ground markers reach only through two answered regions goes with both, so it is in neither
    point's own ground: here the edit makes such ground (cell 2) where the base had none."""
    p, q = (1.0, 1.0), (3.0, 1.0)
    base = make(size=(20.0, 20.0)).model_copy(update={"outside": [p, q]})
    edit = base.model_copy(update={"theme": "desert"})

    def lost_ground(layout: Layout, grid) -> np.ndarray:  # cell 0: p's region, 1: q's, 2: shared
        cells = np.zeros((1, 3), bool)
        for i, point in enumerate((p, q)):
            cells[0, i] = point in layout.outside
        cells[0, 2] = layout.theme == "desert" and len(layout.outside) == 2
        return cells

    monkeypatch.setattr("app.agent.edit.lost_ground", lost_ground)
    assert kept_outside(edit.model_copy(update={"outside": [p]}), base).outside == [p]  # alone
    assert kept_outside(edit, base).outside == []  # together they take cell 2: none is kept
    assert kept_outside(base, base).outside == [p, q]  # no new shared ground: both kept


def test_a_point_that_was_never_answered_is_dropped() -> None:
    unanswered = make(**SLANTED)
    edited = unanswered.model_copy(update={"outside": [POINT]})
    assert kept_outside(edited, unanswered).outside == []  # its ground was not asked about
