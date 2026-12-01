"""One definition of the map area: rules and bots cut the walk grid the same way."""

from itertools import combinations
from pathlib import Path

import numpy as np
import pytest
from scipy.ndimage import label

from app.bots import Arena
from app.layout import Layout
from app.reader.outside import (
    MAP,
    OUTSIDE,
    apply_outside_answers,
    find_clashes,
    find_outside_questions,
)
from app.rules import map_area as map_area_module
from app.rules.base import RuleContext, check
from app.rules.config import load_config
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule
from app.rules.map_area import (
    Point,
    _box,
    _closings,
    _crossing,
    _grown,
    _wall_ends,
    _Walls,
    box_line,
    cut_off_ground,
    map_area,
)
from app.rules.paths import distance_field
from tests.test_rules_exposure import HALL, SCREENS
from tests.test_rules_geometry import make
from tests.test_rules_objective import (
    BIG,
    CORRIDOR,
    ONE_DOOR_ROOM,
    SPLIT_ONE_DOOR,
    TUNNEL,
    TWO_DOORS,
    TWO_DOORS_MAP,
)

# A 30 x 20 m room on a 40 x 30 m sheet; the top wall has a 4 m gap
ROOM = [
    ((5.0, 5.0), (18.0, 5.0)),
    ((22.0, 5.0), (35.0, 5.0)),
    ((35.0, 5.0), (35.0, 25.0)),
    ((35.0, 25.0), (5.0, 25.0)),
    ((5.0, 25.0), (5.0, 5.0)),
]
GAP_ROOM = dict(size=(40.0, 30.0), walls=ROOM, a=(10.0, 15.0), b=(30.0, 15.0), x=(20.0, 15.0))
OUTSIDE_THE_GAP = (20.0, 2.0)


def reach(grid: Grid, point, start=GAP_ROOM["a"]):
    return np.isfinite(distance_field(grid, start)[grid.cell_of(point)])


def test_an_outline_gap_leaks_on_the_plain_grid_but_not_on_the_map():
    layout = make(**GAP_ROOM)
    ctx = RuleContext(layout)
    assert reach(ctx.grid, OUTSIDE_THE_GAP)  # the margin of size_m joins through the gap
    assert not reach(ctx.map_grid, OUTSIDE_THE_GAP)
    assert not reach(Arena(layout).grid, OUTSIDE_THE_GAP)


def test_rules_and_bots_get_the_same_walkable_area():
    layout = make(**GAP_ROOM)
    rules, bots = RuleContext(layout).map_grid, Arena(layout).grid
    assert np.array_equal(rules.blocked, bots.blocked)
    leaked = distance_field(RuleContext(layout).grid, GAP_ROOM["a"])
    inside = distance_field(rules, GAP_ROOM["a"])
    assert np.isfinite(inside).sum() < np.isfinite(leaked).sum()
    assert np.array_equal(np.isfinite(inside), np.isfinite(distance_field(bots, GAP_ROOM["a"])))


def test_the_map_is_the_box_round_walls_and_markers():
    layout = make(size=(40.0, 30.0), walls=ROOM[:1], a=(2.0, 28.0), b=(30.0, 15.0), x=(20.0, 15.0))
    grid = Grid.from_layout(layout)
    area = map_area(layout, grid)
    assert area[grid.cell_of((2.0, 28.0))] and area[grid.cell_of((30.0, 15.0))]  # markers count
    assert not area[grid.cell_of((1.0, 28.0))] and not area[grid.cell_of((2.0, 4.0))]
    assert not area[grid.cell_of((38.0, 15.0))]


def test_no_walls_means_the_whole_sheet():
    layout = make(size=(40.0, 30.0))
    assert map_area(layout, Grid.from_layout(layout)).all()


def test_clearing_round_a_marker_never_reopens_ground_off_the_map():
    # spawn A is 1.25 m from the left wall (the box edge): its 3-cell clearing reaches past it
    layout = make(**dict(GAP_ROOM, a=(6.25, 15.25)))
    arena = Arena(layout)
    outside = ~map_area(layout, Grid.from_layout(layout))
    assert outside[30, 8] and outside[30, 9] and not outside[30, 10]
    assert arena.blocked[outside].all()
    assert not arena.blocked[arena.spawn["A"]]
    start = layout.markers.spawn_a
    assert not reach(arena.grid, (0.5, 15.25), start)
    assert not reach(arena.grid, (4.25, 15.25), start)


# --- the drawn outline ---

FIXTURES = Path(__file__).parent / "fixtures"

# A 40 x 31 m outline whose bottom wall slants; a 3.2 m gap at the bottom-left corner
SLANTED = dict(
    size=(50.0, 40.0),
    walls=[
        ((5.0, 5.0), (45.0, 5.0)),
        ((45.0, 5.0), (45.0, 36.0)),
        ((45.0, 36.0), (8.0, 33.0)),
        ((6.0, 30.5), (5.0, 5.0)),
    ],
    a=(10.0, 20.0),
    b=(40.0, 10.0),
    x=(25.0, 20.0),
)
UNDER_THE_SLANT = (12.0, 35.0)

# No outline: spawn A's room and X's room, each with a 3 m door, open ground between them
TWO_ROOMS = dict(
    size=(60.0, 30.0),
    walls=[
        ((5.0, 5.0), (20.0, 5.0)),
        ((20.0, 5.0), (20.0, 11.0)),
        ((20.0, 14.0), (20.0, 20.0)),
        ((20.0, 20.0), (5.0, 20.0)),
        ((5.0, 20.0), (5.0, 5.0)),
        ((40.0, 5.0), (55.0, 5.0)),
        ((40.0, 5.0), (40.0, 11.0)),
        ((40.0, 14.0), (40.0, 20.0)),
        ((40.0, 20.0), (55.0, 20.0)),
        ((55.0, 20.0), (55.0, 5.0)),
    ],
    a=(12.0, 12.0),
    b=(47.0, 8.0),
    x=(48.0, 12.0),
)


def sample(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}-sketch.layout.json").read_text())


def box_of(layout: Layout) -> tuple[Grid, np.ndarray]:
    grid = Grid.from_layout(layout)
    return grid, _box(layout, grid)


def without_walls(layout: Layout, walls: list[int]) -> Layout:
    return layout.model_copy(
        update={"walls": [w for i, w in enumerate(layout.walls) if i not in walls]}
    )


def plain_line(layout: Layout) -> tuple[float, float, float, float]:
    """The bounding box of walls and markers, as before the box could move out."""
    m = layout.markers
    pts = [p for w in layout.walls for p in (w.a, w.b)] + [m.spawn_a, m.spawn_b, m.objective]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def joined_on_the_map(layout: Layout) -> list[bool]:
    """A-B, A-X, B-X: whether a walk on the map joins them (covers count)."""
    grid = Grid.from_layout(layout)
    on_map = grid.with_blocked(~map_area(layout, grid))
    m = layout.markers
    a, b, x = (np.isfinite(distance_field(on_map, p)) for p in (m.spawn_a, m.spawn_b, m.objective))
    cell = on_map.nearest_walkable
    return [bool(a[cell(m.spawn_b)]), bool(a[cell(m.objective)]), bool(b[cell(m.objective)])]


NO_OUTLINE = [4, 5, 6, 7, 8, 9, 10]  # the digital sample's outline: B left in the corner of an L


def test_growing_lets_a_spawn_out_of_the_corner_the_box_pens():
    layout = without_walls(sample("digital"), NO_OUTLINE)
    x0, _, _, _ = plain_line(layout)
    # B (52.9, 10.5) faces the open top and right, A (13, 34.7) the bottom: 4.2 m past each, so
    # B walks out round both ends of the L and the pen check has nothing left to move
    assert box_line(layout) == pytest.approx((x0, 10.5 - 4.2, 52.9 + 4.2, 34.7 + 4.2))
    assert joined_on_the_map(layout) == [True, True, True]


def test_the_box_lets_out_the_smaller_side_of_a_wall_across_it():
    wall = [((20.0, 5.0), (20.0, 25.0))]  # its ends set the box's top and bottom
    layout = make(size=(40.0, 30.0), walls=wall, a=(10.0, 15.0), b=(30.0, 15.0), x=(14.0, 15.0))
    # A and B grow the left and right 4.2 m; then A's side, a cell smaller than B's; the top
    # first of equals: two cells (the wall ends on a cell line), then 2 m
    assert box_line(layout) == pytest.approx((10.0 - 4.2, 5.0 - 3.0, 30.0 + 4.2, 25.0))
    assert joined_on_the_map(layout) == [True, True, True]
    assert joined_on_the_map(layout) == [True, True, True]


@pytest.mark.parametrize(
    "name, walls",
    [
        ("digital", []),
        ("paper", []),
        ("digital", [4, 5]),
        ("paper", [0, 1, 7]),
        ("paper", [3, 4]),
        ("paper", [5, 6, 7]),
    ],
)
def test_the_box_that_pens_no_marker_stays_as_it_was(name, walls):
    layout = without_walls(sample(name), walls)
    assert box_line(layout) == plain_line(layout)


def test_the_box_leaves_a_spawn_sealed_in_a_room():
    room = [
        ((5.0, 5.0), (15.0, 5.0)),
        ((15.0, 5.0), (15.0, 15.0)),
        ((15.0, 15.0), (5.0, 15.0)),
        ((5.0, 15.0), (5.0, 5.0)),
        ((25.0, 25.0), (30.0, 25.0)),
    ]
    layout = make(size=(40.0, 30.0), walls=room, a=(10.0, 10.0), b=(30.0, 20.0), x=(20.0, 20.0))
    x0, y0, x1, y1 = plain_line(layout)
    assert box_line(layout) == pytest.approx((x0, y0, x1 + 4.2, y1))  # B grows the right alone


def test_the_box_leaves_markers_a_wall_across_the_sheet_parts():
    layout = make(
        size=(40.0, 30.0),
        walls=[((20.0, 0.0), (20.0, 30.0))],
        a=(10.0, 15.0),
        b=(30.0, 15.0),
        x=(25.0, 10.0),
    )
    x0, y0, x1, y1 = plain_line(layout)
    assert box_line(layout) == pytest.approx((x0 - 4.2, y0, x1 + 4.2, y1))  # A and B grow only


def test_the_box_lets_x_out_of_the_corner_too():
    layout = without_walls(sample("digital"), NO_OUTLINE)
    m = layout.markers
    layout = layout.model_copy(
        update={"markers": m.model_copy(update={"spawn_b": m.objective, "objective": m.spawn_b})}
    )
    assert box_line(layout) != plain_line(layout)
    assert joined_on_the_map(layout) == [True, True, True]


def test_the_box_leaves_a_corner_no_marker_stands_in():
    corner = [((30.0, 5.0), (30.0, 12.0)), ((30.0, 12.0), (36.0, 12.0))]
    layout = make(size=(40.0, 30.0), walls=corner, a=(5.0, 25.0), b=(25.0, 25.0), x=(15.0, 20.0))
    x0, y0, x1, y1 = plain_line(layout)
    assert box_line(layout) == pytest.approx((x0 - 4.2, y0, x1, y1 + 4.2))  # A and B grow only


def test_the_box_leaves_a_longer_way_round():
    walls = [((20.0, 5.0), (20.0, 20.0)), ((5.0, 28.0), (35.0, 28.0))]  # round the bottom end
    layout = make(size=(40.0, 30.0), walls=walls, a=(10.0, 25.0), b=(30.0, 25.0), x=(15.0, 10.0))
    assert box_line(layout) == plain_line(layout)
    assert joined_on_the_map(layout) == [True, True, True]


def test_the_box_lets_out_a_marker_on_its_corner():
    # B at the box's corner, on a cell line: its own cell is on the map, its neighbours were not;
    # the sheet ends 1.2 m short of the grown bottom, so nothing grows
    layout = make(
        size=(40.0, 28.0),
        walls=[((20.0, 5.0), (20.0, 20.0))],
        a=(10.0, 25.0),
        b=(30.0, 25.0),
        x=(15.0, 10.0),
    )
    assert box_line(layout) == pytest.approx((10.0, 5.0, 30.0, 27.5))  # the bottom: less ground
    assert joined_on_the_map(layout) == [True, True, True]


def test_a_crate_past_the_box_edge_can_still_pen_a_marker():
    # accepted limit: the box sees walls and markers only, so it stays put when a cover moves
    layout = without_walls(sample("digital"), NO_OUTLINE)
    # past the grown top (6.3) and right (57.1); the box grows for walls and markers only
    crate = {"points": [(44.0, 5.0), (47.0, 5.0), (47.0, 10.5), (44.0, 10.5)], "height": "full"}
    crate = type(layout.covers[0]).model_validate(crate)
    crates = [
        crate,
        crate.model_copy(
            update={"points": [(52.0, 18.0), (58.0, 18.0), (58.0, 19.5), (52.0, 19.5)]}
        ),
    ]
    boxed = layout.model_copy(update={"covers": [*layout.covers, *crates]})
    assert box_line(boxed) == box_line(layout)
    assert joined_on_the_map(boxed) == [False, True, False]  # the box edge shuts B in
    sheet, m = Grid.from_layout(boxed), boxed.markers
    assert np.isfinite(distance_field(sheet, m.spawn_b)[sheet.cell_of(m.spawn_a)])  # round x 58


def test_the_box_lets_a_spawn_out_of_a_pocket_its_one_side_cannot_free():
    # a C opening right: its arms set the box's top, bottom and right; moving the right alone
    # opens nothing until B's ground reaches the top and bottom past the arms' ends
    c = [((30.0, 10.0), (40.0, 10.0)), ((30.0, 10.0), (30.0, 30.0)), ((30.0, 30.0), (40.0, 30.0))]
    layout = make(size=(60.0, 40.0), walls=c, a=(10.0, 20.0), b=(35.0, 20.0), x=(15.0, 20.0))
    assert box_line(layout) == pytest.approx((10.0 - 4.2, 7.0, 43.5, 30.0))  # A grows the left
    assert joined_on_the_map(layout) == [True, True, True]


def test_the_box_side_on_the_sheets_edge_stays_and_another_moves():
    corner = [((32.0, 0.0), (32.0, 12.0)), ((32.0, 12.0), (39.0, 12.0))]
    layout = make(size=(40.0, 30.0), walls=corner, a=(5.0, 25.0), b=(36.0, 5.0), x=(15.0, 20.0))
    x0, y0, x1, y1 = plain_line(layout)
    assert box_line(layout) == pytest.approx((x0, y0, 40.0 + 2.0, y1))  # past the sheet: all of it
    assert joined_on_the_map(layout) == [True, True, True]


def test_the_box_moves_one_side_for_a_spawn_outside_the_outline():
    paper = sample("paper")
    layout = paper.model_copy(
        update={"markers": paper.markers.model_copy(update={"spawn_b": (64.7, 18.7)})}
    )
    x0, y0, x1, y1 = plain_line(layout)
    # B's open right grows 4.2 m; the top alone frees B
    assert box_line(layout) == pytest.approx((x0, y0 - 2.5, x1 + 4.2, y1))
    grid = Grid.from_layout(layout)
    assert not map_area(layout, grid)[grid.cell_of(layout.outside[0])]  # still called outside


# --- growing the box round markers that face open ground ---

LOW_WALL = [((15.0, 30.0), (25.0, 30.0))]  # one wall; it sets the box's bottom


def test_a_side_a_marker_faces_over_open_ground_grows_to_4_2_m_from_it():
    layout = make(size=(40.0, 40.0), walls=LOW_WALL, a=(10.0, 20.0), b=(30.0, 20.0), x=(20.0, 10.0))
    # A, X and B are on the left, top and right; every marker is 10 m from the bottom: it stays
    assert box_line(layout) == pytest.approx((10.0 - 4.2, 10.0 - 4.2, 30.0 + 4.2, 30.0))


def test_a_grown_side_clears_the_outermost_wall_by_2_4_m():
    layout = make(size=(40.0, 40.0), walls=LOW_WALL, a=(12.0, 28.0), b=(30.0, 20.0), x=(20.0, 10.0))
    # A wants the bottom at 32.2, past the wall's end; 30 + 2.4 leaves 2 m between wall and fence
    assert box_line(layout) == pytest.approx((12.0 - 4.2, 10.0 - 4.2, 30.0 + 4.2, 30.0 + 2.4))


@pytest.mark.parametrize(
    "layout",
    [
        sample("digital"),
        sample("paper"),
        sample("digital").model_copy(  # A 4 m above the box's bottom, behind the bottom wall
            update={
                "markers": sample("digital").markers.model_copy(update={"spawn_a": (13.0, 36.0)})
            }
        ),
        make(  # A 1 m inside a closed room
            size=(40.0, 30.0),
            walls=[((5.0, 5.0), (35.0, 5.0)), ((35.0, 5.0), (35.0, 25.0))]
            + [((35.0, 25.0), (5.0, 25.0)), ((5.0, 25.0), (5.0, 5.0))],
            a=(6.0, 15.0),
            b=(34.0, 15.0),
            x=(20.0, 6.0),
        ),
        make(**dict(SLANTED, x=(9.0, 31.5))),  # X in the gap's mouth: the closing is in the way
        make(  # the room's left wall in pieces, a 0.3 m gap at the joint in line with A
            size=(40.0, 30.0),
            walls=[((5.0, 5.0), (35.0, 5.0)), ((35.0, 5.0), (35.0, 25.0))]
            + [
                ((35.0, 25.0), (5.0, 25.0)),
                ((5.0, 25.0), (5.0, 15.15)),
                ((5.0, 14.85), (5.0, 5.0)),
            ],
            a=(7.0, 15.0),
            b=(30.0, 20.0),
            x=(20.0, 10.0),
        ),
    ],
    ids=["digital", "paper", "digital-a-near-bottom", "closed-room", "x-in-a-gap", "joint-gap"],
)
def test_a_closed_outline_never_moves(layout):
    assert box_line(layout) == plain_line(layout)


def test_a_wall_in_pieces_with_a_gap_at_the_joint_grows_as_drawn_whole():
    # a U open at the top; its left wall in two pieces 0.3 m apart, A 2 m inside, in line with them
    right = [((5.0, 35.0), (45.0, 35.0)), ((45.0, 35.0), (45.0, 5.0))]
    pieces = [((5.0, 12.0), (5.0, 24.85)), ((5.0, 25.15), (5.0, 35.0)), *right]
    whole = [((5.0, 12.0), (5.0, 35.0)), *right]
    kw = dict(size=(60.0, 45.0), a=(7.0, 25.0), b=(40.0, 25.0), x=(25.0, 20.0))
    cut, drawn = make(walls=pieces, **kw), make(walls=whole, **kw)
    assert box_line(cut) == box_line(drawn) == plain_line(drawn)
    assert [(r.passed, r.value) for r in check(cut)] == [(r.passed, r.value) for r in check(drawn)]


@pytest.mark.parametrize("side", [5.8, 6.3, 7.1, 8.8, 9.3])
def test_a_marker_exactly_4_2_m_from_a_side_never_grows_it(side):
    # A 4.2 m right of a wall end that sets the left side, give or take float noise
    walls = [((side, 2.0), (side, 4.0)), ((20.0, 5.0), (20.0, 12.0))]
    a = (round(side + 4.2, 1), 15.0)
    layout = make(size=(40.0, 30.0), walls=walls, a=a, b=(30.0, 20.0), x=(25.0, 15.0))
    assert box_line(layout)[0] == side


def test_a_marker_a_rounding_error_under_4_2_m_from_a_side_never_grows_it():
    # 31.1 + 4.2 lands a bit past 35.3: without the tolerance the right grew to 37.7
    walls = [((35.3, 2.0), (35.3, 4.0))]
    layout = make(size=(60.0, 40.0), walls=walls, a=(10.0, 15.0), b=(31.1, 20.0), x=(25.0, 15.0))
    assert box_line(layout)[2] == 35.3


def test_a_wall_along_the_line_to_a_side_blocks_it_and_one_beyond_it_does_not():
    # walls (0, 0)-(0, 2) and (0, 5)-(0, 7), both on the line x = 0
    a, b = np.array([[0.0, 0.0], [0.0, 5.0]]), np.array([[0.0, 2.0], [0.0, 7.0]])
    assert _crossing((0.0, 1.0), (0.0, 4.0), a, b).tolist() == [True, False]
    assert _crossing((0.0, 1.0), (0.0, 1.0), a, b).tolist() == [True, False]  # a marker on it


@pytest.mark.parametrize("a_x, left", [(4.3, 4.3), (4.5, 4.5 - 4.2)])
def test_a_side_grown_past_the_fences_line_on_the_sheet_grows_none(a_x, left):
    # the fence's line keeps 0.2 m inside the sheet: A at 4.3 wants the left at 0.1, so nothing
    # grows; at 4.5 the left reaches 0.3 and grows
    walls = [((20.0, 5.0), (20.0, 12.0))]
    layout = make(size=(40.0, 30.0), walls=walls, a=(a_x, 20.0), b=(30.0, 20.0), x=(25.0, 15.0))
    assert box_line(layout)[0] == pytest.approx(left)


def test_the_sheet_stopping_one_side_short_grows_none():
    # X 3 m from the sheet's top wants the bottom at 13.2 on a 12 m sheet; A's left would fit
    layout = make(
        size=(100.0, 12.0),
        walls=[((30.0, 4.0), (30.0, 8.0)), ((70.0, 4.0), (70.0, 8.0))],
        a=(8.0, 6.0),
        b=(92.0, 6.0),
        x=(50.0, 9.0),
    )
    assert box_line(layout) == plain_line(layout)


def test_no_walls_grows_nothing_and_the_map_is_the_sheet():
    layout = make(size=(40.0, 30.0), walls=[], a=(10.0, 15.0), b=(30.0, 15.0), x=(20.0, 15.0))
    m = layout.markers
    line = np.array(plain_line(layout))
    markers = (m.spawn_a, m.spawn_b, m.objective)
    assert np.array_equal(_grown(line, (), markers, layout.size_m, 4.0), line)
    assert map_area(layout, Grid.from_layout(layout)).all()


def test_a_spawn_moved_above_the_paper_samples_open_top_left_grows_the_map():
    # a fix round's move: A above the box's top, in the open top-left edge
    paper = sample("paper")
    moved = paper.model_copy(
        update={"markers": paper.markers.model_copy(update={"spawn_a": (18.1, 10.1)})}
    )
    x0, _, x1, y1 = plain_line(moved)
    assert box_line(moved) == pytest.approx((x0, 10.1 - 4.2, x1, y1))
    (spawns,) = [r for r in check(moved) if r.id == 1]
    assert spawns.threshold == pytest.approx(58.9, abs=0.05)  # 58.1 before the box grew


def answered(layout: Layout) -> Layout:
    """The layout once the user called every region they were asked about outside the map."""
    questions = find_outside_questions(layout)
    return apply_outside_answers(layout, questions, ["outside"] * len(questions))


def test_a_gap_in_the_outline_does_not_let_the_outside_in():
    layout = answered(make(**SLANTED))
    grid, box = box_of(layout)
    assert reach(grid.with_blocked(~box), UNDER_THE_SLANT, SLANTED["a"])  # the box leaks
    assert not map_area(layout, grid)[grid.cell_of(UNDER_THE_SLANT)]
    rules, bots = RuleContext(layout).map_grid, Arena(layout).grid
    assert np.array_equal(rules.blocked, bots.blocked)
    assert not reach(rules, UNDER_THE_SLANT, SLANTED["a"])
    assert not reach(bots, UNDER_THE_SLANT, SLANTED["a"])
    assert reach(rules, SLANTED["x"], SLANTED["a"])


def test_paper_sample_ground_outside_the_outline_is_off_the_map():
    paper = sample("paper")
    grid, box = box_of(paper)
    start = paper.markers.spawn_a
    before = np.isfinite(distance_field(grid.with_blocked(~box), start))
    rules = np.isfinite(distance_field(RuleContext(paper).map_grid, start))
    bots = np.isfinite(distance_field(Arena(paper).grid, start))
    assert before.sum() == 6826 and rules.sum() == 6244
    assert np.array_equal(rules, bots)
    lost = before & ~rules
    assert lost.sum() == 582
    assert not (lost & map_area(paper, grid)).any()
    rows, cols = np.nonzero(lost)
    xs, ys = (cols + 0.5) * grid.cell_m, (rows + 0.5) * grid.cell_m
    # a strip left of the slanted left wall and a wedge under the slanted bottom wall
    assert ((xs < 12.5) | (ys > 46.0)).all()


def test_the_gap_size_comes_from_config():
    paper = sample("paper")
    cfg = load_config()
    cfg["map_area"]["max_gap_m"] = 2.0  # the paper sample's gap is 2.9 m
    grid = RuleContext(paper, cfg).map_grid
    assert np.isfinite(distance_field(grid, paper.markers.spawn_a)).sum() == 6826


@pytest.mark.parametrize(
    "kw",
    [
        GAP_ROOM,
        ONE_DOOR_ROOM,
        SPLIT_ONE_DOOR,
        TUNNEL,
        dict(walls=TWO_DOORS, **TWO_DOORS_MAP),
        dict(walls=CORRIDOR, **BIG),
        dict(walls=SCREENS, **HALL),
        TWO_ROOMS,
    ],
    ids=[
        "gap-room",
        "one-door-room",
        "split",
        "tunnel",
        "two-doors",
        "corridor",
        "screens",
        "rooms",
    ],
)
def test_without_a_full_outline_every_marker_walks_where_the_box_lets_it(kw):
    # only ground nobody can reach may go (the tunnel's walled-in corners at the sheet's edge)
    layout = make(**kw)
    grid, box = box_of(layout)
    on_map = grid.with_blocked(~map_area(layout, grid))
    m = layout.markers
    for start in (m.spawn_a, m.spawn_b, m.objective):
        before = np.isfinite(distance_field(grid.with_blocked(~box), start))
        assert np.array_equal(before, np.isfinite(distance_field(on_map, start)))


def test_ground_that_joins_two_markers_stays_on_the_map():
    # the closed doors cut the ground between the rooms off, but it is A's only way to X
    layout = make(**TWO_ROOMS)
    assert reach(RuleContext(layout).map_grid, TWO_ROOMS["x"], TWO_ROOMS["a"])


def test_a_dead_end_goes_while_the_way_through_stays():
    slanted_room = [
        ((5.0, 5.0), (20.0, 5.0)),
        ((5.0, 5.0), (8.0, 20.0)),
        ((8.0, 20.0), (20.0, 20.0)),
    ]
    walls = slanted_room + TWO_ROOMS["walls"][1:3] + TWO_ROOMS["walls"][5:]
    layout = make(**dict(TWO_ROOMS, walls=walls))
    grid = Grid.from_layout(layout)
    area = map_area(layout, grid)
    assert not area[grid.cell_of((5.75, 12.5))]  # left of the slanted wall, no marker
    assert area[grid.cell_of((30.0, 12.0))]
    assert reach(RuleContext(layout).map_grid, TWO_ROOMS["x"], TWO_ROOMS["a"])


# --- ground the user drew in is never outside ---

# A building with a full outline and a 3 m door east; a yard beyond it, open to the map's edge
BUILDING = [
    ((5.0, 5.0), (35.0, 5.0)),
    ((35.0, 5.0), (35.0, 13.0)),
    ((35.0, 16.0), (35.0, 25.0)),
    ((35.0, 25.0), (5.0, 25.0)),
    ((5.0, 25.0), (5.0, 5.0)),
]
YARD = [((35.0, 5.0), (45.0, 5.0)), ((35.0, 25.0), (45.0, 25.0))]
# The same building with two 3 m doors into an east yard: a flank route
FLANK = [
    ((5.0, 5.0), (45.0, 5.0)),
    ((45.0, 5.0), (45.0, 15.0)),
    ((45.0, 18.0), (45.0, 22.0)),
    ((45.0, 25.0), (45.0, 35.0)),
    ((45.0, 35.0), (5.0, 35.0)),
    ((5.0, 35.0), (5.0, 5.0)),
    ((45.0, 10.0), (55.0, 10.0)),
    ((45.0, 30.0), (55.0, 30.0)),
]
# An outline with its bottom wall not read, and a marker-free corner room with a 3 m door
U_OUTLINE = [((5.0, 5.0), (45.0, 5.0)), ((45.0, 5.0), (45.0, 35.0)), ((5.0, 35.0), (5.0, 5.0))]
CORNER_ROOM = [
    ((5.0, 25.0), (9.0, 25.0)),
    ((12.0, 25.0), (15.0, 25.0)),
    ((15.0, 25.0), (15.0, 35.0)),
]
# No outline: a divider with a 3 m door, every marker left of it, a free wall right of it
DIVIDER = [((20.0, 0.0), (20.0, 18.5)), ((20.0, 21.5), (20.0, 40.0)), ((30.0, 10.0), (30.0, 30.0))]
# An L-shaped outline with a 3 m gap in the leg at its inner corner
L_OUTLINE = [
    ((5.0, 5.0), (45.0, 5.0)),
    ((45.0, 5.0), (45.0, 20.0)),
    ((45.0, 20.0), (25.0, 20.0)),
    ((25.0, 20.0), (25.0, 32.0)),
    ((25.0, 35.0), (25.0, 45.0)),
    ((25.0, 45.0), (5.0, 45.0)),
    ((5.0, 45.0), (5.0, 5.0)),
]


def walked(layout: Layout, on: np.ndarray) -> np.ndarray:
    """Cells some marker walks to on the `on` cells."""
    grid = Grid.from_layout(layout)
    cells = np.zeros(grid.shape, bool)
    m = layout.markers
    for start in (m.spawn_a, m.spawn_b, m.objective):
        cells |= np.isfinite(distance_field(grid.with_blocked(~on), start))
    return cells


def lost_cells(layout: Layout) -> np.ndarray:
    """Cells some marker walks to in the box but not on the map."""
    grid, box = box_of(layout)
    return walked(layout, box) & ~walked(layout, map_area(layout, grid))


def assert_asked_is_lost(layout: Layout) -> np.ndarray:
    """What the questions tint and count is exactly what markers lose on "outside"; the loss."""
    grid, box = box_of(layout)
    cuts = cut_off_ground(layout, grid)
    asked = np.zeros(grid.shape, bool)
    for cut in cuts:
        assert label(cut.region, structure=np.ones((3, 3)))[1] == 1  # one tinted polygon
        asked |= cut.region
    gone = lost_cells(answered(layout))
    assert np.array_equal(gone, asked & walked(layout, box))
    assert sum(c.walked_m2 for c in cuts) == gone.sum() * grid.cell_m**2
    return gone


def lost(layout: Layout) -> int:
    return int(lost_cells(layout).sum())


@pytest.fixture(params=[False, True], ids=["drawn", "reversed"])
def way(request):
    """Each table row as drawn, and with every stroke drawn the other way round."""
    return (lambda walls: [(b, a) for a, b in walls]) if request.param else list


@pytest.mark.parametrize(
    "kw",
    [
        dict(size=(50.0, 30.0), walls=BUILDING + YARD, a=(10.0, 10.0), b=(30.0, 20.0)),
        dict(size=(60.0, 40.0), walls=FLANK, a=(10.0, 20.0), b=(40.0, 10.0)),
        dict(size=(50.0, 40.0), walls=U_OUTLINE + CORNER_ROOM, a=(25.0, 15.0), b=(40.0, 15.0)),
        dict(size=(40.0, 40.0), walls=DIVIDER, a=(2.0, 20.0), b=(10.0, 30.0), x=(12.0, 10.0)),
    ],
    ids=["yard", "flank", "corner-room", "divider"],
)
def test_ground_behind_a_door_with_walls_drawn_round_it_stays(kw, way):
    layout = make(**{"x": (20.0, 15.0), **kw, "walls": way(kw["walls"])})
    assert _closings(layout, load_config()["map_area"]["max_gap_m"])  # its door is closed
    assert lost(answered(layout)) == 0


def test_a_missing_quadrant_of_an_l_outline_goes():
    layout = make(
        size=(50.0, 50.0), walls=L_OUTLINE, a=(10.0, 10.0), b=(40.0, 10.0), x=(15.0, 40.0)
    )
    assert lost(layout) == 0  # not without the user's answer
    layout = answered(layout)
    grid = Grid.from_layout(layout)
    assert not map_area(layout, grid)[grid.cell_of((35.0, 35.0))]
    assert lost(layout) == 1911


def test_a_cover_outside_the_outline_keeps_that_ground():
    crate = ([[14.0, 34.0], [16.0, 34.0], [16.0, 35.0], [14.0, 35.0]], "low")
    layout = make(**SLANTED, covers=[crate])
    grid = Grid.from_layout(layout)
    assert map_area(layout, grid)[grid.cell_of(UNDER_THE_SLANT)]
    assert lost(answered(layout)) == 0
    assert reach(RuleContext(layout).map_grid, UNDER_THE_SLANT, SLANTED["a"])


def test_a_marker_drawn_on_the_outline_stands_where_the_rules_stand_it():
    # X on the slanted bottom wall: the rules stand it on the inside, so the outside still goes
    on_wall = (20.0, 33.0 + 12.0 * 3.0 / 37.0)
    for x in (on_wall, (on_wall[0], on_wall[1] - 0.5)):
        layout = answered(make(**dict(SLANTED, x=x)))
        ctx = RuleContext(layout)
        assert ctx.on_map[ctx.grid.nearest_walkable(x)]
        assert not ctx.on_map[ctx.grid.cell_of((20.0, 35.5))]


def test_rules_and_bots_share_a_custom_gap_size():
    cfg = load_config()
    cfg["map_area"]["max_gap_m"] = 2.0  # SLANTED's gap is 3.2 m: no longer closed
    layout = answered(make(**SLANTED))
    rules, bots = RuleContext(layout, cfg).map_grid, Arena(layout, cfg).grid
    assert np.array_equal(rules.blocked, bots.blocked)
    assert reach(rules, UNDER_THE_SLANT, SLANTED["a"])
    assert not np.array_equal(bots.blocked, Arena(layout).grid.blocked)


# --- rooms against the outline, strokes in short pieces ---


def on_slant(x: float) -> tuple[float, float]:
    """The point of SLANTED's bottom wall at x."""
    return x, 33.0 + (x - 8.0) * 3.0 / 37.0


SLANTED_LOST = 221  # cells under the slant that spawn A walks to through the gap in the box


def test_slanted_outline_loses_the_ground_under_it_once_the_user_says_outside():
    assert lost(make(**SLANTED)) == 0
    assert lost(answered(make(**SLANTED))) == SLANTED_LOST


def test_a_gap_between_short_pieces_still_closes():
    # the reader splits strokes into short pieces: 2.5 m pieces end on both sides of the gap
    left = [((5.0, 5.0), (5.9, 28.0)), ((5.9, 28.0), (6.0, 30.5))]
    bottom = [((45.0, 36.0), on_slant(10.5)), (on_slant(10.5), (8.0, 33.0))]
    layout = answered(make(**dict(SLANTED, walls=SLANTED["walls"][:2] + bottom + left)))
    assert lost(layout) == SLANTED_LOST


@pytest.mark.parametrize("degrees", [0.0, 10.0, 20.0, -10.0, -20.0])
def test_a_gap_between_end_pieces_side_by_side_still_closes(degrees):
    # both sides end in a 2 m piece turning into the map, splayed apart (+) or converging (-)
    def piece(start, turn):
        angle = np.radians(turn)
        return start, (start[0] + 2.0 * np.cos(angle), start[1] + 2.0 * np.sin(angle))

    left = [((5.0, 5.0), (6.0, 30.5)), piece((6.0, 30.5), -degrees / 2)]
    bottom = [((45.0, 36.0), (8.0, 33.0)), piece((8.0, 33.0), degrees / 2)]
    layout = answered(make(**dict(SLANTED, walls=SLANTED["walls"][:2] + bottom + left)))
    grid = Grid.from_layout(layout)
    assert not map_area(layout, grid)[grid.cell_of(UNDER_THE_SLANT)]
    assert SLANTED_LOST <= lost(layout) <= SLANTED_LOST + 10  # and the mouth between the pieces


def test_a_door_between_short_pieces_is_closed_across_not_back_along_its_wall():
    wall = [((0.0, 10.0), (10.0, 10.0)), ((10.0, 10.0), (13.0, 10.0))]
    wall += [((16.0, 10.0), (18.0, 10.0)), ((18.0, 10.0), (30.0, 10.0))]
    layout = make(size=(30.0, 20.0), walls=wall, a=(5.0, 5.0), b=(25.0, 5.0), x=(15.0, 5.0))
    closings = {(tuple(map(float, a)), tuple(map(float, b))) for a, b in _closings(layout, 4.0)}
    assert closings == {((13.0, 10.0), (16.0, 10.0)), ((16.0, 10.0), (13.0, 10.0))}


def test_a_closed_shape_outside_the_outline_is_drawing_and_keeps_its_ground():
    legend = [((1, 36), (5, 36)), ((5, 36), (5, 38)), ((5, 38), (1, 38)), ((1, 38), (1, 36))]
    layout = make(**dict(SLANTED, walls=SLANTED["walls"] + legend))
    assert lost(answered(layout)) == 0


# Two closed wings east of the building, on either side of the flank yard
WINGS = [((55, 5), (55, 10)), ((45, 5), (55, 5)), ((55, 30), (55, 35)), ((45, 35), (55, 35))]
# The same building with a 3 m door from each wing into it
WING_DOORS = [
    *[w for w in FLANK if w not in (((45.0, 5.0), (45.0, 15.0)), ((45.0, 25.0), (45.0, 35.0)))],
    ((45.0, 5.0), (45.0, 6.0)),
    ((45.0, 9.0), (45.0, 15.0)),
    ((45.0, 25.0), (45.0, 31.0)),
    ((45.0, 34.0), (45.0, 35.0)),
]


@pytest.mark.parametrize("walls", [FLANK + WINGS, WING_DOORS + WINGS], ids=["wings", "wing-doors"])
def test_a_yard_between_two_wings_stays(walls, way):
    layout = make(
        size=(60.0, 40.0), walls=way(walls), a=(10.0, 20.0), b=(40.0, 10.0), x=(25.0, 20.0)
    )
    grid = Grid.from_layout(layout)
    assert map_area(layout, grid)[grid.cell_of((50.0, 20.0))]
    assert lost(answered(layout)) == 0


def test_an_annex_on_the_outlines_outer_face_stays():
    # a room built outside the slanted bottom wall, its 3 m door facing away from the map
    (x0, t0), (x1, t1) = on_slant(25), on_slant(35)
    annex = [((x0, t0), (x0, t0 + 6)), ((x1, t1), (x1, t1 + 6))]
    annex += [((x0, t0 + 6), (28.5, t0 + 6)), ((31.5, t0 + 6), (x1, t1 + 6))]
    layout = make(**dict(SLANTED, size=(50.0, 50.0), walls=SLANTED["walls"] + annex))
    grid = Grid.from_layout(layout)
    assert map_area(layout, grid)[grid.cell_of((30.0, t0 + 3))]
    assert lost(answered(layout)) == 0


# --- loosely drawn outlines ---


def pieces(a, b, n: int) -> list:
    """The wall a-b as n pieces end to end, the way the reader hands over a long stroke."""
    at = lambda t: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)  # noqa: E731
    return [(at(i / n), at((i + 1) / n)) for i in range(n)]


def in_pieces(walls: list, most: float = 2.5) -> list:
    """Each wall as pieces of at most `most` metres."""
    count = lambda a, b: max(1, int(np.ceil(np.hypot(b[0] - a[0], b[1] - a[1]) / most)))  # noqa: E731
    return [piece for a, b in walls for piece in pieces(a, b, count(a, b))]


def doubled(apart: float, n: int = 1) -> list:
    """SLANTED with its bottom wall drawn a second time, `apart` m further out (+) or in (-)."""
    return SLANTED["walls"] + pieces((45.0, 36.0 + apart), (8.0, 33.0 + apart), n)


def shifted(x0: float, x1: float, out: float) -> tuple:
    """SLANTED's bottom wall between x0 and x1, drawn again `out` m further out."""
    (a, b), (c, d) = on_slant(x0), on_slant(x1)
    return (a, b + out), (c, d + out)


def overshot(by: float, own_piece: bool = False) -> list:
    """SLANTED with its right wall drawn `by` m past the bottom corner."""
    top, right, *rest = SLANTED["walls"]
    if own_piece:
        return [top, right, ((45.0, 36.0), (45.0, 36.0 + by)), *rest]
    return [top, ((45.0, 5.0), (45.0, 36.0 + by)), *rest]


def drawn(out: float = 0.0) -> list:
    """SLANTED's outline as a polygon, its bottom wall `out` m further out (+) or in (-)."""
    return [(5.0, 5.0), (45.0, 5.0), (45.0, 36.0 + out), (8.0, 33.0 + out), (6.0, 30.5)]


def outside_of(grid: Grid, polygon: list) -> np.ndarray:
    """Cells whose centre is outside the polygon."""
    xs, ys = grid.centres[..., 0], grid.centres[..., 1]
    inside = np.zeros(grid.shape, bool)
    for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if y0 != y1:
            inside ^= ((y0 > ys) != (y1 > ys)) & (xs < x0 + (x1 - x0) * (ys - y0) / (y1 - y0))
    return ~inside


@pytest.mark.parametrize(
    "walls, outline, expected",
    [
        (doubled(0.8), drawn(), 255),
        (doubled(1.6), drawn(), 394),
        (doubled(2.5), drawn(), 481),
        (SLANTED["walls"] + [shifted(12.0, 40.0, 2.5)], drawn(), 506),
        (doubled(1.6, 15), drawn(), 394),
        (doubled(-0.8), drawn(-0.8), 223),
        (doubled(-2.5), drawn(-2.5), 461),
        (overshot(2.0), drawn(), 533),
        (overshot(2.5), drawn(), 612),
        (overshot(3.0), drawn(), 691),
        (overshot(3.0, own_piece=True), drawn(), 691),
    ],
    ids=[
        "doubled-0.8-out",
        "doubled-1.6-out",
        "doubled-2.5-out",
        "doubled-2.5-out-shorter",
        "doubled-1.6-out-pieces",
        "doubled-0.8-in",
        "doubled-2.5-in",
        "overshoot-2",
        "overshoot-2.5",
        "overshoot-3",
        "overshoot-3-own-piece",
    ],
)
def test_a_loosely_drawn_outline_still_loses_the_ground_outside_it(walls, outline, expected, way):
    layout = make(**dict(SLANTED, walls=way(walls)))
    assert lost(layout) == 0
    assert len(find_outside_questions(layout)) == 1
    gone = assert_asked_is_lost(layout)
    assert gone.sum() == expected
    assert not (gone & ~outside_of(Grid.from_layout(layout), outline)).any()


PORCH = [((35.0, 5.0), (38.0, 5.0)), ((35.0, 25.0), (38.0, 25.0))]


@pytest.mark.parametrize(
    "walls",
    [
        SLANTED["walls"],
        BUILDING + PORCH,
        BUILDING + PORCH + [((38.0, 5.0), (38.0, 12.0)), ((38.0, 18.0), (38.0, 25.0))],
    ],
    ids=["slanted", "porch-3", "porch-3-fenced"],
)
def test_what_is_asked_about_is_what_goes(walls, way):
    # a 3 m porch in front of a door reads as the corners drawn past: it is asked about
    building = dict(size=(50.0, 30.0), a=(10.0, 10.0), b=(30.0, 20.0), x=(20.0, 15.0))
    layout = make(**dict(SLANTED if walls is SLANTED["walls"] else building, walls=way(walls)))
    assert assert_asked_is_lost(layout).any()


def cross(centre: Point, arm: float, turn: float) -> list:
    """A + (turn 0) or X (turn 45) shaped cover drawn as two walls with arms of `arm` m."""
    (x, y), c, s = centre, np.cos(np.radians(turn)) * arm, np.sin(np.radians(turn)) * arm
    return [((x - c, y - s), (x + c, y + s)), ((x + s, y - c), (x - s, y + c))]


@pytest.mark.parametrize("arm", [1.0, 2.0, 3.0])
@pytest.mark.parametrize("turn", [0.0, 45.0], ids=["plus", "x"])
@pytest.mark.parametrize(
    "centre, size, asked",
    [((25.0, 43.0), (50.0, 50.0), []), ((52.0, 20.0), (60.0, 40.0), [SLANTED_LOST / 4])],
    ids=["walked", "not-walked"],
)
def test_a_cross_shaped_cover_out_in_the_open_is_drawing(centre, size, asked, turn, arm, way):
    # walked: under the slant, so that ground stays; not walked: east of the outline, it stays
    # too, and only the ground under the slant is asked about, as without the cover
    layout = make(
        **dict(SLANTED, size=size, walls=way(SLANTED["walls"] + cross(centre, arm, turn)))
    )
    grid = Grid.from_layout(layout)
    assert [q.area_m2 for q in find_outside_questions(layout)] == asked
    assert lost(answered(layout)) == sum(asked) * 4
    assert map_area(answered(layout), grid)[grid.cell_of((centre[0] + 0.75, centre[1] + 0.25))]


def shed(deep: float) -> list:
    """A closed 4 m wide shed `deep` m out from SLANTED's bottom wall."""
    (x0, t0), (x1, t1) = on_slant(20), on_slant(24)
    return [
        ((x0, t0), (x0, t0 + deep)),
        ((x0, t0 + deep), (x1, t1 + deep)),
        ((x1, t1 + deep), (x1, t1)),
    ]


def annex() -> list:
    """A room on the outside of SLANTED's bottom wall, its 3 m door facing away from the map."""
    (x0, t0), (x1, t1) = on_slant(25), on_slant(35)
    walls = [((x0, t0), (x0, t0 + 6)), ((x1, t1), (x1, t1 + 6))]
    return walls + [((x0, t0 + 6), (28.5, t0 + 6)), ((31.5, t0 + 6), (x1, t1 + 6))]


LEGEND = [((1, 36), (5, 36)), ((5, 36), (5, 38)), ((5, 38), (1, 38)), ((1, 38), (1, 36))]
YARD_IN_PIECES = pieces((35.0, 5.0), (45.0, 5.0), 4) + pieces((35.0, 25.0), (45.0, 25.0), 4)
WINGED = dict(size=(60.0, 40.0), a=(10.0, 20.0), b=(40.0, 10.0), x=(25.0, 20.0))
# Two buildings under one straight top wall; A's 3 m door opens on the yard between them
BETWEEN = [
    ((5.0, 5.0), (45.0, 5.0)),
    ((5.0, 5.0), (5.0, 20.0)),
    ((5.0, 20.0), (20.0, 20.0)),
    ((20.0, 20.0), (20.0, 14.0)),
    ((20.0, 11.0), (20.0, 5.0)),
    ((30.0, 5.0), (30.0, 20.0)),
    ((30.0, 20.0), (45.0, 20.0)),
    ((45.0, 20.0), (45.0, 5.0)),
]
# A store room closed off across the yard between the buildings, straight or tilted
STORE_ROOMS = {
    "y8": ((20.0, 8.0), (30.0, 8.0)),
    "y10": ((20.0, 10.0), (30.0, 10.0)),
    "tilted": ((20.0, 7.5), (30.0, 9.0)),
}
# A closed room on the other side of that top wall, over the yard
ROOM_OVER = [((20.0, 5.0), (20.0, 1.0)), ((20.0, 1.0), (30.0, 1.0)), ((30.0, 1.0), (30.0, 5.0))]


@pytest.mark.parametrize(
    "kw",
    [
        dict(size=(50.0, 30.0), walls=BUILDING + YARD, a=(10.0, 10.0), b=(30.0, 20.0)),
        dict(size=(50.0, 30.0), walls=BUILDING + YARD_IN_PIECES, a=(10.0, 10.0), b=(30.0, 20.0)),
        dict(size=(60.0, 40.0), walls=FLANK, a=(10.0, 20.0), b=(40.0, 10.0)),
        dict(size=(50.0, 40.0), walls=U_OUTLINE + CORNER_ROOM, a=(25.0, 15.0), b=(40.0, 15.0)),
        dict(size=(40.0, 40.0), walls=DIVIDER, a=(2.0, 20.0), b=(10.0, 30.0), x=(12.0, 10.0)),
        dict(WINGED, walls=FLANK + WINGS),
        dict(WINGED, walls=WING_DOORS + WINGS),
        dict(SLANTED, size=(50.0, 50.0), walls=SLANTED["walls"] + annex()),
        dict(SLANTED, walls=SLANTED["walls"] + LEGEND),
        dict(SLANTED, size=(50.0, 45.0), walls=SLANTED["walls"] + shed(3.0)),
        dict(SLANTED, size=(50.0, 45.0), walls=overshot(4.5)),
        dict(SLANTED, size=(50.0, 45.0), walls=doubled(4.0)),
        dict(SLANTED, size=(50.0, 45.0), walls=SLANTED["walls"] + [((45, 36), (46.8, 37.8))]),
        dict(WINGED, walls=in_pieces(FLANK + WINGS)),
        dict(WINGED, walls=in_pieces(WING_DOORS + WINGS)),
        dict(size=(50.0, 30.0), walls=BETWEEN, a=(10.0, 10.0), b=(40.0, 10.0), x=(12.0, 15.0)),
        dict(
            size=(50.0, 30.0), walls=BETWEEN + ROOM_OVER, a=(10.0, 10.0), b=(40.0, 10.0), x=(12, 15)
        ),
        *(
            dict(size=(50.0, 30.0), walls=[*BETWEEN, w], a=(10.0, 10.0), b=(40.0, 10.0), x=(12, 15))
            for w in STORE_ROOMS.values()
        ),
    ],
    ids=[
        "yard",
        "yard-in-pieces",
        "flank",
        "corner-room",
        "divider",
        "wings",
        "wing-doors",
        "annex",
        "legend",
        "shed-3",
        "stub-4.5",
        "parallel-4",
        "spur-2.5",
        "wings-in-pieces",
        "wing-doors-in-pieces",
        "yard-between-buildings",
        "yard-between-buildings-room-over",
        *(f"yard-with-store-room-{k}" for k in STORE_ROOMS),
    ],
)
def test_ground_the_user_drew_round_stays(kw, way):
    layout = make(**{"x": (20.0, 15.0), **kw, "walls": way(kw["walls"])})
    assert _closings(layout, load_config()["map_area"]["max_gap_m"])  # some door is closed
    assert find_outside_questions(layout) == []
    assert lost(answered(layout)) == 0


# --- rooms against the outline ---


def room_on_slant(x0: float, x1: float, deep: float) -> list:
    """A marker-free room on SLANTED's bottom wall from x0 to x1, `deep` m in, a 3 m door."""
    (_, y0), (_, y1) = on_slant(x0), on_slant(x1)
    mid = (x0 + x1) / 2
    walls = [(on_slant(x0), (x0, y0 - deep)), ((x0, y0 - deep), (mid - 1.5, y0 - deep))]
    walls.append(((mid + 1.5, y1 - deep), (x1, y1 - deep)))
    if x1 < 45.0:  # else the outline's right wall closes it
        walls.append(((x1, y1 - deep), on_slant(x1)))
    return walls


# A marker-free room 12 m wide, 6 to 7 m deep, on SLANTED's bottom wall with a 3 m door
SLANT_ROOM = [
    (on_slant(25), (25, 28)),
    ((25, 28), (30, 28)),
    ((33, 28), (37, 28)),
    ((37, 28), on_slant(37)),
]
# An alcove with a 3 m mouth whose back wall is the outline
ALCOVE = [
    (on_slant(30), (30, 29)),
    ((30, 29), (33, 29)),
    ((36, 29), (40, 29)),
    ((40, 29), on_slant(40)),
]
# The room without a door
CLOSED_ROOM = [(on_slant(25), (25, 28)), ((25, 28), (37, 28)), ((37, 28), on_slant(37))]
SLANT_IN_PIECES = [*SLANTED["walls"][:2], *pieces((45, 36), (8, 33), 15), SLANTED["walls"][3]]
# The room drawn as its own closed box, its back wall 0.5 m inside the outline
BOX_ROOM = [
    ((25, on_slant(25)[1] - 0.5), (25, 28)),
    ((25, 28), (30, 28)),
    ((33, 28), (37, 28)),
    ((37, 28), (37, on_slant(37)[1] - 0.5)),
    ((37, on_slant(37)[1] - 0.5), (25, on_slant(25)[1] - 0.5)),
]
# The room with its side walls running 1 m past the outline
ROOM_SIDES_PAST = [
    ((25, on_slant(25)[1] + 1.0), (25, 28)),
    ((25, 28), (30, 28)),
    ((33, 28), (37, 28)),
    ((37, 28), (37, on_slant(37)[1] + 1.0)),
]
# A room in the outline's bottom-right corner: its wall runs to the right wall
CORNER = [(on_slant(35), (35, 28)), ((35, 28), (38, 28)), ((41, 28), (45, 28))]


def across(deep: float) -> list:
    """A wall `deep` m in from SLANTED's bottom wall across its whole length, with a 3 m door."""
    k = 3.0 / 37.0 / 25.5
    x0 = (5.0 + (28.0 - 8.0 * 3.0 / 37.0 - deep) / 25.5) / (1.0 - k)  # where it meets the left wall
    up = lambda x: (x, on_slant(x)[1] - deep)  # noqa: E731
    return [(up(x0), up(24.0)), (up(27.0), up(45.0))]


@pytest.mark.parametrize(
    "walls, size, expected",
    [
        (SLANTED["walls"] + SLANT_ROOM, None, SLANTED_LOST),
        (SLANTED["walls"] + ALCOVE, None, SLANTED_LOST),
        (SLANTED["walls"] + CLOSED_ROOM, None, SLANTED_LOST),
        (SLANT_IN_PIECES + SLANT_ROOM, None, SLANTED_LOST),
        (
            [(b, a) if i % 2 else (a, b) for i, (a, b) in enumerate(SLANT_IN_PIECES)] + SLANT_ROOM,
            None,
            SLANTED_LOST,
        ),
        (SLANTED["walls"] + BOX_ROOM, None, SLANTED_LOST),
        (SLANTED["walls"] + ROOM_SIDES_PAST, (50.0, 45.0), 280),
        (SLANTED["walls"] + CORNER, None, SLANTED_LOST),
        (SLANTED["walls"] + across(2.5), None, 229),
        (SLANTED["walls"] + room_on_slant(9.0, 18.0, 5.0), None, SLANTED_LOST),
    ],
    ids=[
        "room",
        "alcove",
        "closed-room",
        "room-on-pieces",
        "room-on-pieces-both-ways",
        "box-room",
        "room-sides-past",
        "corner-room",
        "doubled-across",
        "room-by-the-gap",
    ],
)
def test_a_room_against_the_outline_does_not_keep_the_outside(walls, size, expected, way):
    layout = make(**dict(SLANTED, size=size or SLANTED["size"], walls=way(walls)))
    assert lost(layout) == 0
    assert len(find_outside_questions(layout)) == 1
    assert assert_asked_is_lost(layout).sum() == expected


def paper_with(walls: list, way) -> Layout:
    """The paper sample, unanswered, with extra walls; every stroke turned by `way`."""
    data = sample("paper").model_dump()
    drawn = [(w["a"], w["b"]) for w in data["walls"]] + walls
    data["walls"] = [{"a": list(a), "b": list(b)} for a, b in way(drawn)]
    data["outside"] = []
    return Layout.model_validate(data)


def test_paper_sample_with_a_room_on_its_bottom_wall_is_asked_about(way):
    # an 11 x 5 m marker-free room with a 3 m door
    on_bottom = lambda x: (x, 45.5 + (x - 12.4) * 0.8 / 33.3)  # noqa: E731
    room = [
        (on_bottom(28), (28, 41)),
        ((28, 41), (32, 41)),
        ((35, 41), (39, 41)),
        ((39, 41), on_bottom(39)),
    ]
    layout = paper_with(room, way)
    assert lost(layout) == 0
    assert [q.area_m2 for q in find_outside_questions(layout)] == [145.5]
    assert assert_asked_is_lost(layout).sum() == 582


# Two buildings under one top wall, as in BETWEEN, with the markers placed for it
BETWEEN_KW = dict(size=(50.0, 30.0), a=(10.0, 10.0), b=(40.0, 10.0), x=(12.0, 15.0))
# A store room tucked under a building's corner, its wall in line with the building's east wall
STORE_UNDER_CORNER = [
    ((5.0, 5.0), (35.0, 5.0)),
    ((35.0, 5.0), (35.0, 11.0)),
    ((35.0, 14.0), (35.0, 20.0)),
    ((35.0, 20.0), (5.0, 20.0)),
    ((5.0, 20.0), (5.0, 5.0)),
    ((35.0, 20.0), (35.0, 25.0)),
    ((30.0, 20.0), (30.0, 25.0)),
    ((30.0, 25.0), (35.0, 25.0)),
    ((35.0, 5.0), (45.0, 5.0)),
    ((35.0, 25.0), (45.0, 25.0)),
]


def shed_behind() -> list:
    """A closed 4 x 3 m shed on the outer face of SLANTED's bottom wall, behind SLANT_ROOM."""
    (x0, t0), (x1, t1) = on_slant(28), on_slant(32)
    return [((x0, t0), (x0, t0 + 3)), ((x0, t0 + 3), (x1, t1 + 3)), ((x1, t1 + 3), (x1, t1))]


def stub(x: float, length: float) -> tuple:
    """A wall leaving SLANTED's bottom wall at x, straight out."""
    return on_slant(x), (x, on_slant(x)[1] + length)


def slanted_stub() -> tuple:
    """A 2 m wall leaving SLANTED's bottom wall at x 28 at 45°, towards SLANT_ROOM's side wall."""
    x, y = on_slant(28.0)
    return (x, y), (x - np.sqrt(2.0), y + np.sqrt(2.0))


@pytest.mark.parametrize(
    "kw",
    [
        dict(SLANTED, size=(50.0, 45.0), walls=overshot(3.0) + CORNER),
        dict(SLANTED, walls=SLANTED["walls"] + across(5.0)),
        *(
            dict(BETWEEN_KW, walls=[*BETWEEN, ((20.0 - over, y), (30.0 + over, y))])
            for y, over in ((10.0, 1.0), (10.0, 1.5), (10.0, 2.0), (10.0, 3.0), (12.0, 1.0))
        ),
        dict(
            BETWEEN_KW,
            walls=[
                *BETWEEN,
                *(((x0, 10.0), (x1, 10.0)) for x0, x1 in ((12, 20), (20, 30), (30, 38))),
            ],
        ),
        dict(size=(50.0, 30.0), walls=STORE_UNDER_CORNER, a=(10.0, 10.0), b=(30.0, 15.0)),
        dict(SLANTED, size=(50.0, 50.0), walls=SLANTED["walls"] + SLANT_ROOM + annex()),
        dict(SLANTED, size=(50.0, 45.0), walls=SLANTED["walls"] + SLANT_ROOM + shed_behind()),
        dict(SLANTED, size=(50.0, 45.0), walls=SLANTED["walls"] + SLANT_ROOM + [stub(30.0, 2.5)]),
        dict(SLANTED, size=(50.0, 45.0), walls=SLANTED["walls"] + SLANT_ROOM + [stub(25.5, 1.0)]),
        dict(SLANTED, size=(50.0, 45.0), walls=SLANTED["walls"] + SLANT_ROOM + [stub(28.0, 1.0)]),
        dict(SLANTED, size=(50.0, 45.0), walls=SLANTED["walls"] + SLANT_ROOM + [slanted_stub()]),
    ],
    ids=[
        "corner-room-wall-past-the-corner",
        "room-across-the-whole-wall",
        "store-wall-1-past",
        "store-wall-1.5-past",
        "store-wall-2-past",
        "store-wall-3-past",
        "store-wall-y12-1-past",
        "store-wall-in-line-with-interior-walls",
        "store-room-under-a-building-corner",
        "room-with-an-annex-behind",
        "room-with-a-shed-behind",
        "room-with-a-stub-behind",
        "room-with-a-stub-by-its-side-wall",
        "room-with-a-stub-3m-from-its-side-wall",
        "room-with-a-slanted-stub-3m-from-its-side-wall",
    ],
)
def test_a_wall_that_is_not_the_outline_beside_a_room_keeps_the_ground(kw, way):
    layout = make(**{"x": (20.0, 15.0), **kw, "walls": way(kw["walls"])})
    assert find_outside_questions(layout) == []
    assert lost(answered(layout)) == 0


# Three regions are asked about; strokes as the reader handed them over
THREE_QUESTIONS = dict(
    size=(70.0, 60.0),
    walls=[
        ((8.34, 9.95), (29.34, 9.95)),
        ((33.07, 9.95), (44.48, 9.95)),
        ((44.48, 9.95), (44.48, 35.55)),
        ((44.48, 38.66), (44.48, 42.02)),
        ((44.48, 42.02), (44.48, 42.79)),
        ((46.73, 31.07), (46.73, 35.18)),
        ((44.48, 42.02), (38.73, 42.02)),
        ((35.26, 42.02), (8.34, 42.02)),
        ((8.34, 42.02), (5.86, 42.02)),
        ((11.73, 43.03), (10.97, 43.03)),
        ((8.34, 42.02), (8.34, 9.95)),
        ((8.34, 9.95), (8.34, 8.04)),
        ((9.24, 40.16), (9.24, 10.83)),
        ((17.07, 23.45), (22.23, 24.17)),
    ],
    a=(28.29, 32.91),
    b=(11.68, 18.28),
    x=(29.38, 27.98),
)


def test_three_regions_are_three_questions(way):
    # a pocket markers reach through the biggest or the smallest region shows in the biggest
    layout = make(**dict(THREE_QUESTIONS, walls=way(THREE_QUESTIONS["walls"])))
    assert [q.area_m2 for q in find_outside_questions(layout)] == [107.25, 16.0, 14.25]


def test_three_outside_answers_take_only_the_ground_they_showed(way):
    assert_asked_is_lost(make(**dict(THREE_QUESTIONS, walls=way(THREE_QUESTIONS["walls"]))))


def outside_answers(layout: Layout, cuts: list, which) -> Layout:
    """The layout with the questions `which` (indexes into `cuts`) answered "outside"."""
    data = layout.model_dump()
    data["outside"] = [list(cuts[i].point) for i in which]
    return Layout.model_validate(data)


@pytest.mark.parametrize(
    "which, lost_cells",
    [((0,), 396), ((1,), 64), ((2,), 57), ((0, 1), 460), ((0, 2), 486), ((1, 2), 121)],
)
def test_shared_ground_goes_only_once_every_way_to_it_is_answered_outside(which, lost_cells):
    # a lone answer takes what it took before the pocket was shown with it
    layout = make(**THREE_QUESTIONS)
    cuts = cut_off_ground(layout, Grid.from_layout(layout))
    assert lost(outside_answers(layout, cuts, which)) == lost_cells


def test_ground_shared_with_a_sliver_is_not_shown_since_it_never_goes():
    # asked only from 15 m², the 14.25 m² region is a sliver: never answered, it keeps the pocket
    cfg = load_config()
    cfg["map_area"]["min_ask_m2"] = 15.0
    layout = make(**THREE_QUESTIONS)
    grid, box = box_of(layout)
    cuts = cut_off_ground(layout, grid, cfg)
    assert [c.walked_m2 for c in cuts] == [99.0, 16.0]
    answered = outside_answers(layout, cuts, range(len(cuts)))
    gone = walked(layout, box) & ~walked(answered, map_area(answered, grid, cfg))
    assert np.array_equal(gone, (cuts[0].region | cuts[1].region) & walked(layout, box))


def loose_outline(seed: int) -> Layout:
    """A random rectangle outline drawn loosely: gappy sides, stray strokes, interior walls."""
    rng = np.random.default_rng(seed)
    x0, y0 = rng.uniform(5, 12, 2)
    x1, y1 = x0 + rng.uniform(25, 45), y0 + rng.uniform(25, 40)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    walls = []
    for i in range(4):
        p, q = np.array(corners[i], float), np.array(corners[(i + 1) % 4], float)
        ts = [0.0, *np.sort(rng.uniform(0.15, 0.85, rng.integers(0, 3))), 1.0]
        for t0, t1 in zip(ts, ts[1:], strict=False):
            gap = rng.uniform(1.0, 4.0) / np.hypot(*(q - p)) if t1 < 1 and rng.random() < 0.6 else 0
            a, b = p + (q - p) * t0, p + (q - p) * max(t0, t1 - gap)
            if np.hypot(*(b - a)) > 0.3:
                walls.append((tuple(np.round(a, 2)), tuple(np.round(b, 2))))
    for _ in range(rng.integers(1, 5)):  # strokes near the outline, inside or out
        i = rng.integers(4)
        p, q = np.array(corners[i]), np.array(corners[(i + 1) % 4])
        t = rng.uniform(0, 1)
        n = np.array([q[1] - p[1], p[0] - q[0]]) / np.hypot(*(q - p))
        base = p + (q - p) * t + n * rng.uniform(-1.5, 3.0)
        ang, length = rng.uniform(0, np.pi), rng.uniform(0.5, 5)
        tip = base + length * np.array([np.cos(ang), np.sin(ang)])
        walls.append((tuple(np.round(base, 2)), tuple(np.round(tip, 2))))
    for _ in range(rng.integers(0, 3)):
        p = rng.uniform((x0 + 3, y0 + 3), (x1 - 3, y1 - 3))
        ang, length = rng.uniform(0, np.pi), rng.uniform(2, 8)
        tip = p + length * np.array([np.cos(ang), np.sin(ang)])
        walls.append((tuple(np.round(p, 2)), tuple(np.round(tip, 2))))
    walls = [
        (a, b)
        for a, b in walls
        if min(a + b) > 0.5 and max(a[0], b[0]) < 69 and max(a[1], b[1]) < 59
    ]
    m = rng.uniform((x0 + 2, y0 + 2), (x1 - 2, y1 - 2), size=(3, 2))
    return make(size=(70.0, 60.0), walls=walls, a=tuple(m[0]), b=tuple(m[1]), x=tuple(m[2]))


@pytest.mark.parametrize(
    "seed",
    [
        *(38, 41, 130, 198, 227, 321),  # two or more questions, nothing shared
        *(260, 589, 1059, 1739, 1781, 2357, 2378, 2424, 2811, 3534),  # shared ground
        1619,  # a region reached only through two others: both "outside" clash with its answer
    ],
)
def test_any_outside_answers_take_only_ground_their_questions_showed(seed):
    # or the user is told which region they cut off, against its own answer
    layout = loose_outline(seed)
    grid, box = box_of(layout)
    cuts = cut_off_ground(layout, grid)
    questions = find_outside_questions(layout)
    assert len(cuts) >= 2
    reached = walked(layout, box)
    every = lost_cells(outside_answers(layout, cuts, range(len(cuts))))
    for k in range(1, len(cuts) + 1):
        for which in combinations(range(len(cuts)), k):
            gone = lost_cells(outside_answers(layout, cuts, which))
            shown = np.logical_or.reduce([cuts[i].region for i in which])
            answers = [OUTSIDE if i in which else MAP for i in range(len(cuts))]
            clashed = np.zeros(grid.shape, bool)
            for clash in find_clashes(layout, questions, answers):
                clashed |= cuts[clash.kept].region
            assert np.array_equal(gone & ~shown, gone & clashed)
            if k == 1:  # what a lone answer leaves of its tint is shared ground only
                assert not clashed.any()
                assert not (shown & reached & ~gone & ~every).any()
    assert np.array_equal(every, np.logical_or.reduce([c.region for c in cuts]) & reached)


@pytest.mark.parametrize("deep", [3.5, 5.0, 8.0])
@pytest.mark.parametrize("wide", [6.0, 9.0])
@pytest.mark.parametrize(
    "x0",
    [9.0, 12.0, 16.0, 20.0, 24.0, 28.0, 32.0, 36.0],
)
def test_every_room_along_the_slanted_wall_is_asked_about(x0, wide, deep, way):
    walls = SLANTED["walls"] + room_on_slant(x0, min(x0 + wide, 45.0), deep)
    layout = make(**dict(SLANTED, walls=way(walls)))
    assert len(find_outside_questions(layout)) == 1
    assert lost(answered(layout)) == SLANTED_LOST


@pytest.mark.parametrize("over", [0.0, 0.5, 1.0, 2.0, 3.0])
@pytest.mark.parametrize("y", [7.0, 8.0, 10.0, 12.0, 15.0, 18.0])
def test_every_store_wall_across_the_yard_keeps_the_yard(y, over, way):
    wall = ((20.0 - over, y), (30.0 + over, y))
    layout = make(**dict(BETWEEN_KW, walls=way([*BETWEEN, wall])))
    assert lost(answered(layout)) == 0


# --- where a gap is closed ---


def closings_of(walls: list) -> set:
    layout = make(size=(70.0, 60.0), walls=walls)
    return {(tuple(np.round(a, 3)), tuple(np.round(b, 3))) for a, b in _closings(layout, 4.0)}


@pytest.mark.parametrize(
    "walls",
    [
        SLANTED["walls"],
        BUILDING + YARD,
        FLANK + WINGS,
        WING_DOORS + WINGS,
        U_OUTLINE + CORNER_ROOM,
        DIVIDER,
        L_OUTLINE,
        BETWEEN + ROOM_OVER,
        *([*BETWEEN, w] for w in STORE_ROOMS.values()),
        SLANTED["walls"] + SLANT_ROOM,
        SLANTED["walls"] + CORNER,
        SLANTED["walls"] + room_on_slant(9.0, 18.0, 5.0),
        SLANTED["walls"] + annex(),
        STORE_UNDER_CORNER,
        TWO_ROOMS["walls"],
        THREE_QUESTIONS["walls"],
    ],
)
def test_a_wall_in_pieces_is_closed_as_the_same_wall_drawn_whole(walls, way):
    assert closings_of(in_pieces(way(walls))) == closings_of(way(walls))


def test_a_free_end_is_still_closed_to_a_corner_where_two_walls_meet():
    corner = [((0.0, 10.0), (10.0, 10.0)), ((10.0, 10.0), (10.0, 20.0)), ((20.0, 5.0), (13.0, 8.0))]
    assert ((13.0, 8.0), (10.0, 10.0)) in closings_of(corner)


def test_a_door_whose_jamb_has_a_wall_leaving_it_is_closed_to_that_wall():
    # that wall passes nearer than the jamb and joins it, so the door is still sealed
    door = [((0.0, 0.0), (10.0, 0.0)), ((13.0, 0.0), (25.0, 0.0)), ((13.0, 0.0), (11.0, 3.0))]
    [(_, (x, y))] = [c for c in closings_of(door) if c[0] == (10.0, 0.0)]
    assert abs(3.0 * x + 2.0 * y - 39.0) < 0.01 and 11.0 < x < 13.0


def short_end(a, b, last: float = 0.3) -> list:
    """The wall a-b with its last `last` metres as a piece of its own."""
    t = 1.0 - last / np.hypot(b[0] - a[0], b[1] - a[1])
    p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return [(a, p), (p, b)]


SHORT_JAMB = short_end((0.0, 10.0), (10.0, 10.0))  # pieces of 9.7 and 0.3 m
ACROSS = {((10.0, 10.0), (13.0, 10.0)), ((13.0, 10.0), (10.0, 10.0))}


def starts(closings: set) -> set:
    return {a for a, _ in closings}


def test_a_door_edge_ending_in_a_very_short_piece_is_closed_from_both_jambs(way):
    assert closings_of(way([*SHORT_JAMB, ((13.0, 10.0), (20.0, 10.0))])) == ACROSS


def test_a_door_between_two_very_short_pieces_is_closed(way):
    far = short_end((20.0, 10.0), (13.0, 10.0))
    assert closings_of(way(SHORT_JAMB + far)) == ACROSS


def test_a_gap_between_very_short_end_pieces_still_closes(way):
    sides = short_end((45.0, 36.0), (8.0, 33.0)) + short_end((5.0, 5.0), (6.0, 30.5))
    layout = answered(make(**dict(SLANTED, walls=way(SLANTED["walls"][:2] + sides))))
    assert lost(layout) == SLANTED_LOST


@pytest.mark.parametrize(
    "walls",
    [
        [*SHORT_JAMB, ((10.2, 5.0), (10.2, 15.0)), ((12.0, 5.0), (12.0, 15.0))],  # crossing wall
        [*SHORT_JAMB, ((10.0, 10.0), (10.0, 20.0)), ((12.0, 5.0), (12.0, 15.0))],  # L corner
    ],
    ids=["crossing", "corner"],
)
def test_a_very_short_piece_that_meets_another_wall_stays_joined(walls, way):
    assert (10.0, 10.0) not in starts(closings_of(way(walls)))


def test_a_very_short_stub_out_of_a_wall_stays_joined(way):
    stub = [((0.0, 10.0), (20.0, 10.0)), ((10.0, 10.0), (10.0, 10.3)), ((5.0, 12.3), (15.0, 12.3))]
    assert (10.0, 10.3) not in starts(closings_of(way(stub)))


def test_a_very_short_hook_at_a_jamb_stays_joined(way):
    # it turns more than the 20 degrees of a straight wall: not the stroke's own wall
    tip = (10.0 + 0.3 * np.cos(np.pi / 4), 10.0 + 0.3 * np.sin(np.pi / 4))
    hook = [((0.0, 10.0), (10.0, 10.0)), ((10.0, 10.0), tip), ((13.0, 10.0), (20.0, 10.0))]
    assert starts(closings_of(way(hook))) == {(13.0, 10.0)}


def unevenly(walls: list, seed: int, short: float = 0.3, exact: bool = False) -> list:
    """Each wall cut at random points, a short piece at an end by chance; flipped and shuffled.
    `exact`: the end pieces keep the wall's own end points."""
    rng = np.random.default_rng([seed, 1])  # not the map's own stream
    out = []
    for wall in walls:
        a, b = np.array(wall[0], float), np.array(wall[1], float)
        length = np.hypot(*(b - a))
        cuts = list(rng.uniform(0.05, 0.95, rng.integers(0, 4)))
        for end in (0.0, 1.0):
            if length > 1.0 and rng.random() < short:
                cuts.append(abs(end - rng.uniform(0.02, 0.38) / length))
        ts = [0.0, *sorted(cuts), 1.0]
        for t0, t1 in zip(ts, ts[1:], strict=False):
            p, q = a + (b - a) * t0, a + (b - a) * t1
            if exact:
                p, q = (wall[0] if t0 == 0.0 else p), (wall[1] if t1 == 1.0 else q)
            p, q = (q, p) if rng.random() < 0.5 else (p, q)
            out.append((tuple(map(float, p)), tuple(map(float, q))))
    rng.shuffle(out)
    return out


@pytest.mark.parametrize("seed", range(20))
def test_a_random_map_in_uneven_pieces_is_closed_as_drawn_whole(seed):
    walls = [(w.a, w.b) for w in loose_outline(seed).walls]
    assert closings_of(unevenly(walls, seed)) == closings_of(walls)


def test_a_tiny_piece_lying_back_beside_a_walls_end_does_not_run_it_on(way):
    # a stroke drawn alongside the wall, its last 0.09 m a piece of its own
    alongside = ((7.0, 10.14), (9.8, 10.09))
    walls = [((0.0, 10.0), (10.0, 10.0)), ((11.74, 10.0), (20.0, 10.0))]
    whole = closings_of(way([*walls, alongside]))
    assert closings_of(way([*walls, *short_end(*alongside, last=0.09)])) == whole


@pytest.mark.xfail(
    strict=True,
    reason="a stroke drawn on top of a wall, with a joint next to the wall's joint, runs it on",
)
def test_a_stroke_on_top_of_a_wall_in_pieces_is_closed_as_drawn_whole(way):
    # the stroke lies 0.1 m beside the wall's end; both are cut where they pass each other
    wall, door = ((0.0, 10.0), (10.0, 10.0)), ((11.74, 10.0), (20.0, 10.0))
    beside = [(x, 10.09 + (9.8 - x) * 0.05 / 2.7) for x in (9.8, 9.65, 8.1, 7.1)]
    cut = [(wall[0], (8.0, 10.0)), ((8.0, 10.0), wall[1]), door]
    cut += list(zip(beside, beside[1:], strict=False))
    assert closings_of(way(cut)) == closings_of(way([wall, door, (beside[0], beside[-1])]))


# --- short pieces and the outside ground ---


def cut_at(a, b, *at: float) -> list:
    """The wall a-b cut at these distances from a."""
    u = np.subtract(b, a) / np.hypot(b[0] - a[0], b[1] - a[1])
    points = [a, *(tuple(map(float, np.add(a, u * d))) for d in at), b]
    return list(zip(points, points[1:], strict=False))


def past_corner(by: float, *at: float) -> list:
    """SLANTED with its right wall running `by` m past the bottom corner, cut at `at` m."""
    top, _, *rest = SLANTED["walls"]
    return [top, *cut_at((45.0, 5.0), (45.0, 36.0 + by), *at), *rest]


def across_slant() -> tuple[tuple, list]:
    """A stroke crossing the slant at 45 degrees at x 12, 1 m in and 3.15 m out; and SLANTED with
    the slant cut 0.5 m from the crossing on the stroke's outer side, 0.35 m from the stroke."""
    top, right, (a, b), left = SLANTED["walls"]
    cross = np.array(on_slant(12.0))
    along = np.subtract(b, a) / np.hypot(b[0] - a[0], b[1] - a[1])
    out = (along + [along[1], -along[0]]) / np.sqrt(2.0)
    stroke = tuple(map(float, cross - out)), tuple(map(float, cross + 3.15 * out))
    joint = tuple(map(float, cross + 0.5 * along))
    return stroke, [top, right, (a, joint), (joint, b), left]


STUB = (30.0, on_slant(30.0)[1] - 0.3), (30.0, on_slant(30.0)[1] + 2.0)  # 0.3 m in, 2 m out
SPUR = (45.0, 36.0), (46.8, 37.8)
ACROSS_SLANT, SLANT_CUT = across_slant()
STEEP = (30.3, on_slant(30.0)[1] - 1.0), (29.8, on_slant(30.0)[1] + 2.6)  # across the slant


def crossing(w: tuple, v: tuple) -> np.ndarray:
    """Where the lines through walls w and v cross."""
    p, d, e = np.array(w[0]), np.subtract(*w[::-1]), np.subtract(*v[::-1])
    return p + d * ((v[0][0] - p[0]) * e[1] - (v[0][1] - p[1]) * e[0]) / (d[0] * e[1] - d[1] * e[0])


def gap_cut(w: tuple, at: np.ndarray, short: float) -> list:
    """The wall w cut at the point `at`, each piece stopping `short` m off it."""
    u = np.subtract(*w[::-1]) / np.hypot(*np.subtract(*w[::-1]))
    near, far = (tuple(map(float, at + k * short * u)) for k in (-1.0, 1.0))
    return [(w[0], near), (far, w[1])]


def split_at(stroke: tuple, short: float, slant: bool = True, cut_stroke: bool = False) -> list:
    """SLANTED and a stroke across the slant, the slant or the stroke or both cut where they cross,
    each piece stopping `short` m off."""
    top, right, bottom, left = SLANTED["walls"]
    at = crossing(stroke, bottom)
    bottoms = gap_cut(bottom, at, short) if slant else [bottom]
    return [top, right, *bottoms, left, *(gap_cut(stroke, at, short) if cut_stroke else [stroke])]


# the right wall to 3.1 m past the corner, the corner's foot in a 0.1 m gap between short pieces
RIGHT_IN_GAPPED_PIECES = [(5.0, 35.8), (35.85, 35.95), (36.05, 36.15), (36.2, 39.1)]


def near_slant(x: float) -> tuple:
    """A stroke across the slant at x, 1 m in and 2.6 m out."""
    (cx, cy) = on_slant(x)
    return (cx + 0.3, cy - 1.0), (cx - 0.2, cy + 2.6)


@pytest.mark.parametrize(
    "split, whole, expected",
    [
        (past_corner(2.0, 32.7), overshot(2.0), 533),
        (SLANTED["walls"] + pieces((45.0, 36.0), (45.0, 38.5), 8), overshot(2.5), 612),
        (
            [SLANTED["walls"][1], *cut_at((45.0, 36.0), (45.0, 39.0), 2.0, 2.2), *SLANTED["walls"]],
            overshot(3.0, own_piece=True),
            691,
        ),
        ([*SLANTED["walls"], *cut_at(*STUB, 0.2)], [*SLANTED["walls"], STUB], 0),
        (past_corner(3.15, 31.3), overshot(3.15), 0),
        ([*SLANT_CUT, ACROSS_SLANT], [*SLANTED["walls"], ACROSS_SLANT], 0),
        (SLANTED["walls"] + pieces((45.0, 36.0), (45.0, 39.2), 10), overshot(3.2), 0),
        (SLANTED["walls"] + pieces((45.0, 36.0), (45.0, 40.5), 15), overshot(4.5), 0),
        (SLANTED["walls"] + pieces(*SPUR, 8), [*SLANTED["walls"], SPUR], 0),
        (split_at(STEEP, 0.0), [*SLANTED["walls"], STEEP], 354),
        (split_at(STEEP, 0.1), [*SLANTED["walls"], STEEP], 354),
        (split_at(near_slant(12.0), 0.0), [*SLANTED["walls"], near_slant(12.0)], 98),
        (split_at(STEEP, 0.1, slant=False, cut_stroke=True), [*SLANTED["walls"], STEEP], 354),
        (split_at(STEEP, 0.1, cut_stroke=True), [*SLANTED["walls"], STEEP], 354),
        (
            [
                SLANTED["walls"][0],
                *(((45.0, y0), (45.0, y1)) for y0, y1 in RIGHT_IN_GAPPED_PIECES),
                *SLANTED["walls"][2:],
            ],
            overshot(3.1),
            0,
        ),
    ],
    ids=[
        "overshoot-2-short-last-piece",
        "overshoot-2.5-in-0.3m-pieces",
        "overshoot-3-short-piece-inside",
        "stub-0.3m-in-its-own-piece",
        "past-corner-3.15-cut-past-the-corner",
        "crossing-wall-joint-beside-the-stroke",
        "past-corner-3.2-in-pieces",
        "stub-4.5-in-pieces",
        "spur-in-pieces",
        "crossing-wall-cut-on-the-stroke",
        "crossing-wall-cut-0.1m-short-of-the-stroke",
        "crossing-wall-cut-on-the-stroke-at-x-12",
        "stroke-cut-0.1m-short-of-the-crossing-wall",
        "both-cut-0.1m-short-where-they-cross",
        "past-corner-3.1-gaps-and-short-pieces-at-the-corner",
    ],
)
def test_short_pieces_are_asked_about_as_the_wall_drawn_whole(split, whole, expected, way):
    kw = dict(SLANTED, size=(50.0, 45.0))
    cut, drawn = make(**dict(kw, walls=way(split))), make(**dict(kw, walls=way(whole)))
    assert len(find_outside_questions(cut)) == len(find_outside_questions(drawn)) == (expected > 0)
    assert lost(answered(cut)) == lost(answered(drawn)) == expected


def test_a_corner_past_a_kinked_joint_still_counts(way):
    # the slant's end lies past both pieces' ends, on the outer side of a 15 degree kink
    top, right, (_, b), left = SLANTED["walls"]
    tip = (45.0 - 2.0 * np.sin(np.radians(15.0)), 36.0 + 2.0 * np.cos(np.radians(15.0)))
    walls = [top, right, ((45.0, 36.0), tip), ((45.12, 36.03), b), left]
    layout = make(**dict(SLANTED, size=(50.0, 45.0), walls=way(walls)))
    assert len(find_outside_questions(layout)) == 1
    assert lost(answered(layout)) == 529


def assert_asked_as_drawn_whole(seed: int, split=None, **cut) -> None:
    """Random map `seed` cut unevenly (or by `split`) gets exactly the questions of the map drawn
    whole."""
    whole = loose_outline(seed)
    m = whole.markers
    walls = (split or unevenly)([(w.a, w.b) for w in whole.walls], seed, **cut)
    split = make(size=whole.size_m, walls=walls, a=m.spawn_a, b=m.spawn_b, x=m.objective)
    grid = Grid.from_layout(whole)
    asked, expected = cut_off_ground(split, grid), cut_off_ground(whole, grid)
    assert [c.walked_m2 for c in asked] == [c.walked_m2 for c in expected]
    for c, e in zip(asked, expected, strict=True):
        assert np.array_equal(c.region, e.region) and c.point == e.point


# the first 20 maps, then maps whose question changed in pieces before
@pytest.mark.parametrize("seed", [*range(20), 41, 57, 66, 74, 96, 131, 159, 200, 442, 1648, 1742])
def test_a_random_map_in_uneven_pieces_is_asked_about_as_drawn_whole(seed):
    assert_asked_as_drawn_whole(seed)


# maps whose room check read samples per piece: a short end piece on most walls
@pytest.mark.parametrize("seed", [952, 1531, 1950, 2610, 3110, 3520, 5373])
def test_a_random_map_with_short_end_pieces_is_asked_about_as_drawn_whole(seed):
    assert_asked_as_drawn_whole(seed, short=0.8, exact=True)


# a piece's own end between the wall's samples cut the drawing there, not at the wall's sample
@pytest.mark.parametrize("exact", [True, False])
@pytest.mark.parametrize("seed", [3928, 4304])
def test_a_random_map_cut_where_a_stroke_is_drawing_is_asked_about_as_drawn_whole(seed, exact):
    assert_asked_as_drawn_whole(seed, short=0.3, exact=exact)


def gapped(walls: list, seed: int) -> list:
    """Each wall cut at 0 to 3 points, the pieces' inner ends pulled back 0.02 to 0.17 m. Cuts
    under 0.4 m from an end or another cut are left out, so no piece is lost to the gaps."""
    rng = np.random.default_rng([seed, 7])
    out = []
    for w in walls:
        a, b = np.array(w[0], float), np.array(w[1], float)
        length = np.hypot(*(b - a))
        drawn = sorted(rng.uniform(0.1, 0.9, rng.integers(0, 4))) if length > 1.5 else []
        ts = [0.0]
        for t in drawn:
            if (t - ts[-1]) * length >= 0.4 and (1.0 - t) * length >= 0.4:
                ts.append(t)
        ts.append(1.0)
        for t0, t1 in zip(ts, ts[1:], strict=False):
            g0 = 0.0 if t0 == 0.0 else rng.uniform(0.02, 0.17) / length
            g1 = 0.0 if t1 == 1.0 else rng.uniform(0.02, 0.17) / length
            p, q = a + (b - a) * (t0 + g0), a + (b - a) * (t1 - g1)
            p, q = (q, p) if rng.random() < 0.5 else (p, q)
            out.append((tuple(map(float, p)), tuple(map(float, q))))
    rng.shuffle(out)
    return out


def test_a_piece_end_beside_a_gap_at_a_joint_is_left_as_drawn():
    # the wall's samples either side of a piece end lie in the gaps: nothing to cut it by
    whole = loose_outline(1508)
    m = whole.markers
    walls = gapped([(w.a, w.b) for w in whole.walls], 1508)
    split = make(size=whole.size_m, walls=walls, a=m.spawn_a, b=m.spawn_b, x=m.objective)
    grid = Grid.from_layout(whole)
    assert cut_off_ground(split, grid) == cut_off_ground(whole, grid) == []


# the first 20 maps; then maps asked otherwise before: a stroke's sample facing a gap in the
# outline at a joint, a free end's nearest point in such a gap (4073), a crossing in the gap past
# a piece's end (2012); last, maps where the walk grid leaves a cell beside a gap open
CELL_BESIDE_A_GAP = "the walk grid marks each piece on its own: a cell beside the gap stays open"


@pytest.mark.parametrize(
    "seed",
    [
        *range(20),
        *(260, 996, 1205, 1959, 2012, 2158, 2520, 2728, 3394, 3471),
        *(4073, 4226, 4475, 4930, 5076, 5182, 5395, 5475, 5709, 5805),
        *(
            pytest.param(s, marks=pytest.mark.xfail(reason=CELL_BESIDE_A_GAP, strict=True))
            for s in (3690, 3870, 4250)
        ),
    ],
)
def test_a_random_map_with_small_gaps_at_the_joints_is_asked_about_as_drawn_whole(seed):
    assert_asked_as_drawn_whole(seed, split=gapped)


@pytest.mark.parametrize("seed", [3690, 3870, 4250])
def test_with_the_cell_beside_each_gap_filled_the_map_is_asked_about_as_drawn_whole(
    seed, monkeypatch
):
    # what is left is the walk grid's cell; on 4250 the drawing must run across the gap too
    walls_closings = map_area_module._walls_closings

    def filled(layout, grid, max_gap_m, ends=None):
        walls, closings = walls_closings(layout, grid, max_gap_m, ends)
        a, d, _ = _Walls(layout).segments
        for p, v in zip(a[len(layout.walls) :], d[len(layout.walls) :], strict=True):
            _mark_capsule(walls, grid.cell_m, tuple(p), tuple(p + v), WALL_THICKNESS_M / 2)
        return walls, closings

    monkeypatch.setattr(map_area_module, "_walls_closings", filled)
    assert_asked_as_drawn_whole(seed, split=gapped)


def slant_with_gap(at: float, gap: float) -> list:
    """SLANTED with its bottom wall cut `at` (0 to 1) along it, `gap` m between the pieces."""
    top, right, (a, b), left = SLANTED["walls"]
    a, b = np.array(a), np.array(b)
    mid, half = a + (b - a) * at, (b - a) / np.hypot(*(b - a)) * gap / 2
    p, q = (tuple(map(float, mid - half)), tuple(map(float, mid + half)))
    return [top, right, (tuple(a), p), (q, tuple(b)), left]


@pytest.mark.parametrize("apart, gap", [(0.8, 0.2), (1.6, 0.2), (1.6, 0.34), (2.5, 0.39)])
def test_a_stroke_beside_a_gap_at_an_outline_joint_is_that_outline_drawn_twice(apart, gap, way):
    # its samples facing the gap are beside the wall drawn whole: drawn twice, not drawing
    stroke = doubled(apart)[4:]
    kw = dict(SLANTED, size=(50.0, 45.0))
    drawn_whole = lost(answered(make(**dict(kw, walls=way(doubled(apart))))))
    for at in (0.15, 0.3, 0.45, 0.6, 0.75, 0.9):
        layout = make(**dict(kw, walls=way(slant_with_gap(at, gap) + stroke)))
        assert len(find_outside_questions(layout)) == 1
        assert lost(answered(layout)) == drawn_whole


@pytest.mark.parametrize("cut", [False, True], ids=["drawn-whole", "gap-at-the-foot"])
def test_a_free_end_is_closed_to_the_foot_in_the_gap_at_a_joint(cut, way):
    # the foot lies 28 degrees behind square, within the 30 allowed; in pieces the nearer piece
    # end lies past 30 and the other one's joint was skipped since that straight wall comes nearer
    angle = np.radians(118.0)
    foot = np.array([10.0 + 2.0 * np.cos(angle), 10.0 + 2.0 * np.sin(angle)])
    along = np.array([-np.sin(angle), np.cos(angle)])
    at = lambda s: tuple(map(float, foot + s * along))  # noqa: E731
    other = [(at(-4.0), at(-0.15)), (at(0.1), at(2.5))] if cut else [(at(-4.0), at(2.5))]
    [(_, end)] = [
        c for c in closings_of(way([((0.0, 10.0), (10.0, 10.0)), *other])) if c[0] == (10.0, 10.0)
    ]
    assert np.allclose(end, foot, atol=1e-3)


def test_pieces_meeting_a_rounding_error_apart_leave_no_gap_to_close_to():
    # a gap of an ulp would read nearly every foot as within it, so its joint could never be skipped
    walls = [((0.0, 0.0), (5.0, 0.0)), ((float(np.nextafter(5.0, 6.0)), 0.0), (10.0, 0.0))]
    ends = _wall_ends(make(size=(20.0, 10.0), walls=[*walls, ((3.0, 3.0), (3.0, 6.0))]))
    assert len(ends.runs) == 4 and np.isinf(ends.dist[:, 3:]).all()


def test_a_stroke_across_a_joint_a_rounding_error_apart_is_not_the_wall_drawn_twice():
    # such a gap has no direction: read as wall, a stroke at right angles to it ran alongside it
    top, right, (a, b), left = SLANTED["walls"]
    a, b = np.array(a), np.array(b)
    along = (b - a) / np.hypot(*(b - a))
    joint, normal = (a + b) / 2, np.array([along[1], -along[0]])
    base = joint - 0.5 * along
    stroke = (tuple(map(float, base + 1.8 * normal)), tuple(map(float, base + 6.0 * normal)))
    asked = []
    for gap in (0.0, 2.4e-13):
        pieces = [
            (tuple(a), tuple(map(float, joint))),
            (tuple(map(float, joint + gap * along)), tuple(b)),
        ]
        layout = make(**dict(SLANTED, size=(50.0, 45.0), walls=[top, right, *pieces, left, stroke]))
        asked.append(cut_off_ground(layout, Grid.from_layout(layout)))
    assert asked == [[], []]


def samples(walls: list, size: tuple = (40.0, 20.0)) -> dict[tuple, np.ndarray]:
    """Each wall's sample points, by the wall."""
    w = _Walls(make(size=size, walls=walls))
    return {wall: w.a[i] + w.t[i][:, None] * w.d[i] for i, wall in enumerate(walls)}


@pytest.mark.parametrize("x0, x1", [(15.67, 23.42), (3.13, 9.38), (10.0, 17.75)])
def test_a_wall_a_rounding_error_over_whole_steps_is_sampled_as_its_pieces(x0, x1):
    # 23.42 - 15.67 is 7.750000000000002: no extra step, drawn whole or cut in the middle
    whole, mid = ((x0, 5.0), (x1, 5.0)), (x0 + x1) / 2
    [drawn] = samples([whole]).values()
    cut = np.concatenate(list(samples([((x0, 5.0), (mid, 5.0)), ((mid, 5.0), (x1, 5.0))]).values()))
    assert len(drawn) == int(np.ceil(round((x1 - x0) / 0.25, 6))) + 1
    assert np.abs(drawn[:, None, 0] - cut[None, :, 0]).min(axis=1).max() < 1e-9


def test_a_piece_lies_in_one_straight_wall_whatever_the_order_walls_come_in():
    # a stroke in line with the wall starts 0.05 m past the joint: it is not the wall's next piece
    a, b, c = ((0.0, 5.0), (10.0, 5.0)), ((10.0, 5.0), (20.0, 5.0)), ((10.05, 5.0), (17.03, 5.0))
    first = samples([a, b, c])
    for order in ([c, a, b], [b, c, a], [c, b, a]):
        again = samples(order)
        assert all(np.array_equal(first[w], again[w]) for w in (a, b, c))
    assert len(first[a]) == 41  # every 0.25 m, as with b drawn on from it


# --- ties where piece ends meet ---


def along(*xs: tuple) -> list:
    """Walls on the line y 5, from x to x."""
    return [((float(x0), 5.0), (float(x1), 5.0)) for x0, x1 in xs]


def at_angle(start: float, length: float, degrees: float) -> tuple:
    """A wall from (start, 5) at this angle, y down."""
    t = np.radians(degrees)
    return (start, 5.0), (start + length * np.cos(t), 5.0 + length * np.sin(t))


def placed(walls: list, how: str) -> list:
    """The walls on a 60 m sheet: rightward as given, mirrored, down, up or turned 37 degrees."""
    c, s = np.cos(np.radians(37.0)), np.sin(np.radians(37.0))
    move = {
        "right": lambda x, y: (x, y),
        "left": lambda x, y: (20.0 - x, y),
        "down": lambda x, y: (y, x),
        "up": lambda x, y: (y, 20.0 - x),
        "turned": lambda x, y: (c * x - s * y, s * x + c * y),
    }[how]
    return [tuple((p[0] + 20.0, p[1] + 20.0) for p in map(lambda q: move(*q), w)) for w in walls]


def grouped(walls: list, backwards: bool = False) -> set[str]:
    """The straight runs, each as the letters of its pieces in the order given; `backwards`: the
    walls handed over last first."""
    order = list(range(len(walls)))[:: -1 if backwards else 1]
    w = _Walls(make(size=(60.0, 60.0), walls=[walls[k] for k in order]))
    return {"".join(sorted("ABCDEF"[order[j]] for j, _ in w.run(i))) for i in range(len(walls))}


TIE_ROWS = {
    "probe-1": (along((0, 10), (10, 20), (10, 16)), {"AB", "C"}),
    "probe-2": (along((0, 10.1), (10, 10.3), (10.2, 20)), {"AC", "B"}),
    "t-stem": (
        [*along((0, 10), (10, 20), (10, 16)), ((10.0, 5.0), (10.0, 12.0))],
        {"AB", "C", "D"},
    ),
    "l-corner": ([*along((0, 10)), ((10.0, 5.0), (10.0, 15.0)), *along((10, 16))], {"AC", "B"}),
    "stroke-at-15-degrees": ([*along((0, 10), (10, 20)), at_angle(10.0, 12.0, 15.0)], {"AB", "C"}),
    "kink-of-3-degrees": (
        [*along((0, 10)), at_angle(10.0, 10.0, 3.0), *along((10, 13))],
        {"AB", "C"},
    ),
    # within 5 degrees of the least turn, not of straight: 11 is as straight as 8, 14 is not
    "8-and-11-degrees": (
        [*along((0, 10)), at_angle(10.0, 4.0, 8.0), at_angle(10.0, 10.0, 11.0)],
        {"AC", "B"},
    ),
    "8-and-14-degrees": (
        [*along((0, 10)), at_angle(10.0, 4.0, 8.0), at_angle(10.0, 10.0, 14.0)],
        {"AB", "C"},
    ),
    "two-strokes-cut-at-one-point": (along((0, 10), (10, 20), (4, 10), (10, 16)), {"AB", "CD"}),
    "chain-of-4-and-a-stroke": (
        along((0, 5), (5, 10), (10, 15), (15, 20), (10, 13)),
        {"ABCD", "E"},
    ),
    "tiny-overlapping-chain-of-4": (
        along((0, 10.1), (10, 10.3), (10.2, 10.5), (10.4, 20)),
        {"AC", "BD"},
    ),
    "stroke-starting-before-the-joint": (along((0, 10), (9.9, 12), (10.1, 20)), {"AC", "B"}),
    "just-outside-a-tie": (along((0, 10), (10, 20), (10.05, 17.03)), {"AB", "C"}),
}


@pytest.mark.parametrize("how", ["right", "left", "down", "up", "turned"])
@pytest.mark.parametrize("row", TIE_ROWS)
def test_a_tie_at_a_joint_goes_to_the_piece_that_carries_the_wall_on(row, how, way):
    walls, runs = TIE_ROWS[row]
    assert grouped(way(placed(walls, how))) == runs
    assert grouped(way(placed(walls, how)), backwards=True) == runs


@pytest.mark.parametrize("how", ["right", "left", "down", "up", "turned"])
def test_the_same_stroke_twice_joins_either_copy(how):
    runs = grouped(placed(along((0, 10), (10, 20), (10, 20)), how))
    assert runs in ({"AB", "C"}, {"AC", "B"})


@pytest.mark.parametrize("how", ["right", "left", "down", "up", "turned"])
def test_a_fork_and_its_mirror_image_join_one_side(how):
    runs = grouped(
        placed([*along((0, 10)), at_angle(10.0, 10.0, 10.0), at_angle(10.0, 10.0, -10.0)], how)
    )
    assert runs in ({"AB", "C"}, {"AC", "B"})


@pytest.mark.parametrize(
    "split, whole",
    [
        (along((0, 10), (10, 20), (10, 16)), along((0, 20), (10, 16))),
        (along((0, 10.1), (10, 10.3), (10.2, 20)), along((0, 20))),
        (
            along((0, 10.07), (10.07, 20.3), (4.13, 10.07), (10.07, 16.71)),
            along((0, 20.3), (4.13, 16.71)),
        ),
        (along((0, 10), (9.9, 12), (10.1, 20)), along((0, 20), (9.9, 12))),
    ],
    ids=["probe-1", "probe-2", "two-strokes-cut-at-one-point", "stroke-starting-before-the-joint"],
)
def test_pieces_meeting_in_a_tie_keep_the_points_of_the_walls_drawn_whole(split, whole):
    assert_points_kept(split, whole)


def assert_points_kept(split: list, whole: list, size: tuple = (40.0, 20.0)) -> None:
    """Every sample point of the walls drawn whole is a sample point of the pieces."""
    got = np.concatenate(list(samples(split, size).values()))
    for wall, points in samples(whole, size).items():
        apart = np.hypot(*(points[:, None, :] - got[None]).transpose(2, 0, 1)).min(axis=1)
        assert apart.max() < 1e-9, wall


def laid_from_joints(walls: list, seed: int, through: bool) -> tuple[list, list]:
    """Each wall over 2 m, by chance, cut at a point with a stroke laid over it from there
    (`through`: across the joint, cut there too); flipped and shuffled. (pieces, drawn whole)."""
    rng = np.random.default_rng([seed, 7])
    cut, whole = [], []
    for wall in walls:
        a, b = np.array(wall[0], float), np.array(wall[1], float)
        if np.hypot(*(b - a)) < 2.0 or rng.random() < 0.5:
            cut.append(wall)
            whole.append(wall)
            continue
        joint = a + (b - a) * rng.uniform(0.2, 0.8)
        ahead, back = (b, a) if rng.random() < 0.5 else (a, b)
        tip = tuple(map(float, joint + (ahead - joint) * rng.uniform(0.2, 0.95)))
        tail = tuple(map(float, joint + (back - joint) * rng.uniform(0.2, 0.95)))
        j = tuple(map(float, joint))
        strokes = [(tail, j), (j, tip)] if through else [(j, tip)]
        whole += [wall, (tail, tip) if through else (j, tip)]
        for p, q in [(wall[0], j), (j, wall[1]), *strokes]:
            cut.append((q, p) if rng.random() < 0.5 else (p, q))
    rng.shuffle(cut)
    return cut, whole


@pytest.mark.parametrize("through", [False, True], ids=["from-the-joint", "through-the-joint"])
@pytest.mark.parametrize("seed", range(5))
def test_a_random_map_with_strokes_laid_from_joints_keeps_the_points_drawn_whole(seed, through):
    split, whole = laid_from_joints([(w.a, w.b) for w in loose_outline(seed).walls], seed, through)
    assert_points_kept(split, whole, size=(70.0, 60.0))


def test_a_stroke_and_a_wall_cut_where_they_cross_are_asked_about_as_drawn_whole():
    # a random map's bottom wall and the stroke across it, both stopping 0.1 m short of the crossing
    whole = loose_outline(401)
    walls = [(w.a, w.b) for w in whole.walls]
    at = crossing(walls[5], walls[8])
    cut = [w for k, w in enumerate(walls) if k not in (5, 8)]
    cut += gap_cut(walls[5], at, 0.1) + gap_cut(walls[8], at, 0.1)
    m = whole.markers
    split = make(size=whole.size_m, walls=cut, a=m.spawn_a, b=m.spawn_b, x=m.objective)
    grid = Grid.from_layout(whole)
    asked = [c.walked_m2 for c in cut_off_ground(split, grid)]
    assert asked == [c.walked_m2 for c in cut_off_ground(whole, grid)] == [60.25]
