"""Sketch reader (#49): the spike's code reader on the metre layout. No model is called."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.layout import Layout, Markers
from app.reader import DEFAULT_WIDTH_M, load_image, parts, read_sketch, sketch, trace
from app.reader.ink import dilate
from app.reader.join import DOOR_GAP
from app.reader.sketch import Reading
from tests.timing import best_cpu_seconds, reference_seconds

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"
LETTERS = Path(__file__).resolve().parent / "fixtures" / "jev"


@pytest.fixture(scope="module")
def digital() -> np.ndarray:
    return load_image(SAMPLES / "digital-sketch.png")


@pytest.fixture(scope="module")
def digital_reading(digital: np.ndarray) -> Reading:
    return read_sketch(digital)


@pytest.fixture(scope="module")
def paper() -> np.ndarray:
    return load_image(SAMPLES / "paper-sketch.png")


@pytest.fixture(scope="module")
def paper_reading(paper: np.ndarray) -> Reading:
    return read_sketch(paper)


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
    Recall: share of the ink within `tol` px of a traced line. Ink off the sheet of paper (desk,
    paper edge; recorded in `outside_ink`) and ink under the unlabelled marker blobs (letters,
    which are not walls) are left out of the ink side.
    """
    ink = reading.pixels.ink & ~reading.pixels.outside_ink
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


# --- joining dashed pencil lines ---


def _two_strokes(gap_px: int, faint: int | None = None) -> np.ndarray:
    """A 1500 x 600 px page (18.75 px per metre) with two collinear strokes `gap_px` apart.

    `faint` is the grey level of a faint pencil trace drawn across the gap, if any."""
    page = np.full((600, 1500), 255, np.uint8)
    page[300:303, 200:600] = 0
    page[300:303, 600 + gap_px : 1000] = 0
    if faint is not None:
        page[300:303, 600 : 600 + gap_px] = faint
    return page


def _metres_to_px(metres: float, width_px: int = 1500) -> int:
    return round(metres * width_px / DEFAULT_WIDTH_M)


def test_the_top_wall_of_the_paper_sample_is_one_wall(paper_reading: Reading) -> None:
    """Faint dashes (4 of them, 0.4 to 0.6 m apart, and one 4 m stretch of very faint pencil)
    used to leave bits of the top wall as markers and start it at x = 23 m."""
    top = sorted(
        (w for w in paper_reading.walls if max(w.a[1], w.b[1]) < 15.0 and min(w.a[0], w.b[0]) > 5),
        key=lambda w: min(w.a[0], w.b[0]),
    )
    assert top, "no top wall found"
    for before, after in zip(
        top, top[1:], strict=False
    ):  # one chain: each ends where the next starts
        assert before.b == after.a
    assert top[0].a[0] == pytest.approx(10.1, abs=0.5)  # from the left end of the pencil line ...
    assert top[-1].b[0] == pytest.approx(62.3, abs=0.5)  # ... to the corner on the right
    assert len(paper_reading.pixels.bridges) >= 4


def test_dashes_of_the_top_wall_are_no_longer_marker_blobs(paper_reading: Reading) -> None:
    assert not any(y < 15.0 and 5 < x < 55 for x, y, _ in paper_reading.marker_candidates)


@pytest.mark.parametrize("gap_m", [0.3, 0.6, 0.8])
def test_a_small_gap_in_a_straight_line_is_joined(gap_m: float) -> None:
    reading = read_sketch(_two_strokes(_metres_to_px(gap_m)))
    assert len(reading.walls) == 1
    xs = [p[0] for p in (reading.walls[0].a, reading.walls[0].b)]
    assert max(xs) - min(xs) == pytest.approx(DEFAULT_WIDTH_M * 800 / 1500, abs=0.5)


@pytest.mark.parametrize("gap_m", [DOOR_GAP * DEFAULT_WIDTH_M, 2.5, 4.0])
def test_a_real_door_gap_stays_open(gap_m: float) -> None:
    """Blank paper between the strokes: that is a door, not a dash."""
    reading = read_sketch(_two_strokes(_metres_to_px(gap_m)))
    assert len(reading.walls) == 2
    assert reading.pixels.bridges == []


def test_a_wide_gap_is_joined_only_when_faint_pencil_carries_across_it() -> None:
    gap = _metres_to_px(4.0)
    assert len(read_sketch(_two_strokes(gap, faint=215)).walls) == 1
    assert len(read_sketch(_two_strokes(gap, faint=None)).walls) == 2


def test_strokes_that_do_not_face_each_other_are_not_joined() -> None:
    """The end of one wall beside the side of another (a T or an offset line) is no dash."""
    page = np.full((600, 1500), 255, np.uint8)
    page[300:303, 200:600] = 0  # horizontal wall
    page[250:253, 610:1000] = 0  # next to its end but 50 px up: parallel, not collinear
    reading = read_sketch(page)
    assert reading.pixels.bridges == []
    assert len(reading.walls) == 2


def test_the_digital_sample_has_no_bridges_and_keeps_its_doors(
    digital_reading: Reading,
) -> None:
    assert digital_reading.pixels.bridges == []


def _frame_with_top_break(gap_px: int, faint: int | None = None) -> np.ndarray:
    """A closed frame (x 300-1100, y 150-700) whose top side has a break in the middle."""
    page = np.full((900, 1500), 255, np.uint8)
    page[700:703, 300:1100] = 0
    page[150:703, 300:303] = 0
    page[150:703, 1097:1100] = 0
    mid = 700
    page[150:153, 300 : mid - gap_px // 2] = 0
    page[150:153, mid + gap_px // 2 : 1100] = 0
    if faint is not None:
        page[150:153, mid - gap_px // 2 : mid + gap_px // 2] = faint
    return page


def test_a_break_in_a_closed_frame_is_joined() -> None:
    """The two sides of the break are one connected part (round the other way): still a dash."""
    reading = read_sketch(_frame_with_top_break(_metres_to_px(0.6)))
    assert len(reading.pixels.bridges) == 1
    top = [w for w in reading.walls if max(w.a[1], w.b[1]) < 9.0]
    assert len(top) == 1


def test_a_faint_stretch_in_a_closed_frame_is_joined_and_a_blank_one_is_a_door() -> None:
    gap = _metres_to_px(4.0)
    assert len(read_sketch(_frame_with_top_break(gap, faint=215)).pixels.bridges) == 1
    assert read_sketch(_frame_with_top_break(gap)).pixels.bridges == []


# --- closing nearly-closed shapes ---


def _inside(point: tuple[float, float], polygon: list[tuple[float, float]]) -> bool:
    contour = np.array(polygon, np.float32).reshape(-1, 1, 2)
    return cv2.pointPolygonTest(contour, point, False) >= 0


# Centres (metres) of the four shapes drawn on the paper sample: triangle, box top right, box in
# the middle (its last stroke stops short of the first), box bottom left (same).
PAPER_SHAPES = {
    "triangle": (19.0, 17.5),
    "box top right": (58.0, 19.0),
    "box middle": (39.0, 28.5),
    "box bottom left": (18.5, 37.0),
}


@pytest.mark.parametrize("name", PAPER_SHAPES)
def test_every_shape_on_the_paper_sample_is_a_cover(paper_reading: Reading, name: str) -> None:
    centre = PAPER_SHAPES[name]
    assert any(_inside(centre, c.points) for c in paper_reading.covers), name


def test_a_closed_up_shape_leaves_no_wall_behind(paper_reading: Reading) -> None:
    """The box outlines are covers: none of their four sides is also traced as a wall."""
    for name in ("box middle", "box bottom left"):
        cx, cy = PAPER_SHAPES[name]
        near = [
            w
            for w in paper_reading.walls
            if abs((w.a[0] + w.b[0]) / 2 - cx) < 4 and abs((w.a[1] + w.b[1]) / 2 - cy) < 4
        ]
        assert near == [], name


def _open_box(width_m: float, height_m: float, gap_m: float) -> np.ndarray:
    """A box on a 1500 px (80 m) page whose left side stops `gap_m` short of the top edge."""
    w, h, gap = (_metres_to_px(m) for m in (width_m, height_m, gap_m))
    page = np.full((900, 1500), 255, np.uint8)
    x0, y0 = 600, 200
    page[y0 : y0 + 3, x0 : x0 + w] = 0  # top
    page[y0 + h : y0 + h + 3, x0 : x0 + w] = 0  # bottom
    page[y0 : y0 + h + 3, x0 + w - 3 : x0 + w] = 0  # right
    page[y0 + gap : y0 + h + 3, x0 : x0 + 3] = 0  # left, short of the top
    return page


@pytest.mark.parametrize("size_m", [2.5, 4.0, 6.0, 7.5])
def test_a_box_whose_corner_nearly_meets_becomes_a_cover(size_m: float) -> None:
    """From a small cover (under the marker size) up to the biggest box that is closed."""
    reading = read_sketch(_open_box(size_m, size_m, 0.8))
    assert len(reading.covers) == 1
    assert reading.walls == [] and reading.marker_candidates == []
    assert len(reading.pixels.closures) == 1  # recorded, so the editor can show it


@pytest.mark.parametrize("size_m", [2.5, 4.0, 6.0])
@pytest.mark.parametrize("gap_m", [1.2, 1.5, 2.5])
def test_a_door_sized_gap_is_not_closed(size_m: float, gap_m: float) -> None:
    reading = read_sketch(_open_box(size_m, size_m, gap_m))
    assert reading.covers == []
    assert reading.pixels.closures == []


@pytest.mark.parametrize(("width_m", "height_m"), [(10, 8), (15, 10), (19, 12)])
@pytest.mark.parametrize("gap_m", [0.8, 1.2, 1.5])
def test_a_room_with_a_gap_is_not_closed_into_a_solid_cover(
    width_m: float, height_m: float, gap_m: float
) -> None:
    """A room you can walk into stays walls, however small its doorway."""
    reading = read_sketch(_open_box(width_m, height_m, gap_m))
    assert reading.covers == []
    assert reading.pixels.closures == []
    assert reading.walls


def test_the_closures_of_the_paper_sample_are_recorded(paper_reading: Reading) -> None:
    assert len(paper_reading.pixels.closures) == 2  # the middle box and the bottom-left box
    assert paper_reading.pixels.closures[0] != paper_reading.pixels.closures[1]


def _letter(draw) -> np.ndarray:
    page = np.full((600, 1500), 255, np.uint8)
    draw(page)
    return page


def _draw_c(page: np.ndarray) -> None:
    """A squat C: its two ends are 15 px apart, as near as a box's corner gap."""
    page[300:303, 700:740] = 0
    page[300:318, 700:703] = 0
    page[315:318, 700:740] = 0


def _draw_u(page: np.ndarray) -> None:
    """A narrow U: the tops of its arms are 15 px apart."""
    page[300:340, 700:703] = 0
    page[300:340, 712:715] = 0
    page[337:340, 700:715] = 0


@pytest.mark.parametrize("draw", [_draw_c, _draw_u])
def test_an_open_letter_is_not_closed_into_a_cover(draw) -> None:
    reading = read_sketch(_letter(draw))
    assert reading.covers == []
    assert reading.pixels.closures == []
    assert len(reading.marker_candidates) == 1


# --- ink off the sheet of paper ---


def _box(page: np.ndarray, x: int, y: int, w: int, h: int) -> None:
    page[y : y + 3, x : x + w] = 0
    page[y + h : y + h + 3, x : x + w] = 0
    page[y : y + h + 3, x : x + 3] = 0
    page[y : y + h + 3, x + w - 3 : x + w] = 0


def _stroke(page: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> None:
    """A 3 px wide horizontal or vertical stroke."""
    page[y0 : max(y1, y0 + 3), x0 : max(x1, x0 + 3)] = 0


def _quad(cx: float, cy: float, w: float, h: float, degrees: float) -> np.ndarray:
    """Corners of a w x h rectangle turned by `degrees`: top-left, top-right, bottom-right, ..."""
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    half = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    return np.array([(cx + x * c - y * s, cy + x * s + y * c) for x, y in half]).round().astype(int)


SHEET = _quad(750, 500, 1240, 800, 3.0)  # x 110-1390, y 68-932 on a 1500 x 1000 photo
TOP, RIGHT, BOTTOM, LEFT = range(4)


def _photo(
    *draws, corners: np.ndarray = SHEET, edges=(TOP, RIGHT, BOTTOM, LEFT), desk=90, paper=(175, 235)
) -> np.ndarray:
    """A 1500 x 1000 px photo: a grainy grey desk, a brighter sheet (more light on the right) with
    the shadow of its edge along `edges`, and whatever `draws` draws in ink."""
    grain = np.random.default_rng(1).normal(0, 4, (1000, 1500))
    photo = (desk + grain).clip(0, 255)
    sheet = cv2.fillPoly(np.zeros((1000, 1500), np.uint8), [corners.astype(np.int32)], 1) > 0
    light = np.broadcast_to(np.linspace(paper[0], paper[1], 1500), photo.shape)
    photo[sheet] = light[sheet]
    photo = photo.astype(np.uint8)
    for i in edges:
        a, b = corners[i], corners[(i + 1) % 4]
        cv2.line(photo, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), 50, 4)
    for draw in draws:
        draw(photo)
    return photo


def _white(*draws) -> np.ndarray:
    page = np.full((1000, 1500), 255, np.uint8)
    for draw in draws:
        draw(page)
    return page


def _map(contents: bool):
    """A frame (x 350-1150, y 250-750 px: 18.7-61.3 m by 13.3-40 m), with four boxes and a wall
    inside unless `contents` is off."""

    def draw(page: np.ndarray) -> None:
        _box(page, 350, 250, 800, 500)
        if contents:
            for x, y in [(450, 350), (650, 350), (850, 550), (450, 550)]:
                _box(page, x, y, 100, 100)
            _stroke(page, 650, 650, 950, 653)

    return draw


def _counts(reading: Reading) -> tuple[int, int, int]:
    return len(reading.walls), len(reading.covers), len(reading.marker_candidates)


def _points(reading: Reading) -> list[tuple[float, float]]:
    points = [p for w in reading.walls for p in (w.a, w.b)]
    points += [(x, y) for x, y, _ in reading.marker_candidates]
    return points + [p for c in reading.covers for p in c.points]


def _within(reading: Reading, x0: float, y0: float, x1: float, y1: float) -> bool:
    return all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in _points(reading))


def _dropped(reading: Reading, x: int, y: int, reach: int = 3) -> bool:
    """Dropped ink lies within `reach` px of the pixel (x, y)."""
    ink = reading.pixels.outside_ink
    return ink is not None and bool(ink[y - reach : y + reach + 1, x - reach : x + reach + 1].any())


def test_the_paper_edge_and_the_desk_are_not_walls(paper_reading: Reading) -> None:
    """The paper's left edge was a wall, and dust on the desk was marker blobs."""
    assert _within(paper_reading, 7.0, 9.0, 63.0, 49.5)  # the map frame is 8.4-62.3 by 11-48.4 m
    assert paper_reading.pixels.sheet is not None
    assert _dropped(paper_reading, 31, 300, reach=8)  # the paper's left edge
    assert _dropped(paper_reading, 1395, 121)  # a mark on the paper's top-right corner


def test_the_paper_sample_keeps_the_map(paper_reading: Reading) -> None:
    """The left wall is a separate stroke a little off the other three sides: still the map."""
    xs = [p[0] for w in paper_reading.walls for p in (w.a, w.b)]
    assert min(xs) == pytest.approx(8.4, abs=0.5)
    assert len(paper_reading.covers) == 4  # the four drawn boxes; the "B" is a marker blob
    assert len(paper_reading.pixels.closures) == 2


def test_joins_on_the_paper_edge_are_not_reported(paper_reading: Reading) -> None:
    """Half the joins used to be in desk dust and along the paper's edge."""
    sheet = np.array(paper_reading.pixels.sheet, np.int32)
    assert paper_reading.pixels.bridges
    for a, b in paper_reading.pixels.bridges:
        middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        assert cv2.pointPolygonTest(sheet, middle, True) > 20


@pytest.mark.parametrize("contents", [True, False])
def test_the_map_on_a_sheet_reads_as_on_a_white_page(contents: bool) -> None:
    """The paper edge is dropped all round; the map is read as if there were no desk."""
    reading = read_sketch(_photo(_map(contents)))
    assert reading.pixels.sheet is not None
    assert reading.pixels.outside, "the paper edge was not dropped"
    assert _within(reading, 18.0, 13.0, 62.0, 41.0)
    assert _counts(reading) == _counts(read_sketch(_white(_map(contents))))


@pytest.mark.parametrize("contents", [True, False])
def test_a_line_on_the_desk_beside_the_paper_is_dropped(contents: bool) -> None:
    reading = read_sketch(_photo(_map(contents), lambda p: _stroke(p, 50, 200, 53, 800)))
    assert _dropped(reading, 51, 500)
    assert _within(reading, 18.0, 13.0, 62.0, 41.0)


def test_a_desk_mark_beside_a_turned_sheet_is_dropped() -> None:
    """Outside the sheet but inside its bounding box (the sheet is turned 3 degrees)."""

    def mark(page: np.ndarray) -> None:
        cv2.line(page, (1293, 83), (1307, 97), 0, 3)
        cv2.line(page, (1307, 83), (1293, 97), 0, 3)

    assert cv2.pointPolygonTest(SHEET.astype(np.int32), (1300, 90), True) < -20
    reading = read_sketch(_photo(_map(True), mark))
    assert _dropped(reading, 1300, 90)
    assert _within(reading, 18.0, 13.0, 62.0, 41.0)


AXIS = _quad(750, 500, 1280, 860, 0.0)  # an upright sheet: x 110-1390, y 70-930


def test_a_mark_on_the_paper_edge_is_dropped_and_a_wall_near_it_is_kept() -> None:
    """A cross on the edge line is the edge; a wall 1 m (19 px) inside the edge is the map."""

    def near_edge(page: np.ndarray) -> None:
        cv2.line(page, (614, 64), (626, 76), 0, 3)  # on the top edge, y 70
        cv2.line(page, (626, 64), (614, 76), 0, 3)
        _stroke(page, 600, 89, 900, 92)

    reading = read_sketch(_photo(_map(True), near_edge, corners=AXIS))
    assert _dropped(reading, 620, 70)
    assert not _dropped(reading, 750, 90)
    assert len(reading.walls) == len(read_sketch(_photo(_map(True), corners=AXIS)).walls) + 1


@pytest.mark.parametrize("contents", [True, False])
def test_a_sheet_cut_by_the_photo_border_keeps_ink_near_that_border(contents: bool) -> None:
    """Only the left and top edges are in view (an L), with a desk line left of the sheet. The
    photo border is not a paper edge, so walls near it stay."""

    def near_border(page: np.ndarray) -> None:
        _stroke(page, 1480, 300, 1483, 700)  # 16 px from the photo's right border
        _stroke(page, 400, 980, 1000, 983)
        _stroke(page, 40, 400, 43, 700)  # on the desk

    corners = np.array([(130, 90), (1600, 60), (1620, 1100), (100, 1120)])
    reading = read_sketch(_photo(_map(contents), near_border, corners=corners, edges=(TOP, LEFT)))
    assert reading.pixels.sheet is not None
    assert _dropped(reading, 41, 550)
    assert _within(reading, 18.0, 13.0, 80.0, 53.5)
    xs = [p[0] for w in reading.walls for p in (w.a, w.b)]
    ys = [p[1] for w in reading.walls for p in (w.a, w.b)]
    assert max(xs) > 78.5 and max(ys) > 52.0


def test_text_on_the_paper_is_kept_and_the_edge_stays_dropped() -> None:
    def text(page: np.ndarray) -> None:
        cv2.putText(page, "warehouse map", (420, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2)

    reading = read_sketch(_photo(_map(True), text))
    assert reading.pixels.outside  # the paper edge
    assert not reading.pixels.outside_ink[160:210, 400:800].any()
    assert _within(reading, 18.0, 8.0, 62.0, 41.0)
    assert any(y < 12.0 for _, y in _points(reading))  # the text is read, as letters or lines


def _warehouse(page: np.ndarray) -> None:
    """A map without a frame: a 32 x 21 m building with a 1.5 m door and six crates inside, and
    a shed outside it on either side."""
    _box(page, 450, 300, 600, 400)
    page[300:303, 700:728] = page[310, 700]  # the door: paper colour again
    for x, y in [(500, 350), (650, 350), (850, 350), (500, 550), (700, 530), (900, 550)]:
        _box(page, x, y, 80, 80)
    _box(page, 220, 180, 120, 120)
    _box(page, 1150, 720, 120, 120)


def test_a_map_without_a_frame_keeps_every_part_on_the_sheet() -> None:
    """The sheds outside the big building are map too: nothing on the paper is dropped."""
    reading = read_sketch(_photo(_warehouse))
    white = read_sketch(_white(_warehouse))
    assert len(white.covers) == 8
    assert _counts(reading) == _counts(white)


@pytest.mark.parametrize(
    "wall",
    [(600, 700, 603, 930), (110, 500, 450, 503), (600, 700, 603, 923)],
    ids=["to the bottom edge", "to the left edge", "stopping 5 px short of the bottom edge"],
)
def test_a_wall_drawn_up_to_the_paper_edge_is_kept(wall: tuple[int, int, int, int]) -> None:
    """Walls run up to the paper's edge on maps without a frame; only the edge itself goes."""

    def draw(page: np.ndarray) -> None:
        _warehouse(page)
        _stroke(page, *wall)

    reading = read_sketch(_photo(draw, corners=AXIS))
    assert reading.pixels.outside
    assert _counts(reading) == _counts(read_sketch(_white(draw)))


def _letter_x(page: np.ndarray, x: int, bottom: int) -> None:
    """A 30 px letter X whose strokes end at `bottom`."""
    cv2.line(page, (x, bottom - 30), (x + 30, bottom), 0, 3)
    cv2.line(page, (x + 30, bottom - 30), (x, bottom), 0, 3)


@pytest.mark.parametrize(
    ("draw", "probe"),
    [
        (lambda p: _letter_x(p, 700, 914), (715, 899)),
        (lambda p: _box(p, 122, 600, 40, 40), (123, 620)),
        (lambda p: _stroke(p, 110, 500, 205, 503), (200, 501)),
    ],
    ids=["letter X 16 px above the bottom edge", "box 12 px inside the left edge", "95 px wall"],
)
def test_a_small_drawing_near_the_paper_edge_reads_as_on_a_white_page(draw, probe) -> None:
    """Small drawings close to the edge are map, not stubs of the edge line."""

    def page(p: np.ndarray) -> None:
        _box(p, 400, 300, 600, 400)
        draw(p)

    reading = read_sketch(_photo(page, corners=AXIS))
    assert reading.pixels.outside
    assert not _dropped(reading, *probe)
    assert _counts(reading) == _counts(read_sketch(_white(page)))


@pytest.mark.parametrize("box", [(400, 300, 600, 400), (300, 200, 800, 500), (400, 300, 600, 300)])
@pytest.mark.parametrize("on", ["white page", "test photo", "turned sheet"])
def test_a_big_closed_rectangle_reads_all_four_sides(box: tuple[int, ...], on: str) -> None:
    """A rectangle too big for a cover is one loop of walls; its closing stretch used to be lost."""
    page = {
        "white page": _white,
        "test photo": lambda d: _photo(d, corners=AXIS),
        "turned sheet": _photo,
    }[on](lambda p: _box(p, *box))
    reading = read_sketch(page)
    assert len(reading.walls) == 4 and reading.covers == []
    assert f1_against_ink(reading)["recall"] > 0.99


def test_a_loop_that_starts_at_a_junction_keeps_its_closing_side() -> None:
    side = range(60)
    path = [(10, 10 + i) for i in side] + [(10 + i, 70) for i in side]
    path += [(70, 70 - i) for i in side] + [(70 - i, 10) for i in side] + [(10, 10)]
    assert trace.loop_corners(path, 3.0, junction=True) == [
        (10, 10),
        (70, 10),
        (70, 70),
        (10, 70),
        (10, 10),
    ]


def test_a_loop_hanging_off_one_junction_pixel_keeps_its_closing_side(monkeypatch) -> None:
    """A 1 px diamond with a tail at its left corner: the walk round the diamond starts and ends
    at that corner, the one junction pixel."""
    k, r, c = 40, 60, 40
    part = np.zeros((120, 160), bool)
    for i in range(k + 1):
        part[r - i, c + i] = part[r + i, c + i] = True
        part[r - k + i, c + k + i] = part[r + k - i, c + k + i] = True
    part[r, c - 30 : c] = True
    seen = []
    loop_corners = trace.loop_corners
    monkeypatch.setattr(trace, "loop_corners", lambda *a, **kw: seen.append(a) or loop_corners(*a))
    segments = trace.trace_segments(part, min_path_px=3, eps=3.0)
    assert [a[2] for a in seen] == [True]  # walked as a loop from a junction
    assert sorted(segments) == sorted(
        [
            ((10.0, 60.0), (40.0, 60.0)),
            ((40.0, 60.0), (80.0, 20.0)),
            ((80.0, 20.0), (120.0, 60.0)),
            ((120.0, 60.0), (80.0, 100.0)),
            ((80.0, 100.0), (40.0, 60.0)),
        ]
    )


@pytest.mark.parametrize("inset", [4, 6, 8, 10])
def test_a_box_whose_side_runs_along_the_rim_stays_closed(inset: int) -> None:
    """Its whole left side lies in the edge band; it is a stroke on the paper, so all of it comes
    back and the box is still a cover."""

    def page(p: np.ndarray) -> None:
        _box(p, 400, 300, 600, 400)
        _box(p, 110 + inset, 600, 40, 40)

    reading = read_sketch(_photo(page, corners=AXIS))
    assert not _dropped(reading, 110 + inset + 1, 620, reach=1)
    assert _counts(reading) == _counts(read_sketch(_white(page)))


def test_a_stub_of_a_mark_across_the_paper_edge_is_dropped() -> None:
    """A mark crossing the left edge: the bit that pokes onto the sheet is mostly cut off."""

    def mark(page: np.ndarray) -> None:
        _box(page, 400, 300, 600, 400)
        cv2.line(page, (70, 480), (132, 500), 0, 4)

    reading = read_sketch(_photo(mark, corners=AXIS))
    assert _dropped(reading, 128, 499)
    assert _counts(reading) == _counts(read_sketch(_white(lambda p: _box(p, 400, 300, 600, 400))))


def test_a_frame_drawn_close_to_the_paper_edge_keeps_its_walls() -> None:
    """A frame 20 px (1 m, about 5 mm on paper) inside the edge."""

    def draw(page: np.ndarray) -> None:
        _box(page, 130, 90, 1240, 820)
        for x, y in [(450, 350), (650, 350), (850, 550), (450, 550)]:
            _box(page, x, y, 100, 100)

    reading = read_sketch(_photo(draw, corners=AXIS))
    assert reading.pixels.outside
    assert _counts(reading) == _counts(read_sketch(_white(draw)))


def _diagonal_shade(ramp_px: int):
    """Darken the photo's top-right corner by 30% beyond a diagonal, over `ramp_px`."""

    def draw(photo: np.ndarray) -> None:
        yy, xx = np.mgrid[0:1000, 0:1500]
        f = np.clip(((xx - 1050) - (yy - 350)) / ramp_px, 0, 1) * 0.3
        photo[:] = (photo * (1 - f)).astype(np.uint8)

    return draw


def _straight_shade(photo: np.ndarray) -> None:
    photo[:, 1000:] = (photo[:, 1000:] * 0.7).astype(np.uint8)


def _corner_map(page: np.ndarray) -> None:
    _box(page, 550, 350, 400, 300)
    _box(page, 1150, 120, 100, 100)  # in the shade
    _stroke(page, 1100, 300, 1300, 303)


@pytest.mark.parametrize(
    "shade",
    [_diagonal_shade(2), _diagonal_shade(30), _straight_shade],
    ids=["sharp diagonal", "soft diagonal", "straight, right third"],
)
def test_map_ink_in_a_shadow_on_the_sheet_is_kept(shade) -> None:
    """Beyond a shadow's edge is shaded paper, not desk: the sheet takes it in."""
    reading = read_sketch(_photo(_corner_map, shade, corners=AXIS))
    assert reading.pixels.sheet is not None
    assert reading.pixels.outside  # the paper edge
    assert not _dropped(reading, 1200, 121)
    assert _counts(reading) == _counts(read_sketch(_white(_corner_map)))


def _bite_map(page: np.ndarray) -> None:
    _box(page, 300, 150, 900, 550)
    _box(page, 400, 250, 100, 100)
    _box(page, 700, 820, 100, 80)  # a shed below the frame, in the shade
    _stroke(page, 500, 760, 1000, 763)  # a wall below the frame, crossing the shade


@pytest.mark.parametrize(("radius", "light"), [(200, 0.8), (250, 0.65), (380, 0.8), (450, 0.65)])
def test_map_ink_in_a_shadow_biting_into_the_sheet_is_kept(radius: int, light: float) -> None:
    """A rounded shadow rising from the photo's bottom border over the paper's bottom edge: the
    shade inside the sheet's outline is paper, so the shed stays and the wall is not split."""

    def shade(photo: np.ndarray) -> None:
        yy, xx = np.mgrid[0:1000, 0:1500]
        bite = ((xx - 750) / (0.8 * radius)) ** 2 + ((yy - 1000) / radius) ** 2 < 1
        photo[:] = (photo * np.where(bite, light, 1.0)).astype(np.uint8)

    corners = np.array([(110, 70), (1390, 70), (1390, 960), (110, 960)])
    reading = read_sketch(_photo(_bite_map, shade, corners=corners))
    assert reading.pixels.sheet is not None
    assert not _dropped(reading, 750, 821) and not _dropped(reading, 750, 761)
    assert _counts(reading) == _counts(read_sketch(_white(_bite_map)))


def test_clean_black_ink_under_uneven_light_is_kept_on_the_dark_side() -> None:
    """Pure black strokes on paper shaded from 65% on the left to full on the right, no noise."""

    def ramp(page: np.ndarray) -> None:
        page[:] = (page * np.linspace(0.65, 1.0, page.shape[1])).astype(np.uint8)

    reading = read_sketch(_white(_map(True), ramp))
    assert _counts(reading) == _counts(read_sketch(_white(_map(True))))
    assert min(p[0] for w in reading.walls for p in (w.a, w.b)) < 19.0  # the frame's left edge


def test_a_map_without_a_frame_on_a_white_page_keeps_everything() -> None:
    reading = read_sketch(_white(_warehouse))
    assert reading.pixels.sheet is None and reading.pixels.outside == []


@pytest.mark.parametrize("contents", [True, False])
def test_a_drawn_rectangle_round_the_map_is_not_taken_for_the_paper(contents: bool) -> None:
    """With no sheet in the photo the reader does not guess an outline: all ink is map."""
    reading = read_sketch(_white(_map(contents), lambda p: _box(p, 200, 100, 1100, 800)))
    assert reading.pixels.sheet is None and reading.pixels.outside == []
    assert min(p[0] for w in reading.walls for p in (w.a, w.b)) < 11.0


def test_a_thick_drawn_frame_is_not_a_sheet() -> None:
    page = _white(_map(True))
    cv2.rectangle(page, (250, 150), (1250, 850), 0, 12)
    assert read_sketch(page).pixels.sheet is None


def test_on_a_white_desk_no_sheet_is_found_and_nothing_is_dropped() -> None:
    """Too little contrast to tell paper from desk: the desk line stays (a known limit)."""
    photo = _photo(_map(True), lambda p: _stroke(p, 50, 200, 53, 800), desk=225, paper=(235, 245))
    reading = read_sketch(photo)
    assert reading.pixels.sheet is None and reading.pixels.outside == []
    assert min(p[0] for w in reading.walls for p in (w.a, w.b)) < 3.0


def test_a_white_desk_bigger_than_the_sheet_is_not_taken_for_it() -> None:
    """Two bright regions, each with something darker beside it: unsure, so nothing is dropped."""

    def left_map(page: np.ndarray) -> None:
        _box(page, 150, 200, 400, 500)
        _box(page, 250, 300, 100, 100)

    corners = np.array([(80, 80), (600, 70), (610, 930), (90, 940)])
    photo = _photo(left_map, corners=corners, paper=(200, 200))
    photo[:, 640:] = 245
    reading = read_sketch(photo)
    assert reading.pixels.sheet is None and reading.pixels.outside == []
    assert len(reading.covers) == 1


def test_the_digital_sample_has_no_sheet_and_drops_nothing(digital_reading: Reading) -> None:
    assert digital_reading.pixels.sheet is None
    assert digital_reading.pixels.outside == []


# --- cutouts of small parts, and the paper sample's targets ---


def _recorded(sample: str) -> list[dict]:
    """The letter cutouts recorded for a sample: box_px [x, y, w, h] and the true letter."""
    return json.loads((LETTERS / f"{sample}.letters.json").read_text())["cutouts"]


# The paper's corners in the paper sample, read off its brightness steps (the sheet runs off the
# photo's left border near the bottom).
PAPER_EDGES = np.array([(53, 77), (1396, 103), (1441, 1096), (0, 1076)], np.int32)


def test_paper_sample_meets_the_targets(paper: np.ndarray) -> None:
    """F1 against the ink at least 0.95, the 4 drawn boxes as covers, A, B and X as the 3 marker
    candidates, in a time that is a fixed multiple of a Python workload run just now."""
    seconds, reading = best_cpu_seconds(read_sketch, lambda: paper, runs=3)
    score = f1_against_ink(reading)
    assert score["f1"] >= 0.95, score
    assert len(reading.covers) == 4
    assert len(reading.marker_candidates) == 3
    print(f"paper sample read in {seconds * 1000:.0f} ms CPU")
    assert seconds < 110 * reference_seconds()  # idle: about 50x to 65x
    # the F1 leaves out dropped ink: check it against the paper's edges measured by hand
    paper_mask = cv2.fillPoly(np.zeros(paper.shape[:2], np.uint8), [PAPER_EDGES], 1)
    on_paper = cv2.erode(paper_mask, np.ones((21, 21), np.uint8)) > 0  # 0.5 m in from the edge
    assert not (reading.pixels.outside_ink & on_paper).any(), "ink on the paper was dropped"
    kept = reading.pixels.ink & ~reading.pixels.outside_ink
    assert not (kept & (paper_mask == 0)).any(), "ink off the paper was kept"


def test_the_paper_marker_candidates_are_the_letters(paper_reading: Reading) -> None:
    scale = paper_reading.size_m[0] / paper_reading.pixels.size_px[0]
    letters = [c["box_px"] for c in _recorded("paper-sketch") if c["truth"] in "ABX"]
    assert len(letters) == 3
    for x, y, _ in paper_reading.marker_candidates:
        cx, cy = x / scale, y / scale
        assert any(bx <= cx <= bx + bw and by <= cy <= by + bh for bx, by, bw, bh in letters)


@pytest.mark.parametrize(("sample", "on_sheet"), [("digital", 5), ("paper", 7)])
def test_cutouts_are_the_recorded_letter_cutouts(sample: str, on_sheet: int, request) -> None:
    """Every small part on the sheet is cut out: the boxes the recorded letter answers used
    (on the paper sample, those on the sheet; the rest were desk, paper edge and dashes of the
    top wall, which are joined now)."""
    reading = request.getfixturevalue(f"{sample}_reading")
    truths = {tuple(c["box_px"]): c["truth"] for c in _recorded(f"{sample}-sketch")}
    boxes = [c.box_px for c in reading.cutouts]
    assert len(boxes) == on_sheet and set(boxes) <= set(truths)
    assert sorted(truths[b] for b in boxes if truths[b] != "other") == ["A", "B", "X"]


def test_a_cutout_points_at_what_code_read(paper_reading: Reading, digital_reading) -> None:
    """A cutout knows what its part became, so a letter answer can replace it."""
    assert {c.read_as for c in paper_reading.cutouts} == {"marker", "cover"}
    for c in paper_reading.cutouts:
        if c.read_as == "marker":
            assert paper_reading.marker_candidates[c.marker] == c.position
        else:
            assert _inside(c.position[:2], paper_reading.covers[c.cover].points)
    x_cutout = next(c for c in digital_reading.cutouts if c.box_px == (249, 156, 54, 27))
    assert x_cutout.read_as == "walls" and x_cutout.walls
    scale = digital_reading.size_m[0] / digital_reading.pixels.size_px[0]
    for i in x_cutout.walls:
        for px, py in (digital_reading.walls[i].a, digital_reading.walls[i].b):
            assert 247 <= px / scale <= 305 and 154 <= py / scale <= 185


def test_a_cutout_image_is_the_part_with_a_margin(paper: np.ndarray, paper_reading) -> None:
    for c in paper_reading.cutouts:
        x, y, w, h = c.box_px
        pad = max(w, h) // 2
        assert c.image.dtype == np.uint8 and c.image.shape == (h + 2 * pad, w + 2 * pad, 3)
        assert np.array_equal(c.image, paper[y - pad : y + h + pad, x - pad : x + w + pad])


def test_a_cutout_of_a_grey_page_is_rgb_and_clipped_at_the_border() -> None:
    page = np.full((300, 600), 255, np.uint8)
    page[4:28, 4:7] = 0  # a short stroke near the top-left corner; its 12 px margin falls off
    (cutout,) = read_sketch(page).cutouts
    assert cutout.read_as == "marker"
    assert cutout.image.shape == (4 + 24 + 12, 4 + 3 + 12, 3)


def test_a_cutout_of_a_transparent_page_is_on_white() -> None:
    rgba = np.zeros((300, 600, 4), np.uint8)
    rgba[100:124, 100:103] = (0, 0, 0, 255)
    (cutout,) = read_sketch(rgba).cutouts
    assert cutout.image.shape[2] == 3
    assert (cutout.image[0, 0] == 255).all() and (cutout.image[12, 13] == 0).all()


def _draw_b(page: np.ndarray, x: int, y: int, size: int) -> None:
    """A letter B: a stem and two loops."""
    half = size // 2
    cv2.line(page, (x, y), (x, y + size), 0, 3)
    cv2.ellipse(page, (x, y + half // 2), (half * 3 // 4, half // 2), 0, -90, 90, 0, 3)
    cv2.ellipse(page, (x, y + half + half // 2), (half, half // 2), 0, -90, 90, 0, 3)


@pytest.mark.parametrize("size", [50, 80, 110, 140])
def test_a_letter_b_is_never_a_cover(size: int) -> None:
    """Covers are one outline; a B (two loops) is a blob, or lines when its loops are narrow, and
    is always cut out for the letter question."""
    page = np.full((1000, 1500), 255, np.uint8)
    _draw_b(page, 700, 400, size)
    _box(page, 300, 300, 100, 100)
    reading = read_sketch(page)
    assert len(reading.covers) == 1 and reading.covers[0].points[0][0] < 25.0  # the box
    (b,) = [c for c in reading.cutouts if c.box_px[0] > 600]
    assert b.read_as in ("marker", "walls")


def test_a_b_with_roomy_loops_is_a_marker_candidate() -> None:
    page = np.full((1000, 1500), 255, np.uint8)
    _draw_b(page, 700, 400, 140)  # its lower loop alone would pass as a cover
    reading = read_sketch(page)
    assert reading.covers == [] and len(reading.marker_candidates) == 1


def test_a_room_with_two_parts_is_not_a_symbol() -> None:
    """Above the cutout size, two loops are two rooms, not a letter."""
    page = np.full((1000, 1500), 255, np.uint8)
    _box(page, 400, 300, 300, 200)
    page[300:503, 550:553] = 0  # a wall across the middle
    reading = read_sketch(page)
    assert reading.marker_candidates == [] and reading.cutouts == []


def _plain_box(page: np.ndarray, x: int = 500, y: int = 400, w: int = 100, h: int = 100) -> None:
    cv2.rectangle(page, (x, y), (x + w, y + h), 0, 3)


def _doodle(radius: int):
    def draw(page: np.ndarray) -> None:
        _plain_box(page)
        cv2.circle(page, (530, 430), radius, 0, 3)
        cv2.line(page, (500, 430), (530 - radius, 430), 0, 3)

    return draw


@pytest.mark.parametrize(
    "draw",
    [
        lambda p: (_plain_box(p), cv2.line(p, (500, 470), (600, 470), 0, 3)),
        lambda p: (_plain_box(p), cv2.line(p, (500, 485), (600, 485), 0, 3)),
        lambda p: (_plain_box(p), cv2.line(p, (500, 400), (600, 500), 0, 3)),
        lambda p: (_plain_box(p, w=130), cv2.line(p, (500, 475), (630, 475), 0, 3)),
        lambda p: (_plain_box(p, w=140), cv2.line(p, (570, 400), (570, 500), 0, 3)),
        _doodle(16),
        _doodle(20),
        _doodle(24),
    ],
    ids=[
        "box, line across at 70%",
        "box, line across at 85%",
        "box, diagonal",
        "130 x 100 box, line across",
        "two-room hut",
        "cover with a doodle loop r16",
        "r20",
        "r24",
    ],
)
def test_a_small_shape_with_a_line_inside_is_not_a_symbol(draw, monkeypatch) -> None:
    """Its loops fill its box: it reads as without the symbol rule, a cover and walls."""
    page = np.full((1000, 1500), 255, np.uint8)
    draw(page)
    reading = read_sketch(page)
    assert reading.marker_candidates == [] and reading.covers
    monkeypatch.setattr(parts, "LOOPS_FILL", 0.0)
    assert _counts(reading) == _counts(read_sketch(page))


def _shapes(covers) -> list[list[tuple[float, float]]]:
    return sorted(sorted(c.points) for c in covers)


def test_on_other_a_marker_cutout_gives_back_the_code_reading(paper_reading, paper, monkeypatch):
    """The B's fallback is the cover and walls it was read as before it was a marker blob."""
    monkeypatch.setattr(parts, "LOOPS_FILL", 0.0)
    without_rule = read_sketch(paper)
    (b,) = [c for c in paper_reading.cutouts if c.box_px == (837, 303, 80, 98)]
    assert b.read_as == "marker" and b.fallback_cover is not None
    covers = _shapes([*paper_reading.covers, b.fallback_cover])
    assert covers == _shapes(without_rule.covers)
    walls = sorted((w.a, w.b) for w in [*paper_reading.walls, *b.fallback_walls])
    assert walls == sorted((w.a, w.b) for w in without_rule.walls)


def test_every_marker_cutout_keeps_its_lines(paper_reading: Reading) -> None:
    """A is lines if it is not a letter; a short wall read as a blob keeps its wall. The X is too
    small to trace (2 m): on "other" it stays an unlabelled blob."""
    by_box = {c.box_px: c for c in paper_reading.cutouts}
    assert by_box[(296, 444, 86, 84)].fallback_walls  # the A
    x = by_box[(810, 539, 39, 32)]
    assert x.read_as == "marker" and x.fallback_cover is None and not x.fallback_walls
    page = np.full((600, 1500), 255, np.uint8)
    page[300:303, 600:660] = 0  # a 3 m wall: smaller than a marker blob
    (cutout,) = read_sketch(page).cutouts
    assert cutout.read_as == "marker" and len(cutout.fallback_walls) == 1


# --- a letter touching a wall ---


def _draw_a(page: np.ndarray, x: int, bottom: int, size: int = 70) -> None:
    top = bottom - size
    cv2.line(page, (x, bottom), (x + size // 2, top), 0, 3)
    cv2.line(page, (x + size // 2, top), (x + size, bottom), 0, 3)
    bar = bottom - size * 2 // 5
    cv2.line(page, (x + size // 4, bar), (x + size * 3 // 4, bar), 0, 3)


def _draw_x(page: np.ndarray, x: int, bottom: int, size: int = 40) -> None:
    cv2.line(page, (x, bottom - size), (x + size, bottom), 0, 3)
    cv2.line(page, (x + size, bottom - size), (x, bottom), 0, 3)


LETTERS_ON_WALLS = {  # how to draw the letter from its left x and bottom y, and its size
    "A": (lambda p, x, bottom: _draw_a(p, x, bottom), 70, 70),
    "B": (lambda p, x, bottom: _draw_b(p, x, bottom - 80, 80), 40, 80),
    "X": (lambda p, x, bottom: _draw_x(p, x, bottom), 40, 40),
}
WALLS = {  # the walls, and the letter's left x and bottom y
    "on a wall": (lambda p: _stroke(p, 300, 500, 1100, 503), (650, 500)),
    "on a frame's floor": (lambda p: _box(p, 300, 200, 800, 500), (650, 700)),
    "against a wall": (lambda p: _stroke(p, 700, 200, 703, 800), (703, 500)),
}


def _letter_on_wall(letter: str, wall: str):
    draw, w, h = LETTERS_ON_WALLS[letter]
    walls, (x, bottom) = WALLS[wall]
    return walls, lambda p: (walls(p), draw(p, x, bottom)), (x, bottom - h, w, h)


def _same_walls(reading: Reading, plain: Reading, tol_px: int = 2) -> bool:
    """The walls lie on the same lines, end to end, within `tol_px`."""
    a, b = _rasterise(reading), _rasterise(plain)
    return not (a & ~dilate(b, tol_px)).any() and not (b & ~dilate(a, tol_px)).any()


@pytest.mark.parametrize("on", ["white page", "test photo"])
@pytest.mark.parametrize("wall", list(WALLS))
@pytest.mark.parametrize("letter", list(LETTERS_ON_WALLS))
def test_a_letter_touching_a_wall_is_cut_out_and_the_wall_stays_whole(letter, wall, on) -> None:
    walls, page, (x, y, w, h) = _letter_on_wall(letter, wall)
    make = _white if on == "white page" else lambda d: _photo(d, corners=AXIS)
    reading, plain = read_sketch(make(page)), read_sketch(make(walls))
    assert _same_walls(reading, plain) and reading.covers == plain.covers
    if (letter, wall) != ("A", "against a wall"):  # a leg at a sharp angle: two walls end to end
        assert len(reading.walls) == len(plain.walls)
    (blob,) = reading.marker_candidates
    scale = reading.size_m[0] / reading.pixels.size_px[0]
    assert x <= blob[0] / scale <= x + w and y <= blob[1] / scale <= y + h
    (cutout,) = reading.cutouts
    bx, by, bw, bh = cutout.box_px
    assert cutout.read_as == "marker" and abs(bw - w) <= 6 and abs(bh - h) <= 6
    assert abs(bx - x) <= 4 and abs(by - y) <= 4  # the letter's box, not the wall's
    if letter in "AB":
        assert cutout.fallback_walls or cutout.fallback_cover  # "other" gives back its lines


def _paste_ink(photo: np.ndarray, box: tuple[int, int, int, int], x: int, y: int) -> None:
    """Copy the pencil (not the paper) inside `box` of the photo to (x, y)."""
    bx, by, bw, bh = box
    src = photo[by : by + bh, bx : bx + bw].astype(np.int16)
    pencil = np.clip(np.median(src.reshape(-1, 3), axis=0) - src, 0, 255)
    dst = photo[y : y + bh, x : x + bw].astype(np.int16)
    photo[y : y + bh, x : x + bw] = np.clip(dst - pencil, 0, 255).astype(np.uint8)


PAPER_A, PAPER_B, PAPER_X = (296, 444, 86, 84), (837, 303, 80, 98), (810, 539, 39, 32)


@pytest.mark.parametrize(
    ("box", "x", "y"),
    [
        (PAPER_A, 480, 778),
        (PAPER_B, 560, 763),
        (PAPER_B, 560, 765),
        (PAPER_X, 700, 832),
        (PAPER_A, 1080, 600),
        (PAPER_A, 1082, 700),
        (PAPER_B, 1086, 600),
        (PAPER_X, 1127, 600),
        (PAPER_A, 201, 600),
        (PAPER_B, 202, 600),
        (PAPER_X, 200, 600),
    ],
    ids=[
        "A on the bottom wall",
        "B on the bottom wall",
        "B 2 px into the bottom wall",
        "X on the bottom wall",
        "A against the right wall",
        "A 2 px into the right wall",
        "B against the right wall",
        "X against the right wall",
        "A against the left wall",
        "B against the left wall",
        "X against the left wall",
    ],
)
def test_the_paper_letters_touching_a_wall_are_marker_blobs(paper, paper_reading, box, x, y):
    """Copies of the hand-drawn letters, touching the paper sample's frame from inside."""
    photo = paper.copy()
    _paste_ink(photo, box, x, y)
    reading = read_sketch(photo)
    tol = round(parts.tolerance_px(paper.shape[1]))
    assert _same_walls(reading, paper_reading, tol) and len(reading.covers) == 4
    (new,) = [c for c in reading.cutouts if abs(c.box_px[0] - x) <= 8 and abs(c.box_px[1] - y) <= 8]
    assert new.read_as == "marker" and len(reading.marker_candidates) == 4


@pytest.mark.parametrize(
    "draw",
    [
        lambda p: _stroke(p, 650, 440, 653, 500),
        lambda p: (_stroke(p, 650, 440, 653, 500), _stroke(p, 650, 440, 720, 443)),
        lambda p: _stroke(p, 650, 460, 653, 540),
        lambda p: _box(p, 650, 420, 80, 80),
        lambda p: (_box(p, 650, 400, 80, 60), _stroke(p, 690, 460, 693, 500)),
        lambda p: _box(p, 650, 360, 140, 140),
    ],
    ids=["short wall", "corner", "crossing", "box on its side", "box on a stub", "small room"],
)
def test_walls_and_boxes_touching_a_wall_are_not_letters(draw) -> None:
    """A short wall or a corner off a wall has two stroke ends and no loop: it stays walls."""

    def page(p: np.ndarray) -> None:
        _stroke(p, 300, 500, 1100, 503)
        draw(p)

    reading = read_sketch(_white(page))
    assert reading.marker_candidates == [] and reading.cutouts == []


def _crate(size: int, y: int = 300):
    def draw(page: np.ndarray) -> None:
        cv2.rectangle(page, (600, y), (600 + size, y + size), 0, 3)
        cv2.line(page, (600, y), (600 + size, y + size), 0, 3)
        cv2.line(page, (600 + size, y), (600, y + size), 0, 3)

    return draw


def _hatch(step: int, dx: int, dy: int):
    def draw(page: np.ndarray) -> None:
        _stroke(page, 300, 500, 1100, 503)
        for i in range(8):
            cv2.line(page, (600 + step * i, 500), (600 + step * i + dx, 500 - dy), 0, 2)

    return draw


def _on_wall(draw):
    return lambda p: (_stroke(p, 300, 500, 1100, 503), draw(p))


SAME_WITHOUT_SPLIT = {
    **{f"crate {s}": _crate(s) for s in (150, 180, 220)},
    **{f"crate {s} on a wall": _on_wall(_crate(s, 500 - s)) for s in (90, 120)},
    "quarter arc": _on_wall(lambda p: cv2.ellipse(p, (650, 440), (60, 60), 0, 0, 90, 0, 3)),
    **{
        f"circle d{2 * r} on a wall": _on_wall(
            lambda p, r=r: cv2.circle(p, (700, 500 - r), r, 0, 3)
        )
        for r in (30, 40)
    },
    "half-round bay": _on_wall(lambda p: cv2.ellipse(p, (700, 500), (40, 40), 0, 180, 360, 0, 3)),
    **{
        f"hatching {s} px apart, {dx}x{dy}": _hatch(s, dx, dy)
        for s in (8, 10, 14)
        for dx, dy in ((40, 40), (30, 60))
    },
}


@pytest.mark.parametrize("name", list(SAME_WITHOUT_SPLIT))
def test_crates_curved_walls_and_hatching_read_as_before(name: str, monkeypatch) -> None:
    """Box sides, round walls and hatch lines are not letters: nothing is split off."""
    page = _white(SAME_WITHOUT_SPLIT[name])
    reading = read_sketch(page)
    monkeypatch.setattr(sketch, "split_letters", lambda part, *args: [(part, False)])
    plain = read_sketch(page)
    assert reading.walls == plain.walls and reading.covers == plain.covers
    assert reading.marker_candidates == plain.marker_candidates
    assert [c.box_px for c in reading.cutouts] == [c.box_px for c in plain.cutouts]


def test_a_letter_on_a_short_wall_is_cut_out_with_it() -> None:
    """A wall shorter than the cutout size is cut out together with the letter on it."""
    reading = read_sketch(_white(lambda p: (_stroke(p, 630, 500, 770, 503), _draw_a(p, 665, 500))))
    (cutout,) = reading.cutouts
    assert cutout.box_px[2] == 140 and reading.marker_candidates == []


def _grid(page: np.ndarray, x: int = 300, w: int = 800) -> None:
    """A frame with a grid of 1 to 3 px lines 10 px apart (80 x 50): thousands of stroke pieces."""
    _box(page, x, 200, w, 500)
    for i in range(w // 10):
        cv2.line(page, (x + 10 * i, 200), (x + 10 * i, 700), 0, 1 + i % 3)
    for j in range(50):
        cv2.line(page, (x, 200 + 10 * j), (x + w, 200 + 10 * j), 0, 1 + j % 3)


def test_a_dense_grid_is_read_in_time() -> None:
    page = _white(_grid)
    seconds, _ = best_cpu_seconds(read_sketch, lambda: page, runs=3)
    print(f"dense grid read in {seconds * 1000:.0f} ms CPU")
    assert seconds < 240 * reference_seconds()  # idle: about 100x to 130x, loaded up to 150x


@pytest.mark.parametrize("frame_w", [1300, 1400])
def test_a_dense_grid_that_fills_the_photo_is_read_in_time(frame_w: int) -> None:
    """In a map that fills the photo both wall run lengths are tried: the runs are traced once."""
    page = _white(lambda p: _grid(p, 750 - frame_w // 2, frame_w))
    seconds, _ = best_cpu_seconds(read_sketch, lambda: page, runs=3)
    print(f"{frame_w} px dense grid read in {seconds * 1000:.0f} ms CPU")
    assert seconds < 330 * reference_seconds()  # idle: about 180x to 190x, tracing twice 290x


# --- a slightly turned or scaled photo ---


def _turned(photo: np.ndarray, degrees: float, scale: float) -> tuple[np.ndarray, np.ndarray]:
    """The photo turned and scaled about its centre, and the matrix that maps its pixels. Beyond
    the old photo's border its edge pixels repeat: desk, and paper where the sheet ran off it."""
    h, w = photo.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, scale)
    return cv2.warpAffine(photo, matrix, (w, h), borderMode=cv2.BORDER_REPLICATE), matrix


def _moved(matrix: np.ndarray, box: list[int]) -> tuple[float, float, float, float]:
    """The bounding box (x0, y0, x1, y1) of a box's corners after the move."""
    x, y, w, h = box
    corners = np.array([(x, y, 1), (x + w, y, 1), (x, y + h, 1), (x + w, y + h, 1)], float)
    moved = corners @ matrix.T
    return (*moved.min(axis=0), *moved.max(axis=0))


@pytest.mark.parametrize(
    ("degrees", "scale"),
    [
        (-4, 1.0),
        (-2, 0.95),
        (0, 0.9),
        (2, 0.9),
        (3, 0.9),
        (3, 0.95),
        (0, 1.05),
        (0, 1.08),
        (-4, 1.08),
    ],
)
def test_a_turned_or_scaled_photo_reads_the_same_covers_and_markers(paper, degrees, scale):
    """Each drawn shape is a cover and A, B and X are the 3 marker blobs, wherever they moved."""
    photo, matrix = _turned(paper, degrees, scale)
    reading = read_sketch(photo)
    assert reading.pixels.sheet is not None
    px = reading.size_m[0] / reading.pixels.size_px[0]
    assert len(reading.covers) == 4
    for x, y in PAPER_SHAPES.values():
        cx, cy = matrix @ (x / px - 0.5, y / px - 0.5, 1)
        assert any(_inside(((cx + 0.5) * px, (cy + 0.5) * px), c.points) for c in reading.covers)
    letters = [
        _moved(matrix, c["box_px"]) for c in _recorded("paper-sketch") if c["truth"] in "ABX"
    ]
    assert len(reading.marker_candidates) == 3
    for x, y, _ in reading.marker_candidates:
        cx, cy = x / px - 0.5, y / px - 0.5
        assert any(x0 <= cx <= x1 and y0 <= cy <= y1 for x0, y0, x1, y1 in letters)


@pytest.mark.parametrize(("degrees", "scale"), [(0, 1.05), (0, 1.08), (-4, 1.08), (3, 1.08)])
def test_a_scaled_up_a_is_still_a_marker_blob(paper, degrees, scale) -> None:
    """At 1.08 the A is 93 px, 0.062 of the photo, 0.085 of the drawing: a letter."""
    photo, matrix = _turned(paper, degrees, scale)
    x0, y0, x1, y1 = _moved(matrix, [296, 444, 86, 84])
    reading = read_sketch(photo)
    (a,) = [
        c for c in reading.cutouts if x0 - 4 <= c.box_px[0] <= x1 and y0 - 4 <= c.box_px[1] <= y1
    ]
    assert a.read_as == "marker" and a.marker is not None
    assert len(reading.marker_candidates) == 3


@pytest.mark.parametrize(("frame_w", "markers"), [(400, 0), (1300, 1)])
def test_the_marker_limit_follows_the_drawing_not_the_photo(frame_w: int, markers: int) -> None:
    """The same 90 px A (0.06 of the photo) is lines in a map under two thirds of the photo's
    width, and a letter in a map that fills it."""
    x = 750 - frame_w // 2
    reading = read_sketch(
        _white(lambda p: (_box(p, x, 200, frame_w, 600), _draw_a(p, x + 40, 500, 90)))
    )
    assert len(reading.marker_candidates) == markers


def test_a_tall_drawing_on_a_portrait_page_keeps_a_part_over_the_cutout_size_as_walls() -> None:
    """A tall drawing's long side is its height: the limit still stays under the cutout size."""
    page = np.full((1500, 1125), 255, np.uint8)
    _box(page, 200, 100, 725, 1300)
    _stroke(page, 400, 600, 515, 603)  # 115 px: 0.102 of the width, no letter
    reading = read_sketch(page)
    assert len(reading.walls) == 5 and not reading.marker_candidates and not reading.cutouts


@pytest.mark.parametrize(
    ("wall", "draw", "size"),
    [
        (160, _draw_a, 60),  # a small letter on a short wall: the wall is a wall at the old share
        (400, _draw_x, 100),  # a big letter's long strokes are no wall at the limit
    ],
)
def test_a_letter_on_a_wall_is_cut_out_in_a_map_that_fills_the_photo(wall, draw, size) -> None:
    """Walls are the runs at the limit's length, and at the old one: a letter found at either."""
    x = 400
    reading = read_sketch(
        _white(
            lambda p: _box(p, 100, 200, 1300, 600),
            lambda p: _stroke(p, x, 500, x + wall, 503),
            lambda p: draw(p, x + wall // 2 - size // 2, 500, size),
        )
    )
    assert len(reading.marker_candidates) == 1 and len(reading.cutouts) == 1


@pytest.mark.parametrize(("draw", "size"), [(_draw_a, 60), (_draw_x, 100)])
def test_letters_on_a_long_and_a_short_wall_of_one_part_are_both_cut_out(draw, size) -> None:
    """A letter found at one run length does not hide one found at the other in the same part."""
    reading = read_sketch(
        _white(
            lambda p: _box(p, 100, 200, 1300, 600),
            lambda p: _stroke(p, 300, 500, 703, 503),  # a 400 px wall ...
            lambda p: _stroke(p, 700, 500, 703, 653),  # ... joined by a 150 px one ...
            lambda p: _stroke(p, 700, 650, 860, 653),  # ... to a 160 px wall
            lambda p: draw(p, 500 - size // 2, 500, size),
            lambda p: _draw_a(p, 750, 650, 60),
        )
    )
    assert len(reading.marker_candidates) == 2 and len(reading.cutouts) == 2
    letters = [(500 - size // 2, 500 - size, size), (750, 590, 60)]
    cutouts = sorted(reading.cutouts, key=lambda c: c.box_px)
    for cutout, (x, y, side) in zip(cutouts, letters, strict=True):
        bx, by, bw, bh = cutout.box_px
        assert cutout.read_as == "marker" and abs(bw - side) <= 6 and abs(bh - side) <= 6
        assert abs(bx - x) <= 4 and abs(by - y) <= 4


def test_letters_on_a_short_wall_stay_apart_in_a_map_as_wide_as_the_photo() -> None:
    """A 128 px wall is a wall at the old run length but under the marker limit of a 1440 px map:
    the two X's on it are two letters, not one blob with their wall."""
    reading = read_sketch(
        _white(
            lambda p: _box(p, 30, 200, 1440, 600),
            lambda p: _stroke(p, 300, 400, 303, 700),
            lambda p: _stroke(p, 303, 550, 431, 553),
            lambda p: _draw_x(p, 318, 550),
            lambda p: _draw_x(p, 373, 550),
        )
    )
    assert len(reading.marker_candidates) == 2
    assert [c.box_px[:2] for c in sorted(reading.cutouts, key=lambda c: c.box_px)] == [
        (316, 508),
        (371, 508),
    ]
