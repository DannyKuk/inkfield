"""Rule 9 against an open map edge: the invisible barrier's line counts like a wall."""

import math
from pathlib import Path

import pytest

from app.fixes.fences import AddBorder, AddFence, add_border, add_fence, openings
from app.layout import Layout
from app.rules.base import run_rule
from app.rules.border import open_edges
from tests.test_border import without
from tests.test_fences import slanted
from tests.test_map_area import sample
from tests.test_rules_geometry import make

pytestmark = pytest.mark.real_stages

FIXTURES = Path(__file__).parent / "fixtures"
FACE = 5.2  # the top edge's line is y = 5, its barrier's face 0.2 m inside
U_TOP = [((5, 5), (5, 25)), ((5, 25), (45, 25)), ((45, 25), (45, 5))]  # a U open at the top
CLOSED = [*U_TOP, ((5, 5), (45, 5))]  # the same U with a wall on the open side
CORNER = [((5, 5), (5, 25)), ((5, 25), (45, 25))]  # open at the top and on the right
MARKERS = dict(a=(10, 15), b=(40, 15), x=(25, 20))


def rect(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def u_top(*covers: list[list[float]], walls=U_TOP) -> Layout:
    return make(size=(50.0, 30.0), walls=walls, covers=[(c, "low") for c in covers], **MARKERS)


def fenced(layout: Layout) -> Layout:
    """Every open edge and closed gap with its approved fence."""
    for edge in open_edges(layout):
        layout = add_border(layout, AddBorder(points=list(edge.points), ring=edge.ring))
    for a, b in openings(layout):
        layout = add_fence(layout, AddFence(a=a, b=b))
    return layout


def planted(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"planted-{name}.layout.json").read_text())


def passages(layout: Layout) -> tuple[int, list]:
    result = run_rule(9, layout)
    return int(result.value), result.location


@pytest.mark.parametrize("clear, count", [(1.5, 1), (1.9, 1), (1.95, 0), (2.0, 0)])
def test_a_long_cover_along_an_open_edge_leaves_a_lane(clear, count):
    cover = rect(17, FACE + clear, 33, FACE + clear + 1)
    for layout in (u_top(cover), u_top(cover, walls=CLOSED), fenced(u_top(cover))):
        assert passages(layout)[0] == count


@pytest.mark.parametrize("length", [1.0, 3.0])
@pytest.mark.parametrize("clear", [1.0, 1.5])
def test_a_crate_near_an_open_edge_can_be_walked_round(length, clear):
    crate = rect(24, FACE + clear, 24 + length, FACE + clear + 1)
    for layout in (u_top(crate), u_top(crate, walls=CLOSED), fenced(u_top(crate))):
        assert passages(layout)[0] == 0


@pytest.mark.parametrize("clear", [1.0, 1.5])
def test_a_crate_in_an_open_corner_is_one_passage_like_in_a_room_corner(clear):
    right = 44.8  # the right edge's line is x = 45
    crate = rect(right - clear - 2, FACE + clear, right - clear, FACE + clear + 2)
    layout = u_top(crate, walls=CORNER)
    count, where = passages(layout)
    assert count == 1
    assert crate[0][0] - 0.5 <= where[0][0] <= right and FACE <= where[0][1] <= crate[2][1]
    room = [*CORNER, ((5, 5), (45, 5)), ((45, 5), (45, 25))]
    assert passages(u_top(crate, walls=room))[0] == 1
    assert passages(fenced(layout))[0] == 1


def test_a_lane_along_the_outline_into_an_open_corner_stays_one_passage():
    layout = u_top(rect(6.4, FACE + 1.2, 7.4, 16.4))  # 1.2 m from the left wall and the edge
    count, where = passages(layout)
    assert (count, where) == (1, [(5.8, 6.4)])
    assert passages(fenced(layout))[0] == 1


def test_a_wall_short_of_an_open_edge_leaves_a_slit_between_the_halves():
    end = FACE + 1.5 + 0.2  # the wall's face 1.5 m from the barrier's
    layout = u_top(walls=[*U_TOP, ((25, 25), (25, end))])
    result = run_rule(9, layout)
    assert result.value == 1 and "1.5 m" in result.explanation
    assert passages(fenced(layout))[0] == 1


def test_without_walls_the_ring_round_the_sheet_is_an_open_edge():
    face = 0.4  # the ring's line is 0.2 m inside the sheet
    layout = make(
        size=(50.0, 30.0),
        covers=[(rect(20, face + 1.2, 30, face + 2.2), "low")],
        a=(5, 15),
        b=(45, 15),
        x=(25, 20),
    )
    result = run_rule(9, layout)
    assert result.value == 1 and "1.2 m" in result.explanation
    assert passages(fenced(layout))[0] == 1


def test_a_closed_gaps_closing_counts_like_an_open_edge():
    (a, b) = ((6.0, 30.5), (8.0, 33.0))  # the 3.2 m gap called outside
    length = math.dist(a, b)
    u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    n = (u[1], -u[0])  # into the room
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)

    def at(s: float, t: float) -> list[float]:
        return [mid[0] + u[0] * s + n[0] * t, mid[1] + u[1] * s + n[1] * t]

    near, far = 0.2 + 1.2, 0.2 + 2.2
    cover = [at(-2.5, near), at(2.5, near), at(2.5, far), at(-2.5, far)]
    data = slanted().model_dump()
    layout = Layout.model_validate({**data, "covers": [{"points": cover, "height": "low"}]})
    result = run_rule(9, layout)
    assert result.value == 1 and "1.2 m" in result.explanation
    assert passages(fenced(layout))[0] == 1


@pytest.mark.parametrize(
    "layout, count",
    [
        (sample("paper"), 1),
        (sample("digital"), 0),
        (planted("no-cover-a"), 0),
        (planted("x-near-b"), 0),
        (without(sample("paper"), [0, 1, 7]), 3),  # #414 case 7
        (without(sample("paper"), list(range(8))), 1),  # #414 case 8b
        (sample("paper").model_copy(update={"outside": []}), 3),  # #414 case 11
    ],
    ids=["paper", "digital", "planted-a", "planted-x", "case-7", "case-8b", "case-11"],
)
def test_fenced_or_not_the_count_is_the_same(layout, count):
    assert passages(layout)[0] == count
    assert passages(fenced(layout))[0] == count


def test_a_fence_on_the_line_is_the_edge_itself():
    layout = sample("paper").model_copy(update={"outside": []})  # case 11, its 86.7 m edge
    assert [round(e.length_m, 1) for e in open_edges(layout)][0] == 86.7
    count, where = passages(fenced(layout))
    assert count == 3
    assert all(math.dist(p, (9.4, 28.9)) > 1.0 for p in where)  # no gap between the two faces
