"""Sketch reader (#49): the spike's code reader on the metre layout. No model is called."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.layout import Layout
from app.reader import DEFAULT_WIDTH_M, load_image, read_sketch, read_sketch_detailed
from app.reader.ink import dilate
from app.reader.sketch import Reading

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"


@pytest.fixture(scope="module")
def digital() -> np.ndarray:
    return load_image(SAMPLES / "digital-sketch.png")


@pytest.fixture(scope="module")
def digital_reading(digital: np.ndarray) -> Reading:
    return read_sketch_detailed(digital)


def _rasterise(reading: Reading, line_px: int = 3) -> np.ndarray:
    """The traced walls and cover outlines, drawn `line_px` wide on an image-sized mask."""
    width_px, height_px = reading.pixels.size_px
    scale = reading.layout.size_m[0] / width_px

    def px(p: tuple[float, float]) -> tuple[float, float]:
        return p[0] / scale - 0.5, p[1] / scale - 0.5  # back to pixel centres

    canvas = Image.new("L", (width_px, height_px), 0)
    draw = ImageDraw.Draw(canvas)
    for wall in reading.layout.walls:
        draw.line([px(wall.a), px(wall.b)], fill=255, width=line_px)
    for cover in reading.layout.covers:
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
    scale = reading.layout.size_m[0] / width_px
    blobs = Image.new("L", (width_px, height_px), 0)
    draw = ImageDraw.Draw(blobs)
    for x, y, r in reading.markers:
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
    layout = digital_reading.layout
    assert len(layout.walls) == 27  # spike: 27 wall segments, 4 closed shapes
    assert len(layout.covers) == 4
    assert digital_reading.pixels.dropped_parts == 0


def test_result_is_a_valid_layout(digital_reading: Reading) -> None:
    again = Layout.model_validate_json(digital_reading.layout.model_dump_json())
    assert again == digital_reading.layout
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


def test_a_blank_page_gives_an_empty_valid_layout() -> None:
    layout = read_sketch(np.full((200, 400), 255, np.uint8))
    assert layout.walls == [] and layout.covers == []
