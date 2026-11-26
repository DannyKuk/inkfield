"""One definition of the map area: rules and bots cut the walk grid the same way."""

import numpy as np

from app.bots import Arena
from app.rules.base import RuleContext
from app.rules.grid import Grid
from app.rules.map_area import map_area
from app.rules.paths import distance_field
from tests.test_rules_geometry import make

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
