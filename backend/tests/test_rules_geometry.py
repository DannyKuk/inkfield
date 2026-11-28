"""Grid, line of sight, walking distances: small hand-built layouts (metres, y down)."""

import math
from pathlib import Path

import numpy as np
import pytest

from app.layout import Layout
from app.rules.grid import Grid
from app.rules.paths import (
    components,
    distance_field,
    field_at,
    reachable,
    reachable_mask,
    shortest_path,
    walk_distance,
)
from app.rules.sight import Sight
from tests.timing import best_cpu_seconds, reference_seconds

FIXTURES = Path(__file__).parent / "fixtures"


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def make(size=(10.0, 10.0), walls=(), covers=(), a=(1.0, 1.0), b=(9.0, 9.0), x=(5.0, 5.0)):
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": list(size),
            "walls": [{"a": list(p), "b": list(q)} for p, q in walls],
            "covers": [{"points": pts, "height": h} for pts, h in covers],
            "markers": {"spawn_a": list(a), "spawn_b": list(b), "objective": list(x)},
        }
    )


def grid_of(layout) -> Grid:
    return Grid.from_layout(layout)


# --- grid -------------------------------------------------------------------------------------


def test_empty_map_is_all_walkable():
    grid = grid_of(make())
    assert grid.shape == (20, 20)
    assert not grid.blocked.any()


def test_partial_last_cell_counts():
    assert grid_of(make(size=(10.2, 3.1), a=(1, 1), b=(2, 2), x=(3, 3))).shape == (7, 21)


def test_wall_between_cell_centres_blocks_two_rows():
    # y = 5.0 is a cell edge: the 0.4 m wall (4.8..5.2) overlaps rows 9 and 10
    grid = grid_of(make(walls=[((0, 5.0), (10, 5.0))]))
    assert grid.blocked[9].all() and grid.blocked[10].all()
    assert grid.blocked.sum() == 2 * 20


def test_wall_on_a_cell_centre_blocks_one_row():
    # y = 5.25 (row 10 centre): 5.05..5.45 stays inside row 10
    grid = grid_of(make(walls=[((0, 5.25), (10, 5.25))]))
    assert grid.blocked[10].all()
    assert grid.blocked.sum() == 20


@pytest.mark.parametrize("y", [5.0, 5.1, 5.25, 5.3, 5.49])
def test_no_wall_position_leaks(y):
    # a full-width wall seals the map whatever its offset against the grid
    layout = make(walls=[((0, y), (10, y))], a=(1, 1), b=(9, 9))
    assert not reachable(grid_of(layout), (1, 1), (9, 9))


@pytest.mark.parametrize("end", [(10, 10), (10, 7), (7, 10), (10, 3)])
def test_slanted_wall_leaks_nowhere(end):
    # corner to corner on a slant; the two sides stay apart even where cells touch at a corner
    grid = grid_of(make(walls=[((0, 0), end)]))
    labels, count = components(grid)
    assert count == 2


def test_low_and_full_cover_both_block_movement():
    layout = make(covers=[(rect(2, 2, 4, 4), "low"), (rect(6, 6, 7, 8), "full")])
    grid = grid_of(layout)
    assert grid.blocked[4:8, 4:8].all()  # the 2 x 2 m low cover is exactly 4 x 4 cells
    assert grid.blocked[12:16, 12:14].all()  # the full cover
    assert grid.blocked.sum() == 16 + 8  # touching edges don't block the neighbours


def test_cover_smaller_than_a_cell_blocks_its_cell():
    grid = grid_of(make(covers=[(rect(2.1, 2.1, 2.3, 2.3), "low")]))
    assert grid.blocked.sum() == 1 and grid.blocked[4, 4]


def test_cover_thin_diagonal_blocks_a_closed_line_of_cells():
    triangle = [[0, 0], [10, 10], [0, 10]]
    grid = grid_of(make(covers=[(triangle, "full")]))
    assert grid.blocked[19, 0] and grid.blocked[0, 0] and not grid.blocked[0, 19]


def test_no_corner_cutting():
    # free cells (0,0) and (1,1) touch only at a corner: no move between them
    blocked = np.array([[False, True], [True, False]])
    grid = Grid((1.0, 1.0), 0.5, blocked)
    assert not reachable(grid, (0.25, 0.25), (0.75, 0.75))
    _, count = components(grid)
    assert count == 2


def test_diagonal_allowed_when_both_sides_free():
    grid = Grid((1.0, 1.0), 0.5, np.zeros((2, 2), bool))
    assert walk_distance(grid, (0.25, 0.25), (0.75, 0.75)) == pytest.approx(0.5 * math.sqrt(2))


def test_diagonal_blocked_by_one_neighbour():
    blocked = np.array([[False, True], [False, False]])
    grid = Grid((1.0, 1.0), 0.5, blocked)
    assert walk_distance(grid, (0.25, 0.25), (0.25, 0.75)) == pytest.approx(0.5)
    assert walk_distance(grid, (0.25, 0.25), (0.75, 0.75)) == pytest.approx(
        1.0
    )  # around, not across


def test_nearest_walkable_moves_a_marker_off_a_wall():
    grid = grid_of(make(walls=[((0, 5.25), (10, 5.25))]))
    cell = grid.nearest_walkable((5.0, 5.25))
    assert cell is not None and not grid.blocked[cell]
    assert grid.nearest_walkable((5.0, 5.25), max_dist_m=0.1) is None


def test_cell_of_and_centre_of():
    grid = grid_of(make())
    assert grid.cell_of((0.0, 0.0)) == (0, 0)
    assert grid.cell_of((10.0, 10.0)) == (19, 19)  # the far edge belongs to the last cell
    assert grid.centre_of((2, 3)) == (1.75, 1.25)


# --- distances and reachability -----------------------------------------------------------------


def corridor():
    # 20 x 4 m, a wall along y = 1 and y = 3
    return make(
        size=(20.0, 4.0),
        walls=[((0, 1), (20, 1)), ((0, 3), (20, 3))],
        a=(1, 2),
        b=(19, 2),
        x=(10, 2),
    )


def test_corridor_distance_is_its_length():
    grid = grid_of(corridor())
    assert grid.blocked.sum() > 0
    assert walk_distance(grid, (1.25, 2.25), (19.25, 2.25)) == pytest.approx(18.0)


def test_distances_are_float64_and_zero_at_the_source():
    grid = grid_of(corridor())
    field = distance_field(grid, (1.25, 1.75))
    assert field.dtype == np.float64
    assert field_at(grid, field, (1.25, 1.75)) == 0.0
    assert field_at(grid, field, (1.75, 1.75)) == pytest.approx(0.5)


def test_open_room_distance_is_octile():
    grid = grid_of(make())
    assert walk_distance(grid, (0.25, 0.25), (5.25, 5.25)) == pytest.approx(5 * math.sqrt(2))
    assert walk_distance(grid, (0.25, 0.25), (5.25, 0.25)) == pytest.approx(5.0)
    # 3 across, 1 down: one diagonal and two straight
    assert walk_distance(grid, (0.25, 0.25), (1.75, 0.75)) == pytest.approx(
        0.5 * math.sqrt(2) + 1.0
    )


def door_wall(door=(4.0, 6.0)):
    return make(walls=[((5, 0), (5, door[0])), ((5, door[1]), (5, 10))], a=(1, 5), b=(9, 5))


def test_wall_with_a_door_gap_forces_the_detour():
    grid = grid_of(door_wall())
    through_door = walk_distance(grid, (1.25, 5.25), (9.25, 5.25))
    assert through_door == pytest.approx(8.0)  # straight through the gap
    around = walk_distance(grid, (1.25, 1.25), (9.25, 1.25))
    straight = 8.0
    assert straight + 3.0 < around < 1.09 * (2 * math.hypot(4, 4))  # via the door, near 11.3 m


def test_closing_the_door_makes_it_unreachable():
    grid = grid_of(door_wall())
    assert reachable(grid, (1.25, 1.25), (9.25, 1.25))
    plug = np.zeros(grid.shape, bool)
    plug[8:12, 9:11] = True
    closed = grid.with_blocked(plug)
    assert not reachable(closed, (1.25, 1.25), (9.25, 1.25))
    assert walk_distance(closed, (1.25, 1.25), (9.25, 1.25)) == math.inf
    assert not grid.blocked[8:12, 9:11].all()  # the original is untouched


def sealed_room():
    walls = [((3, 3), (7, 3)), ((7, 3), (7, 7)), ((7, 7), (3, 7)), ((3, 7), (3, 3))]
    return make(walls=walls, a=(1, 1), b=(9, 9), x=(5, 5))


def test_sealed_room_is_unreachable():
    grid = grid_of(sealed_room())
    assert walk_distance(grid, (1, 1), (5, 5)) == math.inf
    assert not reachable(grid, (1, 1), (5, 5))
    assert reachable(grid, (1, 1), (9, 9))
    mask = reachable_mask(grid, (1, 1))
    assert mask[grid.cell_of((9, 9))] and not mask[grid.cell_of((5, 5))]


def test_components_label_the_areas():
    grid = grid_of(sealed_room())
    labels, count = components(grid)
    assert count == 2
    assert labels[grid.cell_of((1, 1))] == labels[grid.cell_of((9, 9))]
    assert labels[grid.cell_of((1, 1))] != labels[grid.cell_of((5, 5))]
    assert (labels[grid.blocked] == -1).all() and (labels[~grid.blocked] >= 0).all()


def test_marker_on_a_wall_edge_still_has_distances():
    grid = grid_of(corridor())
    assert walk_distance(grid, (1.0, 1.1), (19.25, 2.25)) == pytest.approx(18.0, abs=1.0)


def test_marker_walled_into_a_block_reaches_nothing():
    layout = make(covers=[(rect(2, 2, 8, 8), "full")])
    grid = grid_of(layout)
    assert not np.isfinite(distance_field(grid, (5, 5))).any()
    assert walk_distance(grid, (1, 1), (5, 5)) == math.inf
    assert shortest_path(grid, (1, 1), (5, 5)) is None


def test_no_sources_reach_nothing():
    grid = grid_of(make())
    field = distance_field(grid, [])
    assert field.shape == grid.shape and np.isinf(field).all()


def test_several_sources_give_the_nearest():
    grid = grid_of(corridor())
    field = distance_field(grid, [(1.25, 2.25), (19.25, 2.25)])
    assert field_at(grid, field, (10.25, 2.25)) == pytest.approx(9.0)
    assert field_at(grid, field, (1.25, 2.25)) == 0.0


def test_limit_cuts_the_field():
    grid = grid_of(corridor())
    field = distance_field(grid, (1.25, 2.25), limit_m=5.0)
    assert np.isfinite(field_at(grid, field, (6.25, 2.25)))
    assert not np.isfinite(field_at(grid, field, (7.25, 2.25)))


def test_shortest_path_runs_through_the_door():
    layout = door_wall()
    grid = grid_of(layout)
    path = shortest_path(grid, (1.25, 1.25), (9.25, 1.25))
    assert path is not None and path.dtype == np.float64
    assert tuple(path[0]) == (1.25, 1.25) and tuple(path[-1]) == (9.25, 1.25)
    length = float(np.hypot(*np.diff(path, axis=0).T).sum())
    assert length == pytest.approx(walk_distance(grid, (1.25, 1.25), (9.25, 1.25)))
    crossing = path[np.abs(path[:, 0] - 5.25) < 0.3]
    assert crossing.size and (crossing[:, 1] > 4.0).all() and (crossing[:, 1] < 6.0).all()
    assert shortest_path(grid_of(sealed_room()), (1, 1), (5, 5)) is None


# --- line of sight -------------------------------------------------------------------------------


def sight_of(**kwargs) -> Sight:
    return Sight.exact(make(**kwargs))  # raw points: the geometry tests aim at exact edges


def test_open_ground_sees_everything():
    assert sight_of().visible((1, 1), (9, 9))


def test_a_wall_blocks_sight():
    sight = sight_of(walls=[((5, 0), (5, 10))])
    assert not sight.visible((1, 5), (9, 5))
    assert sight.visible((1, 5), (4, 9))  # same side


def test_sight_through_a_door_gap():
    sight = sight_of(walls=[((5, 0), (5, 4)), ((5, 6), (5, 10))])
    assert sight.visible((1, 5), (9, 5))  # straight through
    assert sight.visible((1, 3), (9, 7))  # slanted through the middle of the gap
    assert not sight.visible((1, 1), (9, 1))  # beside the gap
    assert sight.visible((1, 2), (9, 8))  # crosses x = 5 at y = 5, inside the gap
    assert not sight.visible((1, 1), (9, 7))  # crosses x = 5 at y = 4, on the wall


def test_sight_grazing_a_wall_end():
    sight = sight_of(walls=[((5, 0), (5, 4))])  # the wall is 0.4 m thick, rounded end at y = 4.2
    assert sight.visible((1, 4.3), (9, 4.3))  # clears the end by 0.1 m
    assert not sight.visible((1, 4.1), (9, 4.1))  # clips the end
    assert not sight.visible((1, 4.19), (9, 4.19))
    assert sight.visible((1, 4.21), (9, 4.21))


def test_sight_grazing_a_wall_side_uses_the_thickness():
    sight = sight_of(walls=[((0, 5), (10, 5))])
    assert not sight.visible((1, 4.85), (9, 4.85))  # runs along the wall's face, inside 0.2 m
    assert sight.visible((1, 4.75), (9, 4.75))


def test_low_cover_does_not_block_sight_full_cover_does():
    box = rect(4, 4, 6, 6)
    low = sight_of(covers=[(box, "low")])
    full = sight_of(covers=[(box, "full")])
    assert low.visible((1, 5), (9, 5))
    assert not full.visible((1, 5), (9, 5))
    assert full.visible((1, 3), (9, 3))  # beside it
    assert full.visible((1, 5), (3.9, 5))  # in front of it, not through it


def test_sight_grazing_a_cover_corner():
    full = sight_of(covers=[(rect(4, 4, 6, 6), "full")])
    # a line y = x - 2 touches only the corner (6, 4); the cover lies above it
    assert not full.visible((4, 2), (9, 7))  # touches the corner exactly
    assert full.visible((4, 1.98), (9, 6.98))  # 0.02 m clear of the corner
    assert not full.visible((4, 2.02), (9, 7.02))  # 0.02 m through the corner


def test_sight_along_a_cover_side_and_through_its_diagonal():
    full = sight_of(covers=[(rect(4, 4, 6, 6), "full")])
    assert not full.visible((1, 4), (9, 4))  # runs along the top side: touching blocks
    assert not full.visible((3, 3), (7, 7))  # corner to corner through the middle


def test_a_point_inside_a_full_cover_is_walled_in():
    full = sight_of(covers=[(rect(4, 4, 6, 6), "full")])
    assert not full.visible((5, 5), (9, 9))
    assert not full.visible((9, 9), (5, 5))
    low = sight_of(covers=[(rect(4, 4, 6, 6), "low")])
    assert low.visible((5, 5), (9, 9))


def test_a_marker_on_a_wall_edge_sees_like_it_walks():
    layout = make(walls=[((0, 5), (10, 5))])
    # raw points: the marker sits inside the wall, so it sees nothing
    assert not Sight.exact(layout).visible((5, 4.85), (5, 1))
    # snapped like the walking code: it stands in the nearest free cell and sees its side
    sight = Sight.from_layout(layout)
    assert sight.visible((5, 4.85), (5, 1))
    assert sight.visible((5, 1), (5, 4.85))
    assert not sight.visible((5, 4.85), (5, 9))  # the wall still blocks the far side
    grid = grid_of(layout)
    assert grid.standing_point((5, 4.85)) is not None
    assert walk_distance(grid, (5, 4.85), (5, 1)) < math.inf
    assert sight.visible_cells((5, 4.85))[grid.cell_of((5, 1))]


def test_a_marker_inside_a_full_cover_stands_outside_it():
    layout = make(covers=[(rect(4, 4, 6, 6), "full")])
    # drawn 0.2 m inside the edge: it stands in the nearest free cell, outside the cover
    assert Sight.from_layout(layout).visible((5.8, 5), (9, 9))
    assert not Sight.exact(layout).visible((5.8, 5), (9, 9))


def test_a_marker_with_no_free_cell_near_sees_nothing():
    layout = make(covers=[(rect(0, 0, 10, 10), "full")])
    sight = Sight.from_layout(layout)
    assert not sight.visible((5, 5), (6, 6))
    assert not sight.visible_from((5, 5), np.array([[6.0, 6.0]])).any()


# U-shaped full cover, open at the top: arms x 2..4 and 6..8, base y 6..8, notch x 4..6 y 2..6
U_COVER = [[2, 2], [4, 2], [4, 6], [6, 6], [6, 2], [8, 2], [8, 8], [2, 8]]


def test_u_cover_sight_down_the_notch_is_clear_across_the_arms_is_blocked():
    sight = sight_of(covers=[(U_COVER, "full")])
    assert sight.visible((5, 0.5), (5, 5.5))  # straight down the notch
    assert sight.visible((4.2, 4), (5.8, 4))  # across the notch, between the arms
    assert sight.visible((4.5, 0.5), (5.5, 5.5))
    assert not sight.visible((1, 3), (9, 3))  # across both arms
    assert not sight.visible((1, 3), (5, 3))  # through the left arm into the notch
    assert not sight.visible((5, 5), (5, 9))  # out through the base
    assert not sight.visible((5, 5), (3, 3))  # into the left arm


def test_u_cover_notch_cells_stay_walkable():
    layout = make(covers=[(U_COVER, "full")], a=(1, 1), x=(5, 4))
    grid = grid_of(layout)
    assert not grid.blocked[4:12, 8:12].any()  # notch cells (x 4..6, y 2..6)
    assert grid.blocked[4:16, 4:8].all() and grid.blocked[4:16, 12:16].all()  # the arms
    assert grid.blocked[12:16, 4:16].all()  # the base
    assert walk_distance(grid, (1.25, 1.25), (5.25, 5.25)) < math.inf  # in through the top
    labels, count = components(grid)
    assert count == 1


DIAMOND = [[5, 3], [7, 5], [5, 7], [3, 5]]  # a full cover turned 45 degrees (bounding box 3..7)


def test_rotated_cover_blocks_its_shape_not_its_bounding_box():
    sight = sight_of(covers=[(DIAMOND, "full")])
    # lines x + y = c run parallel to the lower-left edge, which is x + y = 8
    assert sight.visible((2, 4.5), (4.5, 2))  # c = 6.5: crosses the bounding box corner, clear
    assert sight.visible((2, 5.8), (5.8, 2))  # c = 7.8: 0.14 m clear of the edge
    assert not sight.visible((2, 6.2), (6.2, 2))  # c = 8.2: cuts the edge
    assert not sight.visible((1, 5), (9, 5))  # through the middle
    assert sight.visible((1, 2.9), (9, 2.9))  # above the top corner


def test_rotated_cover_grid_follows_the_shape():
    grid = grid_of(make(covers=[(DIAMOND, "full")]))
    assert grid.blocked[10, 10] and grid.blocked[6, 9]  # middle, top corner
    assert not grid.blocked[6, 6] and not grid.blocked[13, 13]  # bounding box corners
    assert not grid.blocked[6, 13] and not grid.blocked[13, 6]


def test_sight_is_symmetric_and_vectorised():
    rng = np.random.default_rng(7)
    layout = make(
        walls=[((5, 0), (5, 4)), ((2, 8), (8, 8)), ((7, 5), (9, 3))],
        covers=[(rect(2, 2, 3, 4), "full"), (rect(6, 6, 7, 7), "low")],
    )
    sight = Sight.from_layout(layout)
    grid = sight.grid
    points = rng.uniform(0, 10, size=(2000, 2))
    in_blocked = [bool(grid.blocked[grid.cell_of((p[0], p[1]))]) for p in points]
    on_purpose = points[in_blocked]
    assert len(on_purpose) > 100  # plenty of targets drawn on walls and covers
    points = points[:150]
    points = np.vstack([points, on_purpose[:150]])
    origin = (1.0, 5.0)
    many = sight.visible_from(origin, points)
    for p, seen in zip(points, many, strict=True):
        assert sight.visible(origin, tuple(p)) == seen
        assert sight.visible(tuple(p), origin) == seen
    assert many.any() and not many.all()


def test_visible_from_snaps_targets_on_a_wall_face():
    layout = make(walls=[((0, 5), (10, 5))])
    sight = Sight.from_layout(layout)
    assert sight.visible((5, 1), (5, 4.85))
    assert sight.visible_from((5, 1), np.array([[5.0, 4.85], [5.0, 5.15]])).tolist() == [
        True,
        False,
    ]
    assert not Sight.exact(layout).visible_from((5, 1), np.array([[5.0, 4.85]])).any()
    sealed = Sight.from_layout(make(covers=[(rect(0, 0, 10, 10), "full")]))
    assert not sealed.visible_from((1, 1), np.array([[5.0, 5.0]])).any()


def test_visible_cells_matches_the_wall():
    layout = make(walls=[((5, 0), (5, 10))])
    grid = grid_of(layout)
    seen = Sight.from_layout(layout).visible_cells((1.25, 5.25), grid)
    assert seen.shape == grid.shape
    assert seen[:, :9].all() and not seen[:, 11:].any()


# --- speed on the sample fixtures ------------------------------------------------------------


@pytest.mark.parametrize("name, limit", [("digital-sketch", 12), ("paper-sketch", 18)])
def test_grid_fields_and_sight_are_fast_on_the_samples(name, limit):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    marks = layout.markers

    def run(_):
        for _ in range(5):  # a longer run: the speed of one is a few ms, too short to time well
            grid = Grid.from_layout(layout)
            fields = [
                distance_field(grid, p) for p in (marks.spawn_a, marks.spawn_b, marks.objective)
            ]
            seen = Sight.from_layout(layout, grid).visible_cells(marks.spawn_a)
        return grid, fields, seen

    seconds, (grid, fields, seen) = best_cpu_seconds(run, lambda: None, runs=3)
    print(f"\n{name}: grid, 3 fields, 1 sight map on {grid.shape}, x5: {seconds * 1000:.0f} ms")
    # idle: about 6x and 9x a fixed Python workload run just now
    assert seconds < limit * reference_seconds()
    assert all(f.dtype == np.float64 for f in fields) and seen.any()
