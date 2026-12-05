"""Rule 9 against an open map edge: the invisible barrier's line counts like a wall."""

import math
import random
from pathlib import Path

import pytest

from app.fixes.fences import AddBorder, AddFence, add_border, add_fence, openings
from app.layout import Layout, Point
from app.rules.base import RuleContext, run_rule
from app.rules.border import open_edges
from app.rules.gaps import build_index, find_gaps, obstacles
from app.rules.passages import _strips, at_bends
from app.rules.rule_passage_width import held
from tests.test_border import without
from tests.test_border_reference import loose
from tests.test_fences import slanted
from tests.test_map_area import sample
from tests.test_rules_geometry import make

pytestmark = pytest.mark.real_stages

FIXTURES = Path(__file__).parent / "fixtures"
FACE = 5.2  # the top edge's line is y = 5, its barrier's face 0.2 m inside
HALF = 0.199  # a fence's half thickness
U_TOP = [((5, 5), (5, 25)), ((5, 25), (45, 25)), ((45, 25), (45, 5))]  # a U open at the top
CLOSED = [*U_TOP, ((5, 5), (45, 5))]  # the same U with a wall on the open side
CORNER = [((5, 5), (5, 25)), ((5, 25), (45, 25))]  # open at the top and on the right
MARKERS = dict(a=(10, 15), b=(40, 15), x=(25, 20))


def rect(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def u_top(*covers: list[list[float]], walls=U_TOP) -> Layout:
    return make(size=(50.0, 30.0), walls=walls, covers=[(c, "low") for c in covers], **MARKERS)


def fenced(layout: Layout) -> Layout:
    """Every closed gap and open edge with its approved fence, in the Openings step's order."""
    for a, b in openings(layout):
        layout = add_fence(layout, AddFence(a=a, b=b))
    for edge in open_edges(layout):
        layout = add_border(layout, AddBorder(points=list(edge.points), ring=edge.ring))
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


def closing_lane(start: float) -> Layout:
    """The slanted outline's 3.2 m gap called outside, with a cover 1.2 m inside its closing that
    runs from `start` to 2.5 m along it, from the gap's middle."""
    (a, b) = ((6.0, 30.5), (8.0, 33.0))
    length = math.dist(a, b)
    u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    n = (u[1], -u[0])  # into the room
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)

    def at(s: float, t: float) -> list[float]:
        return [mid[0] + u[0] * s + n[0] * t, mid[1] + u[1] * s + n[1] * t]

    near, far = 0.2 + 1.2, 0.2 + 2.2
    cover = [at(start, near), at(2.5, near), at(2.5, far), at(start, far)]
    data = slanted().model_dump()
    return Layout.model_validate({**data, "covers": [{"points": cover, "height": "low"}]})


def test_a_closed_gaps_closing_counts_like_an_open_edge():
    layout = closing_lane(-1.0)  # the lane between the cover and the closing is open at its top
    result = run_rule(9, layout)
    assert result.value == 1 and "1.2 m" in result.explanation
    assert passages(fenced(layout))[0] == 1


def test_a_lane_by_a_closing_that_seams_shut_at_both_ends_is_no_passage():
    # a 5 m cover: seams close both ends of the lane between it and the closing, so nobody reaches
    # the lane's floor
    layout = closing_lane(-2.5)
    assert passages(layout) == passages(fenced(layout)) == (0, [])


@pytest.mark.parametrize(
    "layout, count",
    [
        (sample("paper"), 1),
        (sample("digital"), 0),
        (planted("no-cover-a"), 0),
        (planted("x-near-b"), 0),
        (without(sample("paper"), [0, 1, 7]), 3),  # arms of unequal length
        (without(sample("paper"), list(range(8))), 1),  # no outline
        (sample("paper").model_copy(update={"outside": []}), 3),  # the gap's ground kept
    ],
    ids=["paper", "digital", "planted-a", "planted-x", "case-7", "case-8b", "case-11"],
)
def test_fenced_or_not_the_count_is_the_same(layout, count):
    assert passages(layout)[0] == count
    assert passages(fenced(layout))[0] == count


def read(layout: Layout) -> list:
    return obstacles(held(RuleContext(layout)))


@pytest.mark.parametrize(
    "layout",
    [
        sample("paper"),
        sample("paper").model_copy(update={"outside": []}),
        without(sample("paper"), [0, 1, 7]),
        without(sample("paper"), list(range(8))),
    ],
    ids=["paper", "case-11", "case-7", "case-8b"],
)
def test_a_fence_on_its_line_leaves_the_obstacles_as_they_were(layout):
    assert any(c.fence for c in fenced(layout).covers)
    assert read(fenced(layout)) == read(layout)


def test_a_fence_on_the_line_is_the_edge_itself():
    layout = sample("paper").model_copy(update={"outside": []})  # the gap's ground kept
    assert [round(e.length_m, 1) for e in open_edges(layout)][0] == 86.7
    count, where = passages(fenced(layout))
    assert count == 3
    assert all(math.dist(p, (9.4, 28.9)) > 1.0 for p in where)  # no gap between the two faces


def borders_only(layout: Layout) -> Layout:
    for edge in open_edges(layout):
        layout = add_border(layout, AddBorder(points=list(edge.points), ring=edge.ring))
    return layout


@pytest.mark.parametrize("seed, count", [(56, 1), (59, 1), (63, 0), (101, 2)])
def test_a_border_fence_moves_neither_the_grid_nor_the_lines(seed, count):
    layout = loose(seed)  # the fence shifts the map area by a few cells and adds a closing
    for variant in (layout, borders_only(layout), fenced(layout)):
        assert passages(variant)[0] == count
        assert read(variant) == read(layout)  # 63: a 0.26 m piece on a crooked wall's end


KEPT = sample("paper").model_copy(update={"outside": []})  # the gap's ground kept: 3 passages


def moved_end(layout: Layout, to: Point = (8.4, 12.8)) -> Layout:
    """The slanted wall's end at (8.4, 12.4) moved, so the edge's line moves too."""
    data = layout.model_dump()
    for wall in data["walls"]:
        for k in ("a", "b"):
            if math.dist(wall[k], (8.4, 12.4)) < 1e-6:
                wall[k] = to
    return Layout.model_validate(data)


@pytest.mark.parametrize("to", [(8.4, 12.8), (8.5, 12.5), (8.5, 12.0), (8.5, 13.0), (8.3, 12.4)])
def test_a_fence_left_inside_the_barriers_footprint_by_an_edit_changes_nothing(to):
    # the line moves up to 0.1 m; the fence (8.201-8.599) stays inside the 0.4 m footprint
    assert passages(moved_end(KEPT, to))[0] == passages(moved_end(fenced(KEPT), to))[0] == 3


def fence_corner(layout: Layout, at: Point, to: Point) -> Layout:
    data = layout.model_dump()
    for cover in data["covers"]:
        for k, q in enumerate(cover["points"]):
            if cover.get("fence") and math.dist(q, at) < 1e-6:
                cover["points"][k] = to
    return Layout.model_validate(data)


@pytest.mark.parametrize("at, to", [((8.599, 13.95), (8.5, 14.0)), ((8.201, 13.95), (8.0, 14.0))])
def test_a_fence_corner_dragged_inside_the_footprint_changes_nothing(at, to):
    assert passages(fence_corner(fenced(KEPT), at, to))[0] == 3


def nudged(layout: Layout, d: float, toward: Point) -> Layout:
    """Every fence moved `d` m across its length, toward a point on the map."""
    data = layout.model_dump()
    for cover in data["covers"]:
        if not cover.get("fence"):
            continue
        p = cover["points"]
        ux, uy = p[1][0] - p[0][0], p[1][1] - p[0][1]
        length = math.hypot(ux, uy)
        nx, ny = -uy / length, ux / length
        mx, my = sum(q[0] for q in p) / 4, sum(q[1] for q in p) / 4
        if (toward[0] - mx) * nx + (toward[1] - my) * ny < 0:
            nx, ny = -nx, -ny
        cover["points"] = [(q[0] + nx * d, q[1] + ny * d) for q in p]
    return Layout.model_validate(data)


@pytest.mark.parametrize("d", [0.0, 0.001, 0.011, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.6, 0.84])
def test_a_fence_moved_inward_along_the_edge_is_the_barrier_moved_out(d):
    # no lane runs along that edge: its face moving in by d adds no passage either; at 0.84 m the
    # left fence closes off the strip between it and the wall, and nobody reaches the gap in it
    assert passages(nudged(fenced(KEPT), d, (35, 30)))[0] == (2 if d == 0.84 else 3)


def test_a_fence_run_on_past_the_lines_end_adds_no_passage():
    layout = fenced(sample("paper").model_copy(update={"outside": []}))
    data = layout.model_dump()
    for cover in data["covers"]:
        p = cover["points"]
        if (
            cover.get("fence")
            and math.dist(((p[1][0] + p[2][0]) / 2, (p[1][1] + p[2][1]) / 2), (8.4, 13.95)) < 0.3
        ):
            ux, uy = p[1][0] - p[0][0], p[1][1] - p[0][1]
            length = math.hypot(ux, uy)
            for k in (1, 2):
                p[k] = (p[k][0] + ux / length * 0.3, p[k][1] + uy / length * 0.3)
            break
    else:
        raise AssertionError("no fence piece ends at (8.4, 13.95)")
    assert passages(Layout.model_validate(data))[0] == 3


@pytest.mark.parametrize("clear", [1.8, 1.95, 2.1, 2.3, 2.5])
def test_a_fence_past_the_footprint_narrows_a_lane_by_its_own_face(clear):
    layout = fenced(u_top(rect(17, FACE + clear, 33, FACE + clear + 1)))
    for k in range(101):  # past 0.9 m the fence is more than a closed gap off: its own cover
        d = k / 100
        result = run_rule(9, nudged(layout, d, (25, 20)))
        real = round(FACE + clear - max(FACE, 5.0 + HALF + d), 1)  # to the fence's face
        assert result.value == (1 if real < 2.0 else 0), (d, result.explanation)
        assert result.passed or f"only {real:.1f} m" in result.explanation


def test_a_fence_dragged_inward_is_measured_as_drawn():
    layout = fenced(u_top(rect(17, FACE + 2.15, 33, FACE + 3.15)))  # 2.15 m: wide enough
    data = layout.model_dump()
    for cover in data["covers"]:
        if cover.get("fence"):
            cover["points"] = [(x, y + 0.24) for x, y in cover["points"]]
    count, where = passages(Layout.model_validate(data))
    assert count == 1 and where == [(17.0, 6.4)]  # 1.91 m from the fence's face


@pytest.mark.parametrize("d, count", [(0.0, 0), (0.001, 0), (0.002, 0), (0.01, 1), (0.02, 1)])
def test_a_fence_a_few_mm_out_is_on_its_line_and_1_cm_out_narrows_the_lane(d, count):
    layout = fenced(u_top(rect(17, FACE + 1.95, 33, FACE + 2.95)))  # 1.95 m: just wide enough
    assert passages(nudged(layout, d, (25, 20)))[0] == count


@pytest.mark.parametrize("x", [8.65, 8.7, 8.8, 9.0, 9.5])
def test_a_fence_corner_dragged_into_a_wedge_is_the_barriers_face(x):
    # the 1.2-1.7 m gap from the slanted wall's bend at (10.5, 28.9) stays a bend's gap
    count, where = passages(fence_corner(fenced(KEPT), (8.599, 13.95), (x, 14.0)))
    assert count == 3 and all(math.dist(p, (9.5, 28.9)) > 1.0 for p in where)


LOOSE_END = (7.12959434028655, 8.2688993772603)  # loose(56): the slanted wall's top end
OTHER_END = (8.628081473250111, 8.293923594625701)  # the end of the wall across the channel


def moved_wall_end(layout: Layout, at: Point, to: Point) -> Layout:
    data = layout.model_dump()
    for wall in data["walls"]:
        for k in ("a", "b"):
            if math.dist(wall[k], at) < 1e-6:
                wall[k] = to
    return Layout.model_validate(data)


@pytest.mark.parametrize(
    "at, to, count",
    [
        (LOOSE_END, (7.0, 8.0), 2),
        (LOOSE_END, (6.5, 8.0), 2),
        (LOOSE_END, (7.0, 9.0), 3),
        (LOOSE_END, (6.5, 9.0), 3),
        (OTHER_END, (6.5, 8.0), 2),  # the old fence runs on in line past the slanted wall's end
    ],
)
def test_a_fence_an_edit_leaves_off_its_line_counts_each_slit_once(at, to, count):
    # the old fence now stands 0.13-0.6 m off the moved line (or with no line left under it),
    # its end in the channel's mouth: each slit beside it is one passage
    assert passages(moved_wall_end(loose(56), at, to))[0] == 1
    for layout in (borders_only(loose(56)), fenced(loose(56))):
        found, where = passages(moved_wall_end(layout, at, to))
        assert found == count
        assert all(math.dist(p, q) > 0.5 for i, p in enumerate(where) for q in where[i + 1 :])


@pytest.mark.parametrize("d", [0.02, 0.05, 0.1])
def test_fences_moved_inward_keep_the_channels_mouth_between_two_bends(d):
    for layout in (borders_only(loose(56)), fenced(loose(56))):
        assert passages(nudged(layout, d, (25, 15)))[0] == 1


@pytest.mark.parametrize("y0, y1", [(10.101, 10.499), (10.501, 10.899)])
def test_a_gap_to_a_walls_face_behind_its_fence_is_no_gap(y0, y1):
    # the wall's face at y 10.2 lies under the fence (10.1-10.5) or behind it (10.5-10.9, a
    # closed gap away); posts touching the two gaps to the fence's face plug them, so the next
    # ones run to the wall's face behind the fence
    post = (y1 + 11.3) / 2
    posts = [((x, post - 0.05), (x, post + 0.05)) for x in (8.23, 11.77)]
    layout = make(
        size=(20.0, 20.0),
        walls=[((0, 10), (20, 10)), ((8, 11.5), (12, 11.5)), *posts],
        a=(2, 15),
        b=(18, 15),
        x=(10, 18),
    )
    data = layout.model_dump()
    data["covers"] = [{"points": rect(5, y0, 15, y1), "height": "low", "fence": True}]
    layout = Layout.model_validate(data)
    index = build_index(obstacles(layout))
    gaps = find_gaps(RuleContext(layout), 2.0, index)
    assert all(min(g.a[1], g.b[1]) > y1 - 0.05 for g in gaps if 8 <= g.middle[0] <= 12)


@pytest.mark.parametrize("fence", [None, rect(5, 9.821, 10, 10.219)], ids=["none", "2cm-out"])
def test_a_fences_end_a_few_cm_off_its_wall_makes_no_corner(fence):
    # a gap from a shallow bend at (9.8, 11.2) to the wall's face, beside the fence's end, is a
    # bend's gap with the fence as without it
    bent = [((0, 10), (20, 10)), ((7, 11.5), (9.8, 11.2)), ((9.8, 11.2), (12.6, 11.5))]
    layout = make(size=(20.0, 20.0), walls=bent, a=(2, 15), b=(18, 15), x=(10, 18))
    if fence is not None:
        data = layout.model_dump()
        data["covers"] = [{"points": fence, "height": "low", "fence": True}]
        layout = Layout.model_validate(data)
    index = build_index(obstacles(layout))
    gaps = find_gaps(RuleContext(layout), 2.0, index)
    gap = next(g for g in gaps if 9.7 < g.middle[0] < 9.9)
    assert at_bends(index, gap)


@pytest.mark.parametrize("fence", [None, rect(5, 9.801, 10.5, 10.199)], ids=["none", "on-past-end"])
def test_a_fence_run_on_past_a_walls_free_end_hides_that_end(fence):
    # the wall ends at x 10, the fence 0.5 m further: a gap from the bend at (10, 11.2) down to
    # the wall's top is a bend's gap, as against a wall drawn on to 10.5
    walls = [((0, 10), (10.5 if fence is None else 10, 10))]
    bent = [((7, 11.5), (10, 11.2)), ((10, 11.2), (13, 11.5))]
    layout = make(size=(20.0, 20.0), walls=[*walls, *bent], a=(2, 15), b=(18, 15), x=(10, 18))
    if fence is not None:
        data = layout.model_dump()
        data["covers"] = [{"points": fence, "height": "low", "fence": True}]
        layout = Layout.model_validate(data)
    index = build_index(obstacles(layout))
    gaps = find_gaps(RuleContext(layout), 2.0, index)
    gap = next(g for g in gaps if 9.9 < g.middle[0] < 10.1)
    assert at_bends(index, gap)


def test_a_slightly_turned_fence_ending_at_its_walls_end_reads_its_own_face():
    # the wall turns 0.5 degrees off the fence; the fence's end faces cut the wall's ends at a
    # slant, so its face is read off them, not on them
    layout = make(size=(20.0, 20.0), walls=[((0, 10), (10, 10.087))], a=(2, 15), b=(18, 15))
    data = layout.model_dump()
    data["covers"] = [{"points": rect(0, 10.1, 10, 10.498), "height": "low", "fence": True}]
    (wall,) = [o for o in obstacles(Layout.model_validate(data)) if o.polygon is None]
    assert len(wall.edges) == 2  # the wall and one line for the fence
    assert all(abs(y - (10.498 - 0.2)) < 0.005 for y in wall.edges[1][1::2])


@pytest.mark.parametrize("d, count", [(0.85, 3), (0.86, 4), (0.95, 4)])
def test_a_fence_more_than_a_closed_gap_off_its_wall_is_a_cover_of_its_own(d, count):
    # from 0.85 m in, each fence stands 0.451 m or more off the barrier's face: a slit rule 9
    # doesn't call closed, so it reads as behind any cover; two fences' ends come under 0.5 m
    # from the wall ends beside them, so the strips behind those fences are nobody's floor
    layout = nudged(fenced(KEPT), d, (35, 30))
    data = layout.model_dump()
    for cover in data["covers"]:
        cover.pop("fence", None)
    assert passages(layout) == passages(Layout.model_validate(data))
    assert passages(layout)[0] == count


def with_cover(layout: Layout, seed: int) -> Layout:
    """A 6 m x 1 m cover 1.2-2.1 m inside a random open edge's segment longer than 7 m."""
    rng = random.Random(seed)
    segs = [s for e in open_edges(layout) for s in e.segments if math.dist(*s) > 7]
    p, q = rng.choice(segs)
    length = math.dist(p, q)
    u = ((q[0] - p[0]) / length, (q[1] - p[1]) / length)
    n = (-u[1], u[0])
    mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
    if (25 - mid[0]) * n[0] + (15 - mid[1]) * n[1] < 0:
        n = (-n[0], -n[1])
    d = 0.2 + rng.uniform(1.0, 1.9)
    s0 = rng.uniform(0, length - 6)
    a = (p[0] + u[0] * s0 + n[0] * d, p[1] + u[1] * s0 + n[1] * d)
    b = (a[0] + u[0] * 6, a[1] + u[1] * 6)
    pts = [a, b, (b[0] + n[0], b[1] + n[1]), (a[0] + n[0], a[1] + n[1])]
    data = layout.model_dump()
    data["covers"] = [*data["covers"], {"points": pts, "height": "low"}]
    return Layout.model_validate(data)


@pytest.mark.parametrize(
    "seed, cover, d, count",
    [
        (269, True, 0.6, 2),  # a lane beside the merged shape is cut where its face hides
        (174, False, 0.6, 1),  # two gaps from a fence's end are one door
        (143, False, 0.6, 1),  # the closed gap behind a fence is no floor
    ],
)
def test_border_fences_moved_far_in_read_as_one_shape_with_the_barrier(seed, cover, d, count):
    layout = with_cover(loose(seed), seed) if cover else loose(seed)
    assert passages(nudged(borders_only(layout), d, (25, 15)))[0] == count


def test_fence_covers_touching_at_a_corner_leave_no_gap():
    # 0.95 m in, two border pieces meet exactly at (15.601, 5.815) and a hair apart at another
    # corner; the one passage is a 0.55 m slit behind a fence elsewhere
    count, where = passages(nudged(borders_only(loose(224)), 0.95, (25, 15)))
    assert (count, where) == (1, [(26.3, 5.5)])  # 26.25 shows half up


@pytest.mark.parametrize("d", [0.45, 0.5, 0.6])
def test_a_short_fence_a_closed_gap_off_the_edge_leaves_one_lane(d):
    # an 8 m fence in the middle of the 16 m lane, its back 0.05-0.2 m off the barrier's face
    layout = u_top(rect(17, FACE + 1.8, 33, FACE + 2.8))
    data = layout.model_dump()
    fence = rect(21, 5 - HALF + d, 29, 5 + HALF + d)
    data["covers"] = [*data["covers"], {"points": fence, "height": "low", "fence": True}]
    result = run_rule(9, Layout.model_validate(data))
    real = round(FACE + 1.8 - (5 + HALF + d), 1)
    assert result.value == 1 and f"only {real:.1f} m" in result.explanation


def fence_moved(layout: Layout, a: Point, b: Point, d: float, toward: Point) -> Layout:
    """The one fence along a-b moved `d` m across its length, toward a point on the map."""
    data = layout.model_dump()
    (cover,) = [
        c
        for c in data["covers"]
        if c.get("fence")
        and all(min(math.dist(m, a), math.dist(m, b)) < 0.05 for m in fence_ends(c["points"]))
    ]
    p = cover["points"]
    ux, uy = p[1][0] - p[0][0], p[1][1] - p[0][1]
    length = math.hypot(ux, uy)
    nx, ny = -uy / length, ux / length
    mx, my = sum(q[0] for q in p) / 4, sum(q[1] for q in p) / 4
    if (toward[0] - mx) * nx + (toward[1] - my) * ny < 0:
        nx, ny = -nx, -ny
    cover["points"] = [(q[0] + nx * d, q[1] + ny * d) for q in p]
    return Layout.model_validate(data)


def fence_ends(p: list) -> list[Point]:
    return [
        ((p[0][0] + p[3][0]) / 2, (p[0][1] + p[3][1]) / 2),
        ((p[1][0] + p[2][0]) / 2, (p[1][1] + p[2][1]) / 2),
    ]


@pytest.mark.parametrize("d", [0.1, 0.2, 0.3])
def test_two_barrier_lines_from_one_end_and_the_fence_beside_both_are_one_shape(d):
    # loose(236): a closing to (17.991, 6.309) and an edge to (18.078, 6.551), both from
    # (20.505, 5.673), 0.26 m apart at their far ends; the edge's fence moved in lies beside both
    layout = fenced(loose(236))
    assert passages(loose(236)) == passages(layout) == (2, [(32.8, 6.7), (17.5, 7.3)])
    moved = fence_moved(layout, (20.505, 5.673), (18.078, 6.551), d, (25, 15))
    assert passages(moved)[0] == 2


@pytest.mark.parametrize("d", [0.1, 0.2, 0.3])
def test_a_fence_beside_a_long_line_and_a_short_one_leaves_far_lanes_as_they_were(d):
    # loose(408): the slanted line (14.31, 6.01)-(16.88, 6.36) runs beside the 11 m top line;
    # one shape with it, its fence's face cuts no lane 8 m away
    moved = fence_moved(fenced(loose(408)), (14.31, 6.01), (16.88, 6.36), d, (25, 15))
    assert passages(loose(408))[0] == passages(moved)[0] == 0


def as_covers(layout: Layout) -> Layout:
    """The layout with every approved fence a plain cover, read on the fence-free lines."""
    data = layout.model_dump()
    for cover in data["covers"]:
        cover.pop("fence", None)
    return Layout.model_validate(data)


GAP_TOP = [*U_TOP, ((5, 5), (24, 5)), ((27, 5), (45, 5))]  # the top open over 3 m only
LANE_WALL = ((10, 6.5), (40, 6.5))  # 1.1 m from the top's face: a 30 m lane


@pytest.mark.parametrize("d", [0.7, 0.75, 0.8])
def test_a_fence_closing_a_lane_leaves_the_rest_of_the_lane(d):
    # the 3 m edge's fence moved in to a closed gap off the lane's wall: two lanes, as with any
    # cover there, not none
    layout = nudged(fenced(u_top(walls=[*GAP_TOP, LANE_WALL])), d, (25, 20))
    plain = passages(as_covers(layout))
    assert plain[0] == 2 and passages(layout) == plain


def test_a_short_fence_on_a_wall_shuts_its_own_stretch_of_a_lane_only():
    layout = u_top(walls=[*CLOSED, LANE_WALL])
    data = layout.model_dump()
    fence = rect(37.5, 5.2, 38.5, 5.95)  # on the top wall's face, 0.35 m short of the lane's wall
    data["covers"] = [{"points": fence, "height": "low", "fence": True}]
    fenced_layout = Layout.model_validate(data)
    plain = passages(as_covers(fenced_layout))
    assert plain[0] >= 1 and passages(fenced_layout) == plain


def test_a_gap_from_a_fences_corner_beside_a_lane_is_the_lanes():
    # loose(272) with its cover, every fence 0.6 m in: the 1.8 m gap from a fence's corner to the
    # cover's corner opens onto the lane under the cover, as it does with the fences as covers;
    # the fence's 0.23 m end is no door's jamb
    layout = nudged(fenced(with_cover(loose(272), 272)), 0.6, (25, 15))
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == 5


@pytest.mark.parametrize("d", [0.1, 0.3])
def test_a_lanes_mouth_beside_a_fences_face_reads_as_beside_a_wall(d):
    # loose(279) with its cover: border fences moved in read as a wall drawn at their face does,
    # the 1.3 m mouth at (13.5, 6.3) one with the lane along the cover (as plain covers: two)
    layout = nudged(borders_only(with_cover(loose(279), 279)), d, (25, 15))
    assert passages(layout) == (1, [(6.9, 6.9)])


def test_a_cluster_of_floor_in_one_row_reads_without_error():
    # loose(158), border fences 0.9 m in: the cells a cluster of gaps cuts off lie in one row
    layout = nudged(borders_only(loose(158)), 0.9, (25, 15))
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == 4


def test_a_fence_far_along_a_wall_leaves_a_short_door_short():
    # a 1.5 m wall 1.1 m off the top wall, a fence on the top wall 20 m away: walking round the
    # short wall stays easy, with the fence as without it
    layout = u_top(walls=[*CLOSED, ((10, 6.5), (11.5, 6.5))])
    data = layout.model_dump()
    data["covers"] = [{"points": rect(30, 5.2, 31, 5.6), "height": "low", "fence": True}]
    fenced_layout = Layout.model_validate(data)
    assert passages(fenced_layout) == passages(as_covers(fenced_layout)) == passages(layout)
    index = build_index(obstacles(fenced_layout))
    floors = [s for s in _strips(index, 2.0, 0.5) if s.width < 1.2]
    assert floors and all(10 - 0.01 <= s.s0 and s.s1 <= 11.5 + 0.01 for s in floors)


def test_two_gaps_from_one_fence_corner_are_one_door_as_a_covers():
    # loose(56), the wall end across the channel snapped to (9.0, 8.0): the old fence's corner
    # opens 0.95 m onto the wall below and 1.1 m onto the bend, one door as with a plain cover
    for layout in (borders_only(loose(56)), fenced(loose(56))):
        moved = moved_wall_end(layout, OTHER_END, (9.0, 8.0))
        assert passages(moved) == passages(as_covers(moved))
        assert passages(moved)[0] == 2


def at_gap_top(x0: float, y0: float, x1: float, y1: float, d: float) -> Layout:
    """A low cover by the 3 m edge's fence (x 24-27), the fence moved `d` m in."""
    return nudged(fenced(u_top(rect(x0, y0, x1, y1), walls=GAP_TOP)), d, (25, 20))


@pytest.mark.parametrize(
    "x0, x1, d, count",
    [
        (28, 31, 0.65, 1),  # a gap from the fence's corner is no door: one lane under the cover
        (20, 23, 0.65, 2),
        (23, 24, 0.55, 1),  # the 0.9 m slit under the crate, beside the fence's end
        (23, 24, 0.6, 1),
        (27, 28, 0.55, 1),
        (27, 28, 0.6, 1),
        (27, 28, 0.65, 0),  # the fence's end 0.25 m from its wall's end: the pocket is a nook
    ],
)
def test_a_cover_beside_a_fences_end_reads_as_beside_a_plain_cover(x0, x1, d, count):
    # the fence ends square at its own ends: nothing of it reaches past them
    layout = at_gap_top(x0, 6.1, x1, 7.1, d)
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == count


@pytest.mark.parametrize("x0", [26.8, 23.2])
@pytest.mark.parametrize("d", [0.55, 0.6, 0.65])
def test_a_crate_over_a_fences_end_leaves_a_nook(x0, d):
    # the 0.2 m gap behind the fence and the 0.3 m one over it are closed: the 0.8 m under the
    # crate is a nook at either end, as with the fence and its closed gap one plain cover
    layout = at_gap_top(x0, 6.1, x0 + 1, 7.1, d)
    data = as_covers(layout).model_dump()
    (fence,) = [c for c in data["covers"] if max(p[1] for p in c["points"]) < 6]
    fence["points"] = rect(24, 5.2, 27, max(p[1] for p in fence["points"]))
    assert passages(layout) == passages(Layout.model_validate(data)) == (0, [])


@pytest.mark.parametrize("y0", [6.499, 6.799])
def test_floor_between_a_fences_face_and_a_crate_is_beside_a_wall(y0):
    # the fence is the wall's: the floor over it is no cluster between covers to walk round
    layout = at_gap_top(26, y0, 27, y0 + 1, 0.6)
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == 2


@pytest.mark.parametrize("d", [0.45, 0.6, 0.75])
def test_a_gap_from_a_fences_end_in_line_is_no_door(d):
    # the 1.5 m gap from the fence's corner runs within 15 degrees of it: a cover's corner, so the
    # slit under the crate stays a passage of its own
    layout = at_gap_top(21.5, 5.299 + d, 22.5, 6.299 + d, d)
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == 2


def test_a_gap_beside_a_fences_end_is_not_plugged_past_it():
    # loose(84), border fences 0.6 m in, a crate just past a fence's end at y 8.55: the narrowest
    # gap from the next barrier line to the crate, 0.16 m past that end, is no gap through the
    # fence, so the slit beside the crate reads as the nook it is, as with a plain cover
    layout = nudged(borders_only(loose(84)), 0.6, (25, 15))
    data = layout.model_dump()
    data["covers"].append({"points": rect(6.9, 8.6, 7.9, 9.6), "height": "low"})
    layout = Layout.model_validate(data)
    assert passages(layout) == passages(as_covers(layout)) == (1, [(26.9, 6.9)])


def test_a_gap_past_a_fences_end_is_not_cut_by_it():
    # loose(30), border fences 0.6 m in, a 0.5 m crate by a fence's end: the gaps on either side
    # of the crate run past the fence's end, not through it; both count, as with a plain cover
    layout = nudged(borders_only(loose(30)), 0.6, (25, 15))
    data = layout.model_dump()
    data["covers"].append({"points": rect(21.6, 6.86, 22.1, 7.36), "height": "low"})
    layout = Layout.model_validate(data)
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == 3


@pytest.mark.parametrize(
    "seed, x0, y0, count",
    [
        (108, 7.7267, 6.6062, 1),  # gaps to the slanted wall, a short fence's end and the top fence
        (196, 26.4457, 7.7605, 3),  # a gap from the next wall's start passes just outside a fence
    ],
)
def test_gaps_round_a_crate_by_a_fences_end_group_as_with_a_plain_cover(seed, x0, y0, count):
    # border fences 0.6 m in, a 0.5 m crate by a fence's end: the lanes read the fence by its
    # outline too, square ends and all, as the gaps do, so the crate's gaps make one short door
    layout = nudged(borders_only(loose(seed)), 0.6, (25, 15))
    data = layout.model_dump()
    data["covers"].append({"points": rect(x0, y0, x0 + 0.5, y0 + 0.5), "height": "low"})
    layout = Layout.model_validate(data)
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == count


def test_a_strip_from_a_fences_end_is_cut_by_its_walls_run():
    # loose(137), border fences 0.1 m in, a 0.5 m crate: the 1 m between two fences' square ends
    # is crossed by a barrier's run, as with plain covers, so it carries no lane on to the crate
    layout = nudged(borders_only(loose(137)), 0.1, (25, 15))
    data = layout.model_dump()
    data["covers"].append({"points": rect(27.874, 6.774, 28.374, 7.274), "height": "low"})
    layout = Layout.model_validate(data)
    assert passages(layout) == passages(as_covers(layout)) == (2, [(6.3, 5.6), (27.9, 6.1)])


def test_a_seam_between_a_walls_end_and_its_fence_is_shut():
    # loose(91), border fences 0.9 m in, a 0.5 m crate: a fence merged in line past the slanted
    # wall's end leaves a 0.28 m notch at the end; shut as a seam, as with a plain cover, so the
    # 0.5 m slit beside it leads nowhere and the lane along the top keeps its marker
    layout = nudged(borders_only(loose(91)), 0.9, (25, 15))
    data = layout.model_dump()
    data["covers"].append({"points": rect(6.4674, 7.5564, 6.9674, 8.0564), "height": "low"})
    layout = Layout.model_validate(data)
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == 4


def test_a_fences_long_face_joins_no_lanes_its_centre_line_leaves_apart():
    # loose(1250) with its cover, border fences 0.7 m in: only a fence's square ends are read
    # from its outline, so the lane beside the cover and the short floor under it stay two
    layout = nudged(borders_only(with_cover(loose(1250), 1250)), 0.7, (25, 15))
    assert passages(layout) == passages(as_covers(layout)) == (2, [(6.9, 14.0), (8.9, 9.1)])


NOTCH_CRATES = [
    [(7.482, 7.359), (10.482, 7.359), (10.482, 8.359), (7.482, 8.359)],
    [
        (9.931077978976932, 6.606641930721601),
        (9.938789827483209, 6.106701406866397),
        (10.438730351338414, 6.114413255372674),
        (10.431018502832137, 6.614353779227878),
    ],
]


@pytest.mark.parametrize("crate, count", [(NOTCH_CRATES[0], 3), (NOTCH_CRATES[1], 2)])
def test_a_gap_along_a_fences_end_face_is_no_passage(crate, count):
    # loose(28), border fences 0.6 m in: the 0.6 m gap from a wall's end to the far corner of the
    # fence ending against the slanted wall runs along the fence's end face; on the fence's side
    # there is floor only round its corner, so nothing is passed through, as with a plain cover
    layout = nudged(borders_only(loose(28)), 0.6, (25, 15))
    data = layout.model_dump()
    data["covers"].append({"points": crate, "height": "low"})
    layout = Layout.model_validate(data)
    assert passages(layout) == passages(as_covers(layout))
    assert passages(layout)[0] == count and (9.3, 6.8) not in passages(layout)[1]


def with_crate(layout: Layout, crate: list) -> Layout:
    data = layout.model_dump()
    data["covers"].append({"points": crate, "height": "low"})
    return Layout.model_validate(data)


def test_a_gap_through_a_crate_is_no_passage():
    # loose(75), border fences 0.3 m in and read as plain covers, a 3 x 1 m crate: the 1.4 m gap
    # at (8.7, 7.5) runs through the crate, with floor only past its two ends
    crate = [
        (8.37995406636044, 9.009182318866548),
        (8.394825447406507, 6.00921917875536),
        (9.394813160776904, 6.014176305770715),
        (9.379941779730837, 9.014139445881904),
    ]
    layout = as_covers(with_crate(nudged(borders_only(loose(75)), 0.3, (25, 15)), crate))
    count, where = passages(layout)
    assert count == 3 and (8.7, 7.5) not in where


def test_a_slit_into_a_nook_by_a_fences_end_is_no_passage():
    # loose(169), border fences 0.6 m in, a 3 x 1 m crate: the 0.5 m slit at (6.4, 7.6) leads into
    # a pocket 0.4 m deep that seams close; the fence's end is no lane, so it is a nook
    x0, x1, y0, y1 = 6.688288070026822, 7.688288070026822, 6.054797113140303, 9.054797113140303
    crate = [(x0, y1), (x0, y0), (x1, y0), (x1, y1)]
    layout = with_crate(nudged(borders_only(loose(169)), 0.6, (25, 15)), crate)
    assert passages(layout) == passages(as_covers(layout)) == (0, [])


def test_a_gap_along_a_plain_covers_face_is_no_passage():
    # loose(12), border fences 0.9 m in and read as plain covers: the 0.9 m gap at (15.2, 6.1)
    # runs down a cover's face; on the cover's side there is floor only past the gap's ends
    layout = as_covers(nudged(borders_only(loose(12)), 0.9, (25, 15)))
    assert (15.2, 6.1) not in passages(layout)[1]


def test_a_row_at_a_bend_keeps_the_door_into_a_walled_triangle():
    # loose(184), border fences 0.1 m in and read as plain covers, a 1 m crate: two side-by-side
    # gaps into a walled triangle are one row; the bends test must see both, or the door is lost
    layout = as_covers(nudged(borders_only(loose(184)), 0.1, (25, 15)))
    data = layout.model_dump()
    crate = [
        (9.568316581344309, 6.625771955384264),
        (9.568316581344309, 5.625771955384264),
        (10.568316581344309, 5.625771955384264),
        (10.568316581344309, 6.625771955384264),
    ]
    data["covers"].append({"points": crate, "height": "low"})
    count, where = passages(Layout.model_validate(data))
    assert count == 2 and any(math.dist(p, (8.2, 7.1)) <= 0.3 for p in where)


GUARD_CASES = [
    # two doors 1.4 m apart whose gaps fan out from one end (a V): no row
    (51, 0.3, [(9.4455, 6.4069), (9.9455, 6.4069), (9.9455, 6.9069), (9.4455, 6.9069)], 2),
    # two gaps between the same two obstacles at both ends: no row, the door at (27.8, 5.9) stays
    (250, 0.1, [(27.7596, 6.1607), (28.2596, 6.1607), (28.2596, 6.6607), (27.7596, 6.6607)], 5),
]


@pytest.mark.parametrize("seed, d, crate, count", GUARD_CASES)
@pytest.mark.parametrize("plain", [False, True])
def test_side_by_side_guards_keep_separate_doors(seed, d, crate, count, plain):
    # every reading (fenced, plain covers, both wall readings) gives this count
    layout = nudged(borders_only(loose(seed)), d, (25, 15))
    data = layout.model_dump()
    data["covers"].append({"points": crate, "height": "low"})
    layout = Layout.model_validate(data)
    assert passages(as_covers(layout) if plain else layout)[0] == count
