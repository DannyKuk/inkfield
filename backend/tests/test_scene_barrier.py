"""The invisible barrier on an opening the map area closes (open edges: test_border)."""

import math
from pathlib import Path

from app.layout import Layout
from app.rules.border import open_edges
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import map_area, open_gaps
from app.scene.build import scene_spec
from app.scene.generators import edge_barrier
from app.scene.themes import THEMES
from tests.test_map_area import SLANTED, TWO_ROOMS, answered
from tests.test_rules_geometry import make

FIXTURES = Path(__file__).parent / "fixtures"
INDUSTRIAL = THEMES["industrial"]


def paper() -> Layout:
    return Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())


def assert_runs_along(rot_z: float, blender_dir: tuple[float, float]) -> None:
    """The box's long side points along the closing (either way round)."""
    dx, dy = blender_dir
    cross = math.cos(rot_z) * dy - math.sin(rot_z) * dx
    dot = math.cos(rot_z) * dx + math.sin(rot_z) * dy
    assert math.isclose(cross, 0, abs_tol=1e-6) and abs(dot) > 0.99 * math.hypot(dx, dy)


def barriers(layout: Layout):
    """The gaps' barriers: those of the open edges come after them."""
    found = [s for s in scene_spec(layout).primitives if s.name == "barrier"]
    edges = sum(len(e.segments) for e in open_edges(layout))
    return found[: len(found) - edges]


def test_a_gap_the_map_area_closes_gets_one_barrier_on_its_closing_line():
    layout = paper()
    grid = Grid.from_layout(layout)
    config = load_config()
    gaps = open_gaps(layout, grid, ~map_area(layout, grid, config), config["map_area"]["max_gap_m"])
    found = barriers(layout)
    assert len(gaps) == len(found) == 1
    (a, b), box = gaps[0], found[0]
    assert math.isclose(box.size[0], math.dist(a, b), abs_tol=1e-6)
    assert math.isclose(box.center[0], (a[0] + b[0]) / 2, abs_tol=1e-6)
    assert math.isclose(-box.center[1], (a[1] + b[1]) / 2, abs_tol=1e-6)
    assert box.size[2] == INDUSTRIAL.wall_height_m  # as tall as a wall
    assert_runs_along(box.rot_z, (b[0] - a[0], -(b[1] - a[1])))


def test_without_the_outside_answer_nothing_is_closed_so_there_is_no_barrier():
    layout = paper().model_copy(update={"outside": []})
    assert barriers(layout) == []


def test_a_closed_outline_has_no_barrier():
    layout = Layout.model_validate_json((FIXTURES / "digital-sketch.layout.json").read_text())
    assert barriers(layout) == []


def test_the_scene_never_changes_the_layout():
    layout = paper()
    before = layout.model_dump_json()
    scene_spec(layout)
    assert layout.model_dump_json() == before


def test_the_barrier_turns_with_its_closing_whatever_the_direction():
    for a, b in [
        ((1, 1), (4, 1)),
        ((1, 1), (1, 4)),
        ((1, 1), (3, 3)),
        ((3, 3), (1, 1)),
        ((1, 5), (4, 2)),
    ]:
        (box,) = edge_barrier(INDUSTRIAL, a, b)
        assert_runs_along(box.rot_z, (b[0] - a[0], -(b[1] - a[1])))


def test_a_too_short_closing_makes_no_shape():
    assert edge_barrier(INDUSTRIAL, (1, 1), (1.01, 1)) == []


def slanted(**changes) -> Layout:
    return make(**{**SLANTED, **changes})


def test_a_gap_with_ground_outside_gets_a_barrier_only_after_the_answer():
    asked = slanted()
    assert barriers(asked) == []  # no answer: nothing is outside, nothing is closed
    assert len(barriers(answered(asked))) == 1


def test_a_gap_wider_than_the_closing_limit_stays_open_with_no_barrier():
    walls = [*SLANTED["walls"][:2], ((45.0, 36.0), (14.0, 33.0)), SLANTED["walls"][3]]  # 8 m gap
    layout = slanted(walls=walls)
    assert barriers(answered(layout)) == []


def test_a_door_between_rooms_gets_no_barrier():
    assert barriers(make(**TWO_ROOMS)) == []
