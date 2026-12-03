"""The check results carry the lines where the scene stands its invisible wall."""

import math
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agent.check_stage import check_layout
from app.layout import Layout
from app.main import create_app
from app.rules.border import open_edges
from app.scene.build import scene_spec
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())


def drawn(layout: Layout):
    """The scene's barrier boxes."""
    return [s for s in scene_spec(layout).primitives if s.name == "barrier"]


def test_the_paper_sketch_has_the_barriers_its_scene_has() -> None:
    layout = load("paper-sketch")
    barriers = check_layout(layout.model_dump(mode="json"))["barriers"]
    boxes = drawn(layout)
    assert len(barriers) == len(boxes) >= 3
    assert sum(len(e.segments) for e in open_edges(layout)) <= len(barriers)
    # the same lines: each box lies on a line, with the line's length and middle
    for (a, b), box in zip(barriers, boxes, strict=True):
        assert math.isclose(box.size[0], math.dist(a, b), abs_tol=1e-6)
        assert math.isclose(box.center[0], (a[0] + b[0]) / 2, abs_tol=1e-6)
        assert math.isclose(-box.center[1], (a[1] + b[1]) / 2, abs_tol=1e-6)


def test_a_closed_outline_has_no_barriers() -> None:
    layout = load("digital-sketch")
    assert check_layout(layout.model_dump(mode="json"))["barriers"] == []


def test_the_barriers_are_json_pairs_of_points() -> None:
    barriers = check_layout(load("paper-sketch").model_dump(mode="json"))["barriers"]
    for line in barriers:
        assert len(line) == 2 and all(len(p) == 2 for p in line)
        assert all(isinstance(v, float) for p in line for v in p)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path / "data"))) as client:
        yield client


@pytest.mark.real_stages
def test_post_check_answers_with_the_barriers(client: TestClient) -> None:
    layout = load("paper-sketch")
    response = client.post("/check", json={"layout": layout.model_dump(mode="json")})
    assert response.status_code == 200
    body = response.json()
    assert len(body["barriers"]) == len(drawn(layout))
    assert all(len(line) == 2 for line in body["barriers"])
    assert {"passed", "rules", "barriers"} <= body.keys()


def test_a_check_without_barriers_in_the_run_still_answers_an_empty_list(
    client: TestClient,
) -> None:
    from app.api.results import LayoutCheckOut

    assert LayoutCheckOut(passed=True, rules=[]).barriers == []
