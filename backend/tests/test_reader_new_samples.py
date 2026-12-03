"""The whiteboard photo and the tablet sketch read back to the arena they were drawn from."""

import json
from math import hypot
from pathlib import Path

import numpy as np
import pytest

from app.layout import Layout
from app.llm.decision import DecisionClient
from app.reader import load_image, read_sketch
from app.reader.markers import read_markers
from scripts import make_samples
from tests.test_llm_factory import settings

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"
FIXTURES = Path(__file__).parent / "fixtures"
TRUTH = {"tablet-sketch": "arena.layout.json", "whiteboard-sketch": "whiteboard-sketch.layout.json"}
NEAR_M = 1.2  # a drawn line within this of the truth counts as found


def along(walls, step=0.5) -> list[tuple[float, float]]:
    points = []
    for w in walls:
        (ax, ay), (bx, by) = w.a, w.b
        n = max(1, int(hypot(bx - ax, by - ay) / step))
        points += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n + 1)]
    return points


def share_near(points, walls) -> float:
    """Share of `points` within NEAR_M of some wall."""
    if not walls:
        return 0.0
    a = np.array([(w.a, w.b) for w in walls], float)
    near = 0
    for px, py in points:
        d = a[:, 1] - a[:, 0]
        t = np.clip(
            ((px - a[:, 0, 0]) * d[:, 0] + (py - a[:, 0, 1]) * d[:, 1]) / (d**2).sum(1).clip(1e-9),
            0,
            1,
        )
        dist = np.hypot(a[:, 0, 0] + t * d[:, 0] - px, a[:, 0, 1] + t * d[:, 1] - py)
        near += dist.min() <= NEAR_M
    return near / len(points)


def centre(cover) -> tuple[float, float]:
    xs, ys = zip(*cover.points, strict=True)
    return sum(xs) / len(xs), sum(ys) / len(ys)


@pytest.fixture(scope="module", params=sorted(TRUTH))
def read(request) -> tuple[Layout, Layout]:
    name = request.param
    reading = read_sketch(load_image(SAMPLES / f"{name}.png"))
    layout = read_markers(reading, DecisionClient(settings(), ledger=None))
    assert isinstance(layout, Layout)
    return layout, Layout.model_validate_json((FIXTURES / TRUTH[name]).read_text())


def test_the_walls_read_are_the_walls_drawn(read) -> None:
    layout, truth = read
    assert share_near(along(truth.walls), layout.walls) > 0.97  # nothing drawn is missed
    assert share_near(along(layout.walls), truth.walls) > 0.97  # nothing else is read as a wall


def test_each_cover_is_found_once_with_its_height(read) -> None:
    layout, truth = read
    assert len(layout.covers) == len(truth.covers)
    for want in truth.covers:
        cx, cy = centre(want)
        found = [c for c in layout.covers if hypot(centre(c)[0] - cx, centre(c)[1] - cy) < 1.5]
        assert [c.height for c in found] == [want.height]


def test_a_b_and_x_are_where_the_letters_are(read) -> None:
    layout, truth = read
    for key in ("spawn_a", "spawn_b", "objective"):
        got, want = getattr(layout.markers, key), getattr(truth.markers, key)
        assert hypot(got[0] - want[0], got[1] - want[1]) < 1.5, key


def test_the_pictures_are_what_the_generator_draws_from_the_seed() -> None:
    made = make_samples.make(json.loads(make_samples.TRUTH.read_text()))
    for key, name in (("whiteboard", "whiteboard-sketch"), ("tablet", "tablet-sketch")):
        assert np.array_equal(made[key], load_image(SAMPLES / f"{name}.png", max_side=2000))
    assert made["whiteboard_truth"] == json.loads(
        (FIXTURES / TRUTH["whiteboard-sketch"]).read_text()
    )
