"""Sketch reader (#49): the spike's code reader on the metre layout. No model is called."""

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.layout import Layout, Markers
from app.reader import DEFAULT_WIDTH_M, load_image, read_sketch
from app.reader.ink import dilate
from app.reader.join import DOOR_GAP
from app.reader.sketch import Reading

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"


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


# --- dropping ink outside the outer outline ---


def test_the_paper_edge_and_the_desk_are_not_walls(paper_reading: Reading) -> None:
    """The paper's left edge was a wall, and dust on the desk was marker blobs."""
    points = [p for w in paper_reading.walls for p in (w.a, w.b)]
    points += [(x, y) for x, y, _ in paper_reading.marker_candidates]
    points += [p for c in paper_reading.covers for p in c.points]
    assert min(x for x, _ in points) > 7.0  # the left wall of the map is at about 8.4 m
    assert max(x for x, _ in points) < 63.0  # the right wall is at 62.3 m
    assert min(y for _, y in points) > 9.0  # the top wall is at about 11 m
    assert max(y for _, y in points) < 49.5  # the bottom wall is at about 48.4 m
    assert paper_reading.pixels.outside_parts >= 1


def test_the_paper_sample_keeps_the_left_wall(paper_reading: Reading) -> None:
    """The left wall is a separate stroke a little off the other three sides: still the map."""
    xs = [p[0] for w in paper_reading.walls for p in (w.a, w.b)]
    assert min(xs) == pytest.approx(8.4, abs=0.5)


def _box(page: np.ndarray, x: int, y: int, w: int, h: int) -> None:
    page[y : y + 3, x : x + w] = 0
    page[y + h : y + h + 3, x : x + w] = 0
    page[y : y + h + 3, x : x + 3] = 0
    page[y : y + h + 3, x + w - 3 : x + w] = 0


def _stroke(page: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> None:
    """A 3 px wide horizontal or vertical stroke."""
    page[y0 : max(y1, y0 + 3), x0 : max(x1, x0 + 3)] = 0


def _framed_page(*extras, contents: bool = True) -> np.ndarray:
    """A 1500 x 900 px page: a frame (x 300-1100, y 150-700), with six boxes and a wall inside
    unless `contents` is off, and whatever else `extras` draws."""
    page = np.full((900, 1500), 255, np.uint8)
    _box(page, 300, 150, 800, 550)
    if contents:
        for x, y in [(450, 250), (800, 450), (650, 250), (950, 250), (450, 450), (650, 450)]:
            _box(page, x, y, 100, 100)
        _stroke(page, 600, 600, 900, 603)
    for draw in extras:
        draw(page)
    return page


def _walls_x(reading: Reading) -> list[float]:
    return [p[0] for w in reading.walls for p in (w.a, w.b)]


def test_the_frame_alone_with_its_contents_drops_nothing() -> None:
    reading = read_sketch(_framed_page())
    assert reading.pixels.outside_parts == 0
    assert len(reading.covers) == 6  # the boxes; the frame is walls


def test_a_stroke_far_outside_the_frame_is_ignored() -> None:
    reading = read_sketch(_framed_page(lambda p: _stroke(p, 100, 400, 200, 403)))
    assert reading.pixels.outside_parts == 1
    assert min(_walls_x(reading)) > 15.0  # the frame starts at 16 m; the stroke is at 5 to 11 m


def test_a_stroke_inside_the_frame_is_kept() -> None:
    reading = read_sketch(_framed_page(lambda p: _stroke(p, 600, 385, 700, 388)))
    assert reading.pixels.outside_parts == 0
    assert len(reading.walls) == len(read_sketch(_framed_page()).walls) + 1


def test_a_side_drawn_a_little_off_the_frame_is_kept() -> None:
    """15 px (0.8 m) outside the left side: the hand wobbled, it is still the map's wall."""
    reading = read_sketch(_framed_page(lambda p: _stroke(p, 285, 200, 288, 650)))
    assert reading.pixels.outside_parts == 0


@pytest.mark.parametrize("contents", [True, False])
def test_a_rectangle_outside_the_frame_is_not_the_outline(contents: bool) -> None:
    """A paper edge drawn as a full rectangle 120 px (6 m) round the frame is dropped."""
    reading = read_sketch(_framed_page(lambda p: _box(p, 180, 30, 1040, 790), contents=contents))
    assert reading.pixels.outside_parts == 1
    assert min(_walls_x(reading)) > 15.0 and max(_walls_x(reading)) < 59.0


def test_an_l_shaped_edge_outside_the_frame_is_dropped() -> None:
    def edge(page: np.ndarray) -> None:
        _stroke(page, 180, 60, 183, 840)  # left edge
        _stroke(page, 180, 837, 1250, 840)  # bottom edge

    reading = read_sketch(_framed_page(edge))
    assert reading.pixels.outside_parts >= 1
    assert min(_walls_x(reading)) > 15.0 and max(_walls_x(reading)) < 59.0


def test_a_line_just_outside_the_frame_is_dropped() -> None:
    """A full-height line 50 px (2.7 m) left of the frame is beyond the wobble room."""
    reading = read_sketch(_framed_page(lambda p: _stroke(p, 250, 50, 253, 850)))
    assert reading.pixels.outside_parts == 1
    assert min(_walls_x(reading)) > 15.0


def test_a_room_inside_the_frame_does_not_make_the_frame_outside() -> None:
    """A big building (a third of the page wide) inside the frame, with the boxes inside it."""
    page = np.full((900, 1500), 255, np.uint8)
    _box(page, 300, 150, 800, 550)
    _box(page, 400, 200, 500, 400)  # the building
    _box(page, 500, 300, 100, 100)
    _box(page, 700, 450, 100, 100)
    reading = read_sketch(page)
    assert reading.pixels.outside_parts == 0


def test_a_big_building_on_a_map_without_a_frame_is_not_the_outline() -> None:
    """A 32 x 21 m U-shaped building with a small building at two corners: all map."""
    page = np.full((900, 1500), 255, np.uint8)
    _stroke(page, 400, 300, 403, 694)  # the U: left, bottom and right sides
    _stroke(page, 400, 691, 1000, 694)
    _stroke(page, 997, 300, 1000, 694)
    _box(page, 60, 60, 140, 140)
    _box(page, 1250, 700, 140, 140)
    _stroke(page, 1100, 100, 1400, 103)
    reading = read_sketch(page)
    assert reading.pixels.outside_parts == 0
    assert len(reading.covers) == 2


def _frameless_map(*inside) -> np.ndarray:
    """A 32 x 21 m building (x 450-1050, y 250-650) with a small building at two corners of the
    page and a loose wall: no frame, all map. `inside` draws more into the page."""
    page = np.full((900, 1500), 255, np.uint8)
    _box(page, 450, 250, 600, 400)
    _box(page, 60, 60, 140, 140)
    _box(page, 1250, 700, 140, 140)
    _stroke(page, 1100, 100, 1400, 103)
    for draw in inside:
        draw(page)
    return page


def test_a_closed_big_building_on_a_map_without_a_frame_is_not_the_outline() -> None:
    reading = read_sketch(_frameless_map())
    assert reading.pixels.outside_parts == 0
    assert len(reading.covers) == 2 and len(reading.walls) >= 5


def test_a_building_with_a_door_and_boxes_inside_is_not_the_outline_either() -> None:
    """Half the map's ink is inside the building and half is outside it: not a frame."""

    def door(page: np.ndarray) -> None:
        page[250:253, 700:728] = 255  # a 1.5 m door in the top wall

    reading = read_sketch(
        _frameless_map(
            door, lambda p: _box(p, 520, 320, 100, 100), lambda p: _box(p, 850, 450, 100, 100)
        )
    )
    assert reading.pixels.outside_parts == 0
    assert len(reading.covers) == 4


def test_a_page_without_an_outline_drops_nothing() -> None:
    """Two short loose walls, no frame: there is no outline to be outside of."""
    page = np.full((900, 1500), 255, np.uint8)
    page[200:203, 100:300] = 0
    page[600:603, 1100:1300] = 0
    reading = read_sketch(page)
    assert reading.pixels.outside_parts == 0
    assert len(reading.walls) == 2


def test_the_digital_sample_drops_nothing_outside(digital_reading: Reading) -> None:
    assert digital_reading.pixels.outside_parts == 0
