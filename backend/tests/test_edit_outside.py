"""A saved edit keeps an `outside` answer only while the ground it takes stays within what it
took."""

import numpy as np
import pytest

from app.agent.edit import kept_outside, taken
from app.fixes.fences import AddBorder, AddFence, add_border, add_fence
from app.layout import Cover, Layout
from app.rules.border import open_edges
from app.rules.grid import Grid
from app.rules.map_area import map_area
from app.scene.build import scene_spec
from tests.test_map_area import SLANTED, SLANTED_LOST, THREE_QUESTIONS, answered, lost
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


GAP = AddFence(a=(6.0, 30.5), b=(8.0, 33.0))
FENCED = add_fence(BASE, GAP)
(FENCE,) = FENCED.covers
TWICE = add_fence(FENCED, GAP)
OFF = 3261  # cells off the map with the gap answered, fenced or not
JOINED = 3040  # the same once the ground behind the gap joins the map


def covers(layout: Layout, *shapes: Cover) -> Layout:
    return layout.model_copy(update={"covers": list(shapes)})


def moved(cover: Cover, dx: float, dy: float) -> Cover:
    return cover.model_copy(update={"points": [(x + dx, y + dy) for x, y in cover.points]})


def off_and_barriers(layout: Layout) -> tuple[int, int]:
    """Cells off the map, and the scene's barriers at the gap (not on an open edge)."""
    off = int((~map_area(layout, Grid.from_layout(layout))).sum())
    edges = sum(len(e.segments) for e in open_edges(layout))
    return off, sum(s.name == "barrier" for s in scene_spec(layout).primitives) - edges


def test_the_fence_shuts_the_ground_the_answer_names() -> None:
    assert int(taken(FENCED, POINT).sum()) == 0
    assert off_and_barriers(FENCED) == off_and_barriers(BASE) == (OFF, 1)


HALF = add_fence(BASE, AddFence(a=(6.0, 30.5), b=(7.0, 31.75))).covers[-1]
GROWN = slanted([*WALLS[:2], ((45.0, 36.0), (8.0, 32.0)), WALLS[3]]).walls
SHRUNK = slanted([*WALLS[:2], ((45.0, 36.0), (7.0, 33.0)), WALLS[3]]).walls
# Each row: the base, its edit, the answer kept or not, and cells off the map after the save.
FENCE_CASES = {
    "F1 the fence taken out": (FENCED, covers(FENCED), True, OFF),
    "F3 the fence dragged off the gap": (FENCED, covers(FENCED, moved(FENCE, 20, -15)), True, OFF),
    # dragged into the ground behind: the map area reads it as drawn there, as on main
    "F3b the fence dragged outward": (FENCED, covers(FENCED, moved(FENCE, -1, 1)), True, JOINED),
    "F4 the fence cut to half": (FENCED, covers(FENCED, HALF), True, OFF),
    "F8 one of two fences taken out": (TWICE, covers(TWICE, TWICE.covers[0]), True, OFF),
    "F8 both fences taken out": (TWICE, covers(TWICE), True, OFF),
    "F9 taken out, the region grows": (
        FENCED,
        covers(FENCED).model_copy(update={"walls": GROWN}),
        False,
        JOINED,
    ),
    "F9 taken out, the region shrinks": (
        FENCED,
        covers(FENCED).model_copy(update={"walls": SHRUNK}),
        True,
        3249,
    ),
}


@pytest.mark.parametrize("base, edited, kept, off", FENCE_CASES.values(), ids=FENCE_CASES.keys())
def test_an_approved_fence_does_not_change_what_the_answer_names(
    base: Layout, edited: Layout, kept: bool, off: int
) -> None:
    out = kept_outside(edited, base, BASE)
    assert out.outside == (BASE.outside if kept else [])
    assert off_and_barriers(out) == (off, 0 if off == JOINED else 1)  # joined: no gap barrier


def test_f2_a_save_that_keeps_the_fence_keeps_the_answer_for_a_later_save() -> None:
    x, y = FENCED.markers.objective
    markers = FENCED.markers.model_copy(update={"objective": (x - 0.3, y)})
    first = kept_outside(FENCED.model_copy(update={"markers": markers}), FENCED, BASE)
    assert first.outside == BASE.outside
    second = kept_outside(covers(first), first, BASE)
    assert second.outside == BASE.outside and off_and_barriers(second) == (OFF, 1)
    assert kept_outside(FENCED, FENCED, BASE) == FENCED  # an unchanged save is still no change


def area(layout: Layout) -> bytes:
    return map_area(layout, Grid.from_layout(layout)).tobytes()


def test_f5_a_border_fence_taken_out_gives_the_map_back_and_keeps_the_gaps_answer() -> None:
    open_top = answered(make(**{**SLANTED, "walls": WALLS[1:]}))
    assert open_top.outside == BASE.outside
    fenced = add_fence(open_top, GAP)
    (edge,) = open_edges(fenced)
    both = add_border(fenced, AddBorder(points=list(edge.points), ring=edge.ring))
    gap_fence, *border = both.covers
    for edited in (covers(both, gap_fence), covers(both, *border), covers(both)):
        assert kept_outside(edited, both, open_top).outside == BASE.outside
    assert area(kept_outside(covers(both), both, open_top)) == area(open_top)


OWN = FENCE.model_copy(update={"fence": False})  # the user's own low cover across the gap
ALONG = 0.5 / 3.2  # 0.5 m along the gap, whose (2, 2.5) m run is 3.2 m long
CRATE = Cover(points=[(14.0, 34.0), (16.0, 34.0), (16.0, 35.0), (14.0, 35.0)], height="low")
# Each row: the cover drawn in one save, cells off the map while it is there; the next save
# takes it out. A cover poking into the ground behind brings that ground in while it stands.
COVER_CASES = {
    "F6 a low cover across the gap": (OWN, OFF),
    "a full-height cover across the gap": (OWN.model_copy(update={"height": "full"}), OFF),
    "the cover cut to half": (HALF.model_copy(update={"fence": False}), OFF),
    "moved 0.5 m along the gap, past its end": (moved(OWN, 2 * ALONG, 2.5 * ALONG), JOINED),
    "moved 0.5 m along the gap, the other way": (moved(OWN, -2 * ALONG, -2.5 * ALONG), OFF),
    "moved 0.5 m outward": (moved(OWN, -0.4, 0.3), JOINED),
    "moved 0.5 m inward": (moved(OWN, 0.4, -0.3), OFF),
    "a crate drawn in the answered ground": (CRATE, JOINED),
}


@pytest.mark.parametrize("cover, off", COVER_CASES.values(), ids=COVER_CASES.keys())
def test_the_users_own_cover_does_not_change_what_the_answer_names(cover: Cover, off: int) -> None:
    drawn = kept_outside(covers(BASE, cover), BASE)
    assert drawn.outside == BASE.outside
    assert off_and_barriers(drawn) == (off, 0 if off == JOINED else 1)
    assert kept_outside(drawn, drawn, BASE) == drawn  # an unchanged save is still no change
    after = kept_outside(covers(drawn), drawn, BASE)
    assert after.outside == BASE.outside and off_and_barriers(after) == (OFF, 1)


def test_f6_a_save_between_drawing_the_cover_and_taking_it_out_keeps_the_answer() -> None:
    drawn = kept_outside(covers(BASE, OWN), BASE)
    x, y = drawn.markers.objective
    markers = drawn.markers.model_copy(update={"objective": (x - 0.3, y)})
    nudged = kept_outside(drawn.model_copy(update={"markers": markers}), drawn, BASE)
    cut = kept_outside(covers(nudged, HALF.model_copy(update={"fence": False})), nudged, BASE)
    after = kept_outside(covers(cut), cut, BASE)
    for out in (drawn, nudged, cut, after):
        assert out.outside == BASE.outside and off_and_barriers(out) == (OFF, 1)


@pytest.mark.parametrize("grown, kept, off", [(GROWN, False, JOINED), (SHRUNK, True, 3249)])
def test_f9_the_users_cover_taken_out_while_the_region_changes(
    grown: list, kept: bool, off: int
) -> None:
    """A region that grows still drops the answer: the grown ground was never asked about."""
    drawn = kept_outside(covers(BASE, OWN), BASE)
    out = kept_outside(covers(drawn).model_copy(update={"walls": grown}), drawn, BASE)
    assert out.outside == (BASE.outside if kept else [])
    assert off_and_barriers(out) == (off, 0 if off == JOINED else 1)


def test_a_cover_does_not_hide_a_region_that_grows() -> None:
    edited = covers(BASE.model_copy(update={"walls": GROWN}), OWN)
    assert kept_outside(edited, BASE).outside == []  # drawn with the slant moved
    assert kept_outside(edited, covers(BASE, OWN), BASE).outside == []  # the cover already there


def _on_slant(x: float) -> tuple[float, float]:
    return (x, 33.0 + 3.0 * (x - 8.0) / 37.0)


# Room S above the slant: door dA (x 22-24) in the slant to the answered ground, door d0 on top.
ROOM_S = [
    *WALLS[:2],
    ((45.0, 36.0), _on_slant(24.0)),
    (_on_slant(22.0), (8.0, 33.0)),
    WALLS[3],
    ((20.0, 28.0), _on_slant(20.0)),
    ((26.0, 28.0), _on_slant(26.0)),
    ((20.0, 28.0), (22.0, 28.0)),
    ((24.0, 28.0), (26.0, 28.0)),
]
D0_SHUT = slanted([*ROOM_S, ((22.0, 28.0), (24.0, 28.0))]).walls
IN_DA = Cover(points=[(21.0, 33.0), (25.0, 33.0), (25.0, 34.5), (21.0, 34.5)], height="low")


@pytest.mark.parametrize("fence", [False, True], ids=["own crate", "approved fence"])
def test_a_cover_does_not_hide_ground_a_wall_edit_joins_to_the_answered_region(
    fence: bool,
) -> None:
    """Room S, once d0 is shut, is reached only through the answered ground: without the cover
    in dA the answer would take it too, so it is dropped and S stays on the map."""
    base = answered(make(**{**SLANTED, "walls": ROOM_S}))
    assert base.outside == BASE.outside and int(taken(base, POINT).sum()) == SLANTED_LOST
    crate = kept_outside(covers(base, IN_DA.model_copy(update={"fence": fence})), base)
    assert crate.outside == BASE.outside
    shut = kept_outside(crate.model_copy(update={"walls": D0_SHUT}), crate, base)
    assert shut.outside == [] and off_and_barriers(shut)[0] == JOINED
    out = kept_outside(covers(shut), shut, base)
    assert out.outside == [] and off_and_barriers(out)[0] == JOINED
    assert kept_outside(base.model_copy(update={"walls": D0_SHUT}), base).outside == []


def test_a_cover_standing_when_asked_names_the_ground_the_question_showed() -> None:
    """Read with d0 walled and a crate in dA: the question shows 221 cells and room S sealed,
    so taking the crate out must not take S (108 cells) off the map."""
    asked = answered(
        covers(make(**{**SLANTED, "walls": ROOM_S}), IN_DA).model_copy(update={"walls": D0_SHUT})
    )
    assert asked.outside == BASE.outside and int(taken(asked, POINT).sum()) == SLANTED_LOST
    assert kept_outside(asked, asked, asked) == asked  # an unchanged save is still no change
    x, y = asked.markers.objective
    markers = asked.markers.model_copy(update={"objective": (x - 0.3, y)})
    nudged = kept_outside(asked.model_copy(update={"markers": markers}), asked, asked)
    assert nudged.outside == BASE.outside and off_and_barriers(nudged)[0] == OFF
    out = kept_outside(covers(nudged), nudged, asked)
    assert out.outside == [] and off_and_barriers(out)[0] == JOINED


def test_a_crate_that_plugs_the_rooms_door_drops_the_answer() -> None:
    """With d0 plugged by a crate, S is reached only through the answered ground."""
    base = answered(make(**{**SLANTED, "walls": ROOM_S}))
    plug = Cover(points=[(21.5, 27.5), (24.5, 27.5), (24.5, 28.5), (21.5, 28.5)], height="low")
    assert int(taken(covers(base, plug), POINT).sum()) > SLANTED_LOST
    out = kept_outside(covers(base, plug), base)
    assert out.outside == [] and off_and_barriers(out)[0] == JOINED


def test_answers_asked_with_a_cover_standing_that_take_shared_ground_once_it_is_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shared ground (cell 2) the cover shut when the question was asked goes with neither
    answer alone but with both together, so taking the cover out drops both."""
    p, q = (1.0, 1.0), (3.0, 1.0)
    crate = Cover(points=[(10.0, 10.0), (11.0, 10.0), (11.0, 11.0)], height="low")
    asked = make(size=(20.0, 20.0)).model_copy(update={"outside": [p, q], "covers": [crate]})

    def lost_ground(layout: Layout, grid) -> np.ndarray:  # cell 0: p's region, 1: q's, 2: shared
        cells = np.zeros((1, 3), bool)
        for i, point in enumerate((p, q)):
            cells[0, i] = point in layout.outside
        cells[0, 2] = len(layout.outside) == 2 and not layout.covers
        return cells

    monkeypatch.setattr("app.agent.edit.lost_ground", lost_ground)
    assert kept_outside(asked, asked, asked).outside == [p, q]  # unchanged: both kept
    out = covers(asked)
    assert kept_outside(out.model_copy(update={"outside": [p]}), asked, asked).outside == [p]
    assert kept_outside(out, asked, asked).outside == []  # together they take cell 2


def test_answers_that_together_take_new_shared_ground_without_covers_are_all_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """As the shared-ground test, but a cover shuts the new shared ground (cell 2) on the map as
    it is: taking the cover out later would hand it over unasked."""
    p, q = (1.0, 1.0), (3.0, 1.0)
    crate = Cover(points=[(10.0, 10.0), (11.0, 10.0), (11.0, 11.0)], height="low")
    base = make(size=(20.0, 20.0)).model_copy(update={"outside": [p, q], "covers": [crate]})
    edit = base.model_copy(update={"theme": "desert"})

    def lost_ground(layout: Layout, grid) -> np.ndarray:  # cell 0: p's region, 1: q's, 2: shared
        cells = np.zeros((1, 3), bool)
        for i, point in enumerate((p, q)):
            cells[0, i] = point in layout.outside
        both = layout.theme == "desert" and len(layout.outside) == 2
        cells[0, 2] = both and not layout.covers
        return cells

    monkeypatch.setattr("app.agent.edit.lost_ground", lost_ground)
    assert kept_outside(edit.model_copy(update={"outside": [p]}), base).outside == [p]  # alone
    assert kept_outside(edit, base).outside == []  # together, without the cover: cell 2
    assert kept_outside(base, base).outside == [p, q]


THREE = answered(make(**THREE_QUESTIONS))


@pytest.mark.parametrize(
    "gap",
    [AddFence(a=(33.07, 9.95), b=(29.34, 9.95)), AddFence(a=(44.48, 38.66), b=(44.48, 35.55))],
    ids=["top gap", "right gap"],
)
def test_f10_one_gap_fenced_of_several_into_one_area_keeps_every_answer(gap: AddFence) -> None:
    """With one of two gaps fenced, each answer behind them takes more than without the fence."""
    fenced = add_fence(THREE, gap)
    assert [int(taken(fenced, p).sum()) for p in fenced.outside] == [486, 64, 486]
    assert kept_outside(fenced, fenced, THREE) == fenced  # an unchanged save is still no change
    x, y = fenced.markers.objective
    markers = fenced.markers.model_copy(update={"objective": (x - 0.3, y)})
    nudged = kept_outside(fenced.model_copy(update={"markers": markers}), fenced, THREE)
    removed = kept_outside(covers(nudged), nudged, THREE)
    for out in (nudged, removed):
        assert out.outside == THREE.outside
        assert int((~map_area(out, Grid.from_layout(out))).sum()) == 11540


@pytest.mark.parametrize(
    "gap",
    [AddFence(a=(33.07, 9.95), b=(29.34, 9.95)), AddFence(a=(44.48, 38.66), b=(44.48, 35.55))],
    ids=["top gap", "right gap"],
)
def test_the_users_cover_across_one_of_several_gaps_keeps_every_answer(gap: AddFence) -> None:
    """Each answer alone then takes the ground behind both gaps; together they took it already."""
    cover = add_fence(THREE, gap).covers[-1].model_copy(update={"fence": False})
    drawn = kept_outside(covers(THREE, cover), THREE)
    removed = kept_outside(covers(drawn), drawn, THREE)
    for out in (drawn, removed):
        assert out.outside == THREE.outside
        assert int((~map_area(out, Grid.from_layout(out))).sum()) == 11540
