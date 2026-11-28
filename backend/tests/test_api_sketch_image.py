"""GET /runs/{id}/sketch.png: the image the reader read lines up with the layout in metres."""

import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.agent import read_stage
from app.main import create_app
from app.reader import DEFAULT_WIDTH_M, load_image, read_sketch
from app.settings import Settings
from tests.test_api_runs import assert_error, sample_layout, settle

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"
WALL_ROW, WALL_FROM, WALL_TO = 300, 400, 1400  # a known wall, in px of the 1500 px wide read


def wall_photo(side: int) -> Image.Image:
    """A white photo `side` px wide with one thick horizontal wall at known pixels."""
    scale = side / 1500
    photo = Image.new("RGB", (side, round(side * 0.6)), "white")
    row = round(WALL_ROW * scale)
    box = (round(WALL_FROM * scale), row - 3, round(WALL_TO * scale), row + 3)
    ImageDraw.Draw(photo).rectangle(box, fill="black")
    return photo


def dark_rows(image: Image.Image, column: int) -> list[int]:
    grey = np.asarray(image.convert("L"))
    return [int(y) for y in np.nonzero(grey[:, column] < 128)[0]]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def real_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """The code reader runs for real (no model); what it asks of Jev is answered with a layout."""

    async def read_here(image: Path) -> Any:
        return read_sketch(load_image(image))

    result = read_stage.ReadResult(None, sample_layout(), {}, 0.0)
    monkeypatch.setattr(read_stage, "read_image", read_here)
    monkeypatch.setattr(read_stage, "read_upload", lambda *args: result)


def png_of(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.mark.parametrize("side", [1500, 3000])  # the second is read at half size
def test_a_wall_is_where_the_picture_shows_it(
    client: TestClient, real_reader: None, side: int
) -> None:
    run_id = client.post("/runs", files={"image": ("a.png", png_of(wall_photo(side)), "image/png")})
    run_id = run_id.json()["id"]
    assert settle(client, run_id)["status"] == "waiting"

    response = client.get(f"/runs/{run_id}/sketch.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    served = Image.open(io.BytesIO(response.content))
    assert served.format == "PNG" and served.size == (1500, 900)

    reading = read_sketch(np.asarray(served))
    (wall,) = reading.walls
    width_m, depth_m = reading.size_m
    assert width_m == DEFAULT_WIDTH_M and depth_m == pytest.approx(width_m * 900 / 1500)
    for _, y_m in (wall.a, wall.b):  # the wall's ends in metres, back to pixels of the picture
        assert y_m / depth_m * served.height == pytest.approx(WALL_ROW + 0.5, abs=1.5)
    assert min(wall.a[0], wall.b[0]) / width_m * served.width == pytest.approx(WALL_FROM, abs=6)
    assert max(wall.a[0], wall.b[0]) / width_m * served.width == pytest.approx(WALL_TO, abs=6)
    middle = round((WALL_FROM + WALL_TO) / 2)
    rows = dark_rows(served, middle)  # a photo read at half size is blurred by a row
    assert (rows[0] + rows[-1]) / 2 == pytest.approx(WALL_ROW, abs=0.5)
    assert 3 <= len(rows) <= 7


def test_the_walls_of_the_digital_sample_lie_on_ink_in_the_picture(tmp_path: Path) -> None:
    reading = read_sketch(load_image(SAMPLES / "digital-sketch.png"))
    path = tmp_path / "sketch.png"
    read_stage.keep_image(reading, path)
    grey = np.asarray(Image.open(path).convert("L"))
    height, width = grey.shape
    to_px = np.array([width / reading.size_m[0], height / reading.size_m[1]])
    assert reading.walls
    for wall in reading.walls:  # a dashed wall has gaps, so look a few px round each point
        a, b = np.array(wall.a) * to_px, np.array(wall.b) * to_px
        points = [a + (b - a) * t for t in np.linspace(0.05, 0.95, 19)]
        on_ink = [
            grey[max(0, int(y) - 4) : int(y) + 5, max(0, int(x) - 4) : int(x) + 5].min() < 128
            for x, y in points
        ]
        assert sum(on_ink) >= 0.6 * len(on_ink), f"the wall {wall} is not on ink in the picture"


def test_the_stored_picture_has_no_metadata(
    client: TestClient, settings: Settings, real_reader: None
) -> None:
    photo = wall_photo(1500)
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (52.0, 31.0, 0.0)}
    raw = io.BytesIO()
    photo.save(raw, "JPEG", exif=exif)
    run_id = client.post("/runs", files={"image": ("a.jpg", raw.getvalue(), "image/jpeg")})
    run_id = run_id.json()["id"]
    settle(client, run_id)

    served = Image.open(io.BytesIO(client.get(f"/runs/{run_id}/sketch.png").content))
    assert not served.getexif() and not served.info
    (kept,) = (settings.run_files_dir / run_id).glob("sketch.png")
    assert b"Exif" not in kept.read_bytes() and b"GPS" not in kept.read_bytes()


def test_a_run_started_from_a_layout_has_no_picture(client: TestClient) -> None:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    settle(client, run_id)
    assert_error(client.get(f"/runs/{run_id}/sketch.png"), 404, "not_found")


def test_an_unknown_run_has_no_picture(client: TestClient) -> None:
    assert_error(client.get("/runs/nope/sketch.png"), 404, "run_not_found")
