"""The invisible barrier on an opening the map area closes."""

import math
from pathlib import Path

from app.layout import Layout
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import map_area, open_gaps
from app.scene.build import scene_spec
from app.scene.generators import edge_barrier
from app.scene.themes import THEMES

FIXTURES = Path(__file__).parent / "fixtures"
INDUSTRIAL = THEMES["industrial"]


def paper() -> Layout:
    return Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())


def barriers(layout: Layout):
    return [s for s in scene_spec(layout).primitives if s.name == "barrier"]


def test_a_gap_the_map_area_closes_gets_one_barrier_on_its_closing_line():
    layout = paper()
    grid = Grid.from_layout(layout)
    config = load_config()
    gaps = open_gaps(layout, grid, map_area(layout, grid, config), config["map_area"]["max_gap_m"])
    found = barriers(layout)
    assert len(gaps) == len(found) == 1
    (a, b), box = gaps[0], found[0]
    assert math.isclose(box.size[0], math.dist(a, b), abs_tol=1e-6)
    assert math.isclose(box.center[0], (a[0] + b[0]) / 2, abs_tol=1e-6)
    assert math.isclose(-box.center[1], (a[1] + b[1]) / 2, abs_tol=1e-6)
    assert box.size[2] == INDUSTRIAL.wall_height_m  # as tall as a wall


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


def test_a_too_short_closing_makes_no_shape():
    assert edge_barrier(INDUSTRIAL, (1, 1), (1.01, 1)) == []
