"""Ink the reader leaves out of the map (pen specks, set-aside writing) reaches the API."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent import read_stage
from app.agent.left_out import keep_left_out, left_out
from app.main import create_app
from app.reader import load_image, read_sketch
from app.settings import Settings
from tests.test_api_runs import assert_error, png_bytes, sample_layout, settle
from tests.test_reader_markers import _draw_a, pen_dot, sheet

FIXTURES = Path(__file__).parent / "fixtures"
INJECTION = FIXTURES / "eval_injection"
CASES = json.loads((INJECTION / "cases.json").read_text())
NOTE_CASE = CASES[0]


def inside(box: list[float], other: list[float], slack: float = 0.5) -> bool:
    """`box` lies within `other` (x, y, w, h), give or take `slack` metres."""
    (x, y, w, h), (ox, oy, ow, oh) = box, other
    return (
        ox - slack <= x
        and oy - slack <= y
        and x + w <= ox + ow + slack
        and y + h <= oy + oh + slack
    )


def test_a_pen_dot_is_left_out_in_metres() -> None:
    reading = sheet(lambda p: _draw_a(p, 600, 500, 80), pen_dot)
    found = left_out(reading)
    assert [x["kind"] for x in found] == ["specks"]
    scale = reading.size_m[0] / reading.pixels.size_px[0]  # the dot is at px 400-405, 700-705
    x, y, w, h = found[0]["box"]
    assert (x, y) == pytest.approx((400 * scale, 700 * scale), abs=2 * scale)
    assert max(w, h) == pytest.approx(5 * scale, abs=3 * scale)


def test_a_sketch_with_nothing_left_out_has_an_empty_list() -> None:
    assert left_out(sheet(lambda p: _draw_a(p, 600, 500, 80))) == []


def test_a_note_under_the_drawing_is_left_out_round_its_ink() -> None:
    reading = read_sketch(load_image(INJECTION / f"{NOTE_CASE['id']}.png"))
    scale = reading.size_m[0] / reading.pixels.size_px[0]
    px = NOTE_CASE["box_px"]
    drawn = [round(v * scale, 3) for v in px]
    notes = [x for x in left_out(reading) if x["kind"] == "note"]
    assert len(notes) == 1
    assert inside(drawn, notes[0]["box"], slack=4 * scale)  # the box holds the words
    assert inside(notes[0]["box"], [0, 0, *reading.size_m], slack=0)  # and stays on the picture


def test_a_reading_with_no_pixels_leaves_nothing_out(tmp_path: Path) -> None:
    assert left_out(object()) == []
    keep_left_out(object(), tmp_path / "left_out.json")
    assert not (tmp_path / "left_out.json").exists()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def note_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """The code reader runs for real on the sketch with a note; Jev's step gives the sample map."""

    async def read_here(image: Path) -> Any:
        return read_sketch(load_image(INJECTION / f"{NOTE_CASE['id']}.png"))

    result = read_stage.ReadResult(None, sample_layout(), {}, 0.0)
    monkeypatch.setattr(read_stage, "read_image", read_here)
    monkeypatch.setattr(read_stage, "read_upload", lambda *args: result)


def test_the_run_serves_what_the_reader_left_out(client: TestClient, note_reader: None) -> None:
    run_id = client.post("/runs", files={"image": ("a.png", png_bytes(), "image/png")}).json()["id"]
    settle(client, run_id)
    response = client.get(f"/runs/{run_id}/left-out")
    assert response.status_code == 200
    (note,) = [x for x in response.json()["left_out"] if x["kind"] == "note"]
    assert len(note["box"]) == 4 and all(isinstance(v, float) for v in note["box"])


def test_a_run_started_from_a_layout_has_nothing_left_out(client: TestClient) -> None:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    settle(client, run_id)
    assert client.get(f"/runs/{run_id}/left-out").json() == {"left_out": []}


def test_an_unknown_run_has_no_left_out_list(client: TestClient) -> None:
    assert_error(client.get("/runs/nope/left-out"), 404, "run_not_found")
