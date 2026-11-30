"""The size-cap answers of POST /check, as the editor's plain-words messages read them."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from tests.test_api_runs import sample_layout

FIXTURE = Path(__file__).parents[2] / "frontend/src/lib/editor/cap-errors.fixture.json"
CORNERS = [[0, 0], [1, 0], [1, 1]]


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path / "data"))) as client:
        yield client


def cap_answers(client: TestClient) -> dict[str, Any]:
    """One real answer per cap: `{name: {"status": ..., "body": ...}}`."""
    layout = sample_layout()
    cover = {"points": CORNERS, "height": "low"}
    big_cover = {"points": CORNERS * 22, "height": "low"}
    full_cover = {"points": CORNERS * 21 + [[2, 2]], "height": "low"}
    layouts = {
        "walls": {**layout, "walls": [{"a": [0, 0], "b": [1, 1]}] * 151},
        "covers": {**layout, "covers": [cover] * 101},
        "corners_on_one_cover": {**layout, "covers": [big_cover]},
        "cover_corners_in_all": {**layout, "covers": [full_cover] * 7},
        "outside_points": {**layout, "outside": [[1, 1]] * 51},
        "side": {**layout, "size_m": [300, 60]},
    }
    answers = {name: client.post("/check", json={"layout": body}) for name, body in layouts.items()}
    too_large = b'{"layout": "' + b"a" * (1024 * 1024) + b'"}'
    answers["too_large"] = client.post(
        "/check", content=too_large, headers={"content-type": "application/json"}
    )
    return {k: {"status": r.status_code, "body": r.json()} for k, r in answers.items()}


def test_the_frontend_reads_the_caps_answers_as_the_api_words_them(client: TestClient) -> None:
    expected = json.loads(FIXTURE.read_text())
    assert cap_answers(client) == expected, (
        "the API's cap answers changed; the editor's regexes in api-problem.ts read them, "
        "so update them and regenerate cap-errors.fixture.json"
    )
