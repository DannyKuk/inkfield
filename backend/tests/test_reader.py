"""Sketch reader (#49): the spike's code reader on the metre layout. No model is called."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.layout import Layout, Markers
from app.reader import DEFAULT_WIDTH_M, load_image, read_sketch
from app.reader.ink import dilate
from app.reader.sketch import Reading

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"


@pytest.fixture(scope="module")
def digital() -> np.ndarray:
    return load_image(SAMPLES / "digital-sketch.png")


@pytest.fixture(scope="module")
def digital_reading(digital: np.ndarray) -> Reading:
    return read_sketch(digital)


def _rasterise(reading: Reading, line_px: int = 3) -> np.ndarray:
    """The traced walls and cover outlines, drawn `line_px` wide on an image-sized mask."""
    width_px, height_px = reading.pixels.size_px
    scale = reading.size_m[0] / width_px

    def px(p: tuple[float, float]) -> tuple[float, float]:
        return p[0] / scale - 0.5, p[1] / scale - 0.5  # back to pixel centres

    canvas = Image.new("L", (width_px, height_px), 0)
    draw = ImageDraw.Draw(canvas)
    for wall in reading.walls:
        draw.line([px(wall.a), px(wall.b)], fill=255, width=line_px)
    for cover in reading.covers:
        pts = [px(p) for p in cover.points]
        draw.line([*pts, pts[0]], fill=255, width=line_px)
    return np.asarray(canvas) > 0


def f1_against_ink(reading: Reading) -> dict[str, float]:
    """The spike's metric: precision and recall over pixels, within a small tolerance.

    Precision: share of the drawn traced lines that lie within `tol` px of ink.
    Recall: share of the ink within `tol` px of a traced line. Ink under the unlabelled marker
    blobs (letters, which are not walls) is left out of the ink side.
    """
    ink = reading.pixels.ink
    height_px, width_px = ink.shape
    tol = max(3, round(max(width_px, height_px) / 120))
    scale = reading.size_m[0] / width_px
    blobs = Image.new("L", (width_px, height_px), 0)
    draw = ImageDraw.Draw(blobs)
    for x, y, r in reading.marker_candidates:
        cx, cy, rad = x / scale - 0.5, y / scale - 0.5, max(r / scale, 8) * 1.4
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=255)
    ink = ink & ~(np.asarray(blobs) > 0)
    traced = _rasterise(reading)
    precision = (traced & dilate(ink, tol)).sum() / max(1, traced.sum())
    recall = (ink & dilate(traced, tol)).sum() / max(1, ink.sum())
    f1 = 2 * precision * recall / max(1e-9, precision + recall)
    return {"precision": float(precision), "recall": float(recall), "f1": float(f1)}


def test_digital_sample_f1_against_the_ink(digital_reading: Reading) -> None:
    score = f1_against_ink(digital_reading)
    assert score["f1"] >= 0.95, score


def test_digital_sample_finds_the_same_things_as_the_spike(digital_reading: Reading) -> None:
    assert len(digital_reading.walls) == 27  # spike: 27 wall segments, 4 closed shapes
    assert len(digital_reading.covers) == 4
    assert digital_reading.pixels.dropped_parts == 0


def test_markers_are_not_invented(digital_reading: Reading) -> None:
    """The reader does not know A, B and X: no Layout until the caller supplies them."""
    assert digital_reading.markers_confirmed is False
    assert not hasattr(digital_reading, "layout")


def test_reading_becomes_a_valid_layout_once_markers_are_known(digital_reading: Reading) -> None:
    markers = Markers(spawn_a=(10.0, 10.0), spawn_b=(70.0, 30.0), objective=(40.0, 20.0))
    layout = digital_reading.to_layout(markers)
    again = Layout.model_validate_json(layout.model_dump_json())
    assert again == layout
    assert again.markers == markers
    assert all(c.height in ("low", "full") for c in again.covers)


def test_default_width_is_80_m_and_depth_follows_the_aspect(digital: np.ndarray) -> None:
    layout = read_sketch(digital)
    height_px, width_px = digital.shape[:2]
    assert DEFAULT_WIDTH_M == 80.0
    assert layout.size_m[0] == 80.0
    assert layout.size_m[1] == pytest.approx(80.0 * height_px / width_px, abs=0.01)


def test_other_width_scales_every_point_proportionally(digital: np.ndarray) -> None:
    base, wide = read_sketch(digital, 80.0), read_sketch(digital, 160.0)
    assert wide.size_m[0] == 160.0
    assert wide.size_m[1] == pytest.approx(2 * base.size_m[1], abs=0.01)
    assert len(wide.walls) == len(base.walls)
    for a, b in zip(base.walls, wide.walls, strict=True):
        assert b.a == pytest.approx((2 * a.a[0], 2 * a.a[1]), abs=0.01)
        assert b.b == pytest.approx((2 * a.b[0], 2 * a.b[1]), abs=0.01)


def test_y_points_down_and_origin_is_top_left() -> None:
    """A bar near the top-left of a blank page reads as a wall near the top-left, small x and y."""
    page = np.full((300, 600), 255, np.uint8)
    page[40:44, 60:300] = 0  # horizontal stroke: y about 42 px, x from 60 to 300 px
    layout = read_sketch(page, width_m=60.0)  # 0.1 m per pixel
    assert layout.size_m == (60.0, 30.0)
    xs = [p[0] for w in layout.walls for p in (w.a, w.b)]
    ys = [p[1] for w in layout.walls for p in (w.a, w.b)]
    assert min(xs) == pytest.approx(6.0, abs=0.3)
    assert max(xs) == pytest.approx(30.0, abs=0.3)
    assert all(y == pytest.approx(4.2, abs=0.3) for y in ys)  # near the top, not 30 - 4.2


def test_a_blank_page_gives_an_empty_reading() -> None:
    layout = read_sketch(np.full((200, 400), 255, np.uint8))
    assert layout.walls == [] and layout.covers == []


@pytest.mark.parametrize("size_px", [8, 10, 14, 20])
def test_a_small_closed_loop_does_not_crash_the_reader(size_px: int) -> None:
    """A tiny pen loop (too few corners at the page's tolerance) once crashed the whole read."""
    page = np.full((1000, 1500), 255, np.uint8)
    page[300:420, 300:900] = 0  # a long wall, so the page has real geometry
    page[320:400, 320:880] = 255
    page[310:410, 310:315] = 0
    x, y = 1000, 600
    page[y : y + size_px, x : x + size_px] = 0  # a small square ring, 2 px thick
    page[y + 2 : y + size_px - 2, x + 2 : x + size_px - 2] = 255
    reading = read_sketch(page)
    reading.to_layout(Markers(spawn_a=(1.0, 1.0), spawn_b=(2.0, 2.0), objective=(3.0, 3.0)))
    assert all(len(c.points) >= 3 for c in reading.covers)


def test_a_small_ellipse_loop_does_not_crash_the_reader() -> None:
    page = np.full((1000, 1500), 255, np.uint8)
    yy, xx = np.mgrid[:1000, :1500]
    outer = ((xx - 700) / 9.0) ** 2 + ((yy - 500) / 6.0) ** 2 <= 1
    inner = ((xx - 700) / 7.0) ** 2 + ((yy - 500) / 4.0) ** 2 <= 1
    page[outer & ~inner] = 0
    reading = read_sketch(page)
    assert all(len(c.points) >= 3 for c in reading.covers)


def test_transparent_background_counts_as_white_paper(tmp_path: Path) -> None:
    """A black line on a transparent PNG must be read as a line, not as a black page."""
    rgba = np.zeros((300, 600, 4), np.uint8)  # fully transparent, colour black underneath
    rgba[100:104, 60:400] = (0, 0, 0, 255)
    path = tmp_path / "transparent.png"
    Image.fromarray(rgba, "RGBA").save(path)
    for image in (load_image(path), rgba):  # the file path and the RGBA array path
        reading = read_sketch(image, width_m=60.0)
        assert reading.walls, "line on a transparent background was not read"
        xs = [p[0] for w in reading.walls for p in (w.a, w.b)]
        assert max(xs) - min(xs) == pytest.approx(34.0, abs=0.5)
