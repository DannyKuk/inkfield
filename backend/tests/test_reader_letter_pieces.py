"""A letter drawn in pieces is one mark; marks that are only close stay apart."""

import cv2
import numpy as np
import pytest

from app.evals.sketch_eval import PHOTOS
from app.reader import load_image, read_sketch
from app.reader.parts import _piece_gap
from app.reader.sketch import Cutout
from scripts.measure_letter_pieces import (
    LIFT,
    SPLIT_B,
    _a,
    _b,
    _draw,
    _place,
    _stroke_beside,
    _u,
    _x,
    read_with_parts,
)

AT = (700, 500)  # where the drawn letter stands, px


def _near(cutouts: list[Cutout], box: tuple[int, int, int, int], margin: int = 20) -> list:
    """Cutouts whose box overlaps `box` grown by `margin`."""
    x, y, w, h = box
    return [
        c
        for c in cutouts
        if c.box_px[0] < x + w + margin
        and c.box_px[0] + c.box_px[2] > x - margin
        and c.box_px[1] < y + h + margin
        and c.box_px[1] + c.box_px[3] > y - margin
    ]


@pytest.mark.parametrize("photo", sorted(SPLIT_B))
def test_a_b_drawn_as_stem_and_bowls_is_one_cutout_on_the_photos(photo: str) -> None:
    reading = read_sketch(load_image(PHOTOS / f"{photo}.png"))
    (b,) = _near(reading.cutouts, SPLIT_B[photo])
    assert b.read_as == "marker"
    x, y, w, h = b.box_px
    closed = [p for bridge in reading.pixels.closures for p in bridge]
    assert not any(x <= px <= x + w and y <= py <= y + h for px, py in closed)


def _markers(page: np.ndarray) -> list[Cutout]:
    return [c for c in read_sketch(page).cutouts if c.read_as == "marker"]


@pytest.mark.parametrize(
    "letter",
    [
        _place(_b(), *AT),
        _place(_b(), *AT, 20),
        _place(_a(True), *AT),
        _place(_x(True), *AT),
    ],
    ids=["b-free-stem", "b-turned", "a-lifted-crossbar", "x-lifted-stroke"],
)
def test_a_letter_in_pieces_is_one_marker(letter) -> None:
    assert len(_markers(_draw(letter))) == 1


@pytest.mark.parametrize(
    "first, second",
    [
        (_place(_a(False), *AT), _place(_b(), 760 + LIFT, 500)),
        (_place(_b(), *AT), _place(_b(), 736 + LIFT, 500)),
        (_place(_b(), 700, 400), _place(_b(), 720, 464 + LIFT)),
        (_place(_a(False), *AT), _place(_x(False), 760 + LIFT, 500)),
    ],
    ids=["a-beside-b", "two-bs-side-by-side", "b-above-b", "a-beside-x"],
)
def test_two_letters_a_fifth_of_a_letter_apart_stay_two(first, second) -> None:
    assert len(_markers(_draw(first, second))) == 2


def test_a_short_stroke_beside_an_x_stays_apart() -> None:
    page = _draw(_place(_x(False), *AT), _place(_stroke_beside(0.2), *AT))
    assert len(_markers(page)) == 2


V_DOWN = [(745, 452), (775, 516), (805, 452)]  # a V over the A at AT, the boxes overlapping
BIG_V = [(700, 450), (750, 550), (800, 450)]


@pytest.mark.parametrize(
    "strokes",
    [
        [_place(_a(False), *AT), [V_DOWN], [[(752, 494), (752, 516)]]],
        [[BIG_V], [[(728, 458), (752, 505)]], [[(747, 458), (751, 470)]]],
    ],
    ids=["stroke-between-a-and-v", "stroke-with-its-own-piece-in-a-v"],
)
def test_pieces_do_not_chain_two_marks_into_one(strokes) -> None:
    """A piece joins one letter, and a part with its own piece joins nothing."""
    assert len(_markers(_draw(*strokes))) == 2


def test_a_piece_that_would_make_the_letter_too_big_stays_apart() -> None:
    x, bar = [[(700, 500), (810, 610)], [(810, 500), (700, 610)]], [[(780, 555), (830, 555)]]
    page = _draw(x, bar)
    _, parts = read_with_parts(page)
    big, piece = sorted((p for p, _ in parts if max(p.w, p.h) < 150), key=lambda p: -p.w)
    assert _piece_gap(piece, big) is not None  # every other condition holds
    assert len(_markers(page)) == 2


def test_an_x_in_a_small_closed_box_stays_an_x_and_a_cover() -> None:
    reading = read_sketch(_draw(_place(_x(False), *AT), boxes=[(680, 480, 770, 584)]))
    assert [c.read_as for c in reading.cutouts].count("marker") == 1
    assert len(reading.covers) == 1


@pytest.mark.parametrize("stroke_x", [715, 740])
def test_a_stroke_in_a_nearly_closed_box_leaves_the_box_a_cover(stroke_x: int) -> None:
    page = _draw()
    corner = [(710, 500), (780, 500), (780, 580), (700, 580), (700, 510)]  # 10 px open at a corner
    cv2.polylines(page, [np.array(corner, np.int32)], False, (40,) * 3, 3, cv2.LINE_AA)
    cv2.line(page, (stroke_x, 520), (stroke_x, 560), (40,) * 3, 3, cv2.LINE_AA)
    reading = read_sketch(page)
    assert len(reading.covers) == 1
    assert sorted(c.read_as for c in reading.cutouts) == ["cover", "marker"]


@pytest.mark.parametrize("box", [_u(LIFT), _u(2 * LIFT), _u(LIFT)[:3]], ids=["u", "wide-u", "l"])
def test_an_x_in_a_small_open_box_keeps_the_box_apart(box) -> None:
    marks = _markers(_draw(_place(_x(False), *AT), [box]))  # a box this small is a blob too
    assert len(marks) == 2
    assert any(c.box_px[2] <= 56 and c.box_px[3] <= 70 for c in marks)  # the X alone


def test_an_x_touching_a_wall_is_one_marker() -> None:
    assert len(_markers(_draw(_place(_x(False), *AT), [[(750, 380), (750, 700)]]))) == 1


def test_a_stem_beside_the_bowls_stays_two_marks() -> None:
    """The known limit: the stem's box lies outside the bowls' box, so the count check asks."""
    assert len(_markers(_draw(_place(_b(0.2), *AT)))) == 2
