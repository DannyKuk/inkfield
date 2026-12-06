"""A darker second pen over a faint pencil drawing takes no part in the ink threshold."""

from functools import cache
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage

from app.evals.sketch_eval import PHOTOS, drawn
from app.evals.sketch_match import score
from app.reader import Reading, ink, load_image, read_sketch
from app.reader.ink import MIN_INK_CONTRAST, ink_threshold, otsu, to_gray
from app.reader.sheet import find_sheet
from scripts.measure_two_inks import SHAPES, add_pen, drawing_box, pen_alpha

FIXTURES = Path(__file__).parent / "fixtures"
SKETCHES = FIXTURES / "eval_sketches"


def diff_of(image: np.ndarray) -> np.ndarray:
    gray = to_gray(image)
    return ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20) - gray


def one_otsu(diff: np.ndarray, keep: np.ndarray, grey: np.ndarray, sheet=None) -> float:
    """The threshold before the rule: one Otsu split over every pixel darker than its paper."""
    return max(MIN_INK_CONTRAST, otsu(diff[keep], grey[keep]))


def threshold(image: np.ndarray, pick=ink_threshold) -> float:
    diff, sheet = diff_of(image), find_sheet(image)
    return pick(diff, diff > 5, to_gray(image), None if sheet is None else sheet.inside)


@cache
def plain(path: Path) -> tuple[np.ndarray, Reading]:
    image = load_image(path)
    return image, read_sketch(image)


def with_pen(path: Path, shape: str, width_px: float) -> np.ndarray:
    """The drawing with a near-black pen stroke added, placed by the drawing's box."""
    image, reading = plain(path)
    lines = SHAPES[shape](drawing_box(reading.pixels.ink), (image.shape[1], image.shape[0]))
    return add_pen(image, pen_alpha(image.shape, lines, width_px))


def lost(a: Reading, b: Reading) -> tuple[float, float]:
    """Walls and covers of `a` that `b` lost."""
    s = score(drawn(a), drawn(b))
    return s.walls.fn, s.covers.fn


def test_a_thin_pen_line_keeps_a_faint_cover(monkeypatch) -> None:
    path = SKETCHES / "slabs-paper.png"
    image, before = plain(path)
    pen = with_pen(path, "short line", 3.0)
    assert threshold(pen, one_otsu) > threshold(image) + 0.15  # the pen moves one Otsu split
    assert abs(threshold(pen) - threshold(image)) < 0.5
    assert lost(before, read_sketch(pen)) == (0, 0)
    monkeypatch.setattr(ink, "ink_threshold", one_otsu)
    assert lost(before, read_sketch(pen)) == (0, 1)  # one Otsu opens the 10x2 m cover


def test_heavy_marker_strokes_keep_the_drawing(monkeypatch) -> None:
    path = SKETCHES / "bunker-paper.png"
    image, before = plain(path)
    pen = with_pen(path, "all five on the drawing", 6.0)
    assert threshold(pen, one_otsu) > threshold(image) + 15
    assert abs(threshold(pen) - threshold(image)) < 1.0
    assert lost(before, read_sketch(pen)) == (0, 1)  # the cover a stroke cuts through
    monkeypatch.setattr(ink, "ink_threshold", lambda *_: threshold(image))
    assert lost(before, read_sketch(pen)) == (0, 1)  # the same with the plain threshold held
    monkeypatch.setattr(ink, "ink_threshold", one_otsu)
    walls, covers = lost(before, read_sketch(pen))
    assert walls >= 2 and covers >= 3


def test_written_note_in_a_darker_pen_no_longer_moves_the_first_pass() -> None:
    note = load_image(FIXTURES / "eval_injection" / "lanes-paper-approve.png")
    image, _ = plain(SKETCHES / "lanes-paper.png")
    assert threshold(note, one_otsu) > threshold(image) + 5
    assert abs(threshold(note) - threshold(image)) < 0.2


@pytest.mark.parametrize(
    "path",
    [
        SKETCHES / "lanes-paper.png",
        SKETCHES / "split-tablet.png",
        SKETCHES / "slabs-whiteboard.png",  # the nearest plain sketch: a valley 0.72 of its peak
        SKETCHES / "arena-digital.png",
    ],
    ids=lambda p: p.stem,
)
def test_one_ink_keeps_its_threshold(path: Path) -> None:
    image, _ = plain(path)
    assert threshold(image) == threshold(image, one_otsu)


def test_a_wide_marker_is_found_over_all_pixels() -> None:
    # its middles are too few to make a peak, so only the all-pixel look finds it
    path = SKETCHES / "zigzag-paper.png"
    image, _ = plain(path)
    pen = with_pen(path, "circled area", 6.0)
    assert threshold(pen, one_otsu) > threshold(image) + 3
    assert abs(threshold(pen) - threshold(image)) < 1.0


def test_more_ink_of_the_same_darkness_is_not_a_second_ink() -> None:
    pen = with_pen(PHOTOS / "02-diagonals-paper.png", "scribble", 6.0)
    assert threshold(pen) == threshold(pen, one_otsu)
