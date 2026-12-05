"""Marker letters: Jev reads the cutouts (recorded answers); nothing else on the sketch is read."""

import json
from pathlib import Path

import cv2
import httpx2
import numpy as np
import pytest

from app.layout import Layout
from app.llm.decision import DecisionClient
from app.prompts import PROMPTS_DIR
from app.reader import Reading, load_image, read_sketch
from app.reader.markers import (
    SPECK_INK,
    SPECK_PENS,
    Letter,
    MarkerQuestion,
    ask_letters,
    check_markers,
    lost_drawings,
    place_markers,
    read_markers,
    skip_keeps,
    specks,
)
from tests.test_llm_factory import settings
from tests.test_reader import _draw_a, _draw_b, _draw_x, _stroke

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"
FIXTURES = Path(__file__).parent / "fixtures" / "jev"


@pytest.fixture(scope="module", params=["digital-sketch", "paper-sketch"])
def sample(request) -> tuple[str, Reading]:
    return request.param, read_sketch(load_image(SAMPLES / f"{request.param}.png"))


def true_letters(name: str) -> dict[tuple[int, int, int, int], str]:
    """Box of each letter of a sample, measured when its cutouts were first recorded."""
    cutouts = json.loads((FIXTURES / f"{name}.letters.json").read_text())["cutouts"]
    return {tuple(c["box_px"]): c["truth"] for c in cutouts if c["truth"] != "other"}


def test_recorded_answers_find_a_b_and_x_in_both_samples(sample) -> None:
    name, reading = sample
    letters = ask_letters(reading, DecisionClient(settings(), ledger=None))
    assert len(letters) == len(reading.cutouts)
    found = {reading.cutouts[x.index].box_px: x.label for x in letters if x.label in "ABX"}
    assert found == true_letters(name)
    assert all(x.label is not None and x.confidence > 0.9 for x in letters if x.label in "ABX")


def test_the_cutouts_go_in_one_request_of_pictures_and_four_choices(sample) -> None:
    _, reading = sample
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json={"answers": {}})

    mock = httpx2.MockTransport(handler)
    client = DecisionClient(settings(model_mode="live"), ledger=None, transport=mock)
    letters = ask_letters(reading, client)
    (body,) = seen
    pictures = [p for p in body["state"] if isinstance(p, dict)]
    assert len(pictures) == len(reading.cutouts) == len(body["questions"])
    for question in body["questions"].values():  # nothing but A, B, X (and "other") is asked
        assert question["type"] == "choice"
        assert list(question["criteria"]) == ["A", "B", "X", "other"]
    assert all(x.label is None and x.reason for x in letters)  # no answer: no letter, a reason


def test_a_sketch_without_small_parts_makes_no_request() -> None:
    reading = read_sketch(load_image(SAMPLES / "digital-sketch.png"))
    reading = Reading(reading.size_m, [], [], [], reading.pixels)

    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("no request expected")

    client = DecisionClient(
        settings(model_mode="live"), ledger=None, transport=httpx2.MockTransport(refuse)
    )
    assert ask_letters(reading, client) == []


def test_the_question_text_lives_in_a_prompt_file() -> None:
    text = (PROMPTS_DIR / "marker_cutouts.md").read_text()
    assert "capital letter A" in text and "{name}" in text


def choice(label: str, p: float = 1.0) -> dict:
    others = {name: 0.0 for name in ("A", "B", "X", "other") if name != label}
    return {
        "type": "choice",
        "choice": label,
        "probabilities": {label: p, **others},
        "confidence": p,
    }


def says(labels: list[str]) -> DecisionClient:
    """A client whose Jev gives these labels to the cutouts in order, at full confidence."""
    answers = {f"cutout_{i:02d}": choice(x) for i, x in enumerate(labels)}
    mock = httpx2.MockTransport(lambda r: httpx2.Response(200, json={"answers": answers}))
    return DecisionClient(settings(model_mode="live"), ledger=None, transport=mock)


def labels_by_box(reading: Reading, name: str, override: dict | None = None) -> list[str]:
    truth = true_letters(name) | (override or {})
    return [truth.get(c.box_px, "other") for c in reading.cutouts]


def test_the_recorded_samples_give_a_layout_with_the_markers_at_the_letters(sample) -> None:
    name, reading = sample
    layout = read_markers(reading, DecisionClient(settings(), ledger=None))
    assert isinstance(layout, Layout)
    where = {tuple(c.box_px): c.position[:2] for c in reading.cutouts}
    boxes = {v: k for k, v in true_letters(name).items()}
    assert layout.markers.spawn_a == where[boxes["A"]]
    assert layout.markers.spawn_b == where[boxes["B"]]
    assert layout.markers.objective == where[boxes["X"]]
    letters = [c for c in reading.cutouts if c.box_px in true_letters(name)]
    assert len(layout.covers) == len(reading.covers) - sum(c.cover is not None for c in letters)
    assert len(layout.walls) == len(reading.walls) - sum(len(c.walls) for c in letters)


def test_two_x_and_no_a_asks_the_user_and_offers_every_cutout() -> None:
    """Stand-in for a confident Jev mistake: the paper A called other, a box called X."""
    name = "paper-sketch"
    reading = read_sketch(load_image(SAMPLES / f"{name}.png"))
    box = next(c.box_px for c in reading.cutouts if c.read_as == "cover")
    a_box = next(b for b, x in true_letters(name).items() if x == "A")
    labels = labels_by_box(reading, name, {a_box: "other", box: "X"})
    result = read_markers(reading, says(labels))
    assert isinstance(result, MarkerQuestion)
    assert "2 of X" in result.reason and "0 of A" in result.reason
    assert [c.index for c in result.candidates] == list(range(len(reading.cutouts)))
    assert a_box in {c.cutout.box_px for c in result.candidates}


def test_an_a_read_as_walls_and_called_other_is_still_offered() -> None:
    """The digital A is lines, not a blob; Jev's 0.99 for other does not hide it."""
    name = "digital-sketch"
    reading = read_sketch(load_image(SAMPLES / f"{name}.png"))
    a_box = next(b for b, x in true_letters(name).items() if x == "A")
    (a,) = [c for c in reading.cutouts if c.box_px == a_box]
    assert a.read_as == "walls"
    result = read_markers(reading, says(labels_by_box(reading, name, {a_box: "other"})))
    assert isinstance(result, MarkerQuestion) and "0 of A" in result.reason
    assert a_box in {c.cutout.box_px for c in result.candidates}


def test_a_drawn_part_that_would_vanish_asks_the_user() -> None:
    """The paper X has no shape to give back: called other, it would vanish, so ask."""
    name = "paper-sketch"
    reading = read_sketch(load_image(SAMPLES / f"{name}.png"))
    x_box = next(b for b, x in true_letters(name).items() if x == "X")
    (x,) = [c for c in reading.cutouts if c.box_px == x_box]
    assert x.read_as == "marker" and x.fallback_cover is None and not x.fallback_walls
    box = next(c.box_px for c in reading.cutouts if c.read_as == "cover")
    result = read_markers(reading, says(labels_by_box(reading, name, {x_box: "other", box: "X"})))
    assert isinstance(result, MarkerQuestion) and "cannot be kept" in result.reason
    assert x_box in {c.cutout.box_px for c in result.candidates}


@pytest.mark.parametrize("missing", ["A", "B", "X"])
def test_a_missing_letter_asks_the_user(sample, missing: str) -> None:
    name, reading = sample
    labels = labels_by_box(reading, name)
    labels = ["other" if x == missing else x for x in labels]
    result = read_markers(reading, says(labels))
    assert isinstance(result, MarkerQuestion) and f"0 of {missing}" in result.reason


def test_a_second_letter_asks_the_user(sample) -> None:
    name, reading = sample
    labels = labels_by_box(reading, name)
    labels[next(i for i, x in enumerate(labels) if x == "other")] = "A"
    assert isinstance(read_markers(reading, says(labels)), MarkerQuestion)


def test_a_cutout_without_an_answer_asks_the_user_even_if_the_rest_count_right(sample) -> None:
    name, reading = sample
    answers = {f"cutout_{i:02d}": choice(x) for i, x in enumerate(labels_by_box(reading, name))}
    del answers["cutout_00"]
    mock = httpx2.MockTransport(lambda r: httpx2.Response(200, json={"answers": answers}))
    client = DecisionClient(settings(model_mode="live"), ledger=None, transport=mock)
    result = read_markers(reading, client)
    assert isinstance(result, MarkerQuestion) and "no answer for 1" in result.reason


def test_an_unreachable_jev_asks_the_user_with_the_blobs_as_candidates() -> None:
    reading = read_sketch(load_image(SAMPLES / "paper-sketch.png"))
    refuse = httpx2.MockTransport(lambda r: httpx2.Response(429, json={}))
    client = DecisionClient(settings(model_mode="live"), ledger=None, transport=refuse)
    result = read_markers(reading, client)
    assert isinstance(result, MarkerQuestion)
    assert len(result.candidates) == len(reading.cutouts)  # none answered: all are offered


def pen_dot(page: np.ndarray) -> None:
    page[700:705, 400:405] = 0  # 25 px of ink, over the ink step's 8 px floor


def small_cross(page: np.ndarray) -> None:
    cv2.line(page, (900, 700), (930, 730), 0, 3)  # too short to trace: nothing to give back
    cv2.line(page, (930, 700), (900, 730), 0, 3)


def test_a_pen_dot_does_not_stop_the_letters_check_but_a_small_drawing_does() -> None:
    reading = sheet(lambda p: _draw_a(p, 600, 500, 80), pen_dot, small_cross)
    by_x = {c.box_px[0]: i for i, c in enumerate(reading.cutouts)}
    dot, cross = by_x[400], by_x[898]
    for i in (dot, cross):
        c = reading.cutouts[i]
        assert c.read_as == "marker" and c.fallback_cover is None and not c.fallback_walls
    pen = reading.pixels.pen_px
    assert max(reading.cutouts[dot].box_px[2:]) < SPECK_PENS * pen
    assert max(reading.cutouts[cross].box_px[2:]) > 1.5 * SPECK_PENS * pen
    assert specks(reading) == [dot]
    at = {"B": by_x[198], "A": by_x[598], "X": by_x[1198]}
    assert lost_drawings(reading, set(at.values())) == [cross]
    labels = {i: name for name, i in at.items()}
    letters = [Letter(i, labels.get(i, "other"), 1.0, {}) for i in range(len(reading.cutouts))]
    asked = check_markers(reading, letters)
    assert isinstance(asked, MarkerQuestion) and "1 small drawn part" in asked.reason
    alone = sheet(lambda p: _draw_a(p, 600, 500, 80), pen_dot)
    assert len(alone.cutouts) == 4 and specks(alone)
    order = sorted(range(4), key=lambda i: alone.cutouts[i].box_px[0])  # B, dot, A, X
    labels = dict(zip(order, ["B", "other", "A", "X"], strict=True))
    letters = [Letter(i, labels[i], 1.0, {}) for i in range(4)]
    assert isinstance(check_markers(alone, letters), Layout)


def walled_page(wall: int, draw) -> Reading:
    """Letters, a frame and walls `wall` px thick (the sheet pen), a small drawing at 900, 400."""
    page = np.full((1000, 1500), 255, np.uint8)
    _draw_b(page, 200, 220, 80)
    _draw_x(page, 1200, 300, 60)
    _draw_a(page, 600, 500, 80)
    cv2.rectangle(page, (100, 100), (1400, 900), 0, wall)
    cv2.line(page, (100, 600), (800, 600), 0, wall)
    cv2.line(page, (1000, 100), (1000, 450), 0, wall)
    draw(page)
    return read_sketch(page)


def probe_and_letters(reading: Reading) -> tuple[int, set[int]]:
    """The small drawing's cutout (nothing to give back) and the three letters' cutouts."""
    near = [
        i
        for i, c in enumerate(reading.cutouts)
        if 880 <= c.box_px[0] <= 905 and 380 <= c.box_px[1] <= 405
    ]
    assert len(near) == 1
    probe = reading.cutouts[near[0]]
    assert probe.read_as == "marker" and probe.fallback_cover is None and not probe.fallback_walls
    by_x = {c.box_px[0]: i for i, c in enumerate(reading.cutouts)}
    return near[0], {by_x[198], by_x[598], by_x[1198]}


def thin_cross(size: int):
    def draw(page: np.ndarray) -> None:
        cv2.line(page, (900, 400), (900 + size, 400 + size), 0, 2)
        cv2.line(page, (900 + size, 400), (900, 400 + size), 0, 2)

    return draw


@pytest.mark.parametrize("wall", [3, 6, 9, 12])
@pytest.mark.parametrize("size", [16, 24, 35])
def test_a_thin_cross_is_asked_about_however_thick_the_walls(wall: int, size: int) -> None:
    """Thick walls raise the length floor past a small cross; its own ink keeps it a drawing."""
    reading = walled_page(wall, thin_cross(size))
    probe, letters = probe_and_letters(reading)
    assert reading.cutouts[probe].ink_px >= SPECK_INK
    assert probe not in specks(reading)
    assert lost_drawings(reading, letters) == [probe]


SMALL_SHAPES = {
    "8 px box": lambda p: cv2.rectangle(p, (900, 400), (908, 408), 0, 2),
    "filled 6 px square": lambda p: cv2.rectangle(p, (900, 400), (906, 406), 0, -1),
}


@pytest.mark.parametrize("wall", [3, 9])
@pytest.mark.parametrize("shape", SMALL_SHAPES)
def test_a_small_box_or_filled_square_is_asked_about(wall: int, shape: str) -> None:
    reading = walled_page(wall, SMALL_SHAPES[shape])
    probe, letters = probe_and_letters(reading)
    assert probe not in specks(reading)
    assert lost_drawings(reading, letters) == [probe]


def test_a_one_px_plus_under_30_px_of_ink_stays_a_speck() -> None:
    """The rule's limit: a 12 px + in a 1 px pen holds 25 px of ink, under `SPECK_INK`."""
    plus = lambda p: (  # noqa: E731
        cv2.line(p, (906, 400), (906, 412), 0, 1),
        cv2.line(p, (900, 406), (912, 406), 0, 1),
    )
    reading = walled_page(6, plus)
    probe, letters = probe_and_letters(reading)
    assert reading.cutouts[probe].ink_px < SPECK_INK
    assert probe in specks(reading)
    assert lost_drawings(reading, letters) == []


def test_a_marker_blob_that_is_no_letter_gives_back_its_cover() -> None:
    """The paper B is a marker blob; called "other", its code reading (a cover) comes back."""
    reading = read_sketch(load_image(SAMPLES / "paper-sketch.png"))
    b_box = next(b for b, x in true_letters("paper-sketch").items() if x == "B")
    box = next(c.box_px for c in reading.cutouts if c.read_as == "cover")
    labels = labels_by_box(reading, "paper-sketch", {b_box: "other", box: "B"})
    layout = read_markers(reading, says(labels))
    assert isinstance(layout, Layout)
    (b,) = [c for c in reading.cutouts if c.box_px == b_box]
    assert b.fallback_cover is not None and b.fallback_cover in layout.covers
    assert len(layout.covers) == len(reading.covers)  # one box became B, the B came back as cover


# --- a wall drawn under a letter ---


def sheet(*draws) -> Reading:
    """A white page with these drawings, an 80 px B on the left and a 60 px X on the right."""
    page = np.full((1000, 1500), 255, np.uint8)
    _draw_b(page, 200, 220, 80)  # 84 px across, turned to fit
    _draw_x(page, 1200, 300, 60)
    for draw in draws:
        draw(page)
    return read_sketch(page)


def at_letters(reading: Reading) -> dict[str, int]:
    """Left to right the marks are B, A (in the middle) and X."""
    order = sorted(range(len(reading.cutouts)), key=lambda i: reading.cutouts[i].box_px[0])
    return dict(zip("BAX", order, strict=True))


def at_true_letters(name: str, reading: Reading) -> dict[str, int]:
    index = {c.box_px: i for i, c in enumerate(reading.cutouts)}
    return {x: index[box] for box, x in true_letters(name).items()}


def wall(length: int):
    return lambda page: _stroke(page, 600, 500, 600 + length, 503)


A80 = lambda page: _draw_a(page, 608, 500, 80)  # noqa: E731


def test_an_a_on_a_short_wall_answered_keep_keeps_the_wall_and_places_the_marker() -> None:
    """80 px A on a 97 px wall: one mark read as walls; "keep" leaves every wall it was read as."""
    reading = sheet(wall(97), A80)
    at = at_letters(reading)
    a = reading.cutouts[at["A"]]
    assert a.read_as == "walls" and len(a.walls) == 6 and len(reading.walls) == 6
    placed, markers = place_markers(reading, at, keep={at["A"]})
    assert placed.walls == reading.walls and markers.spawn_a == a.position[:2]
    just_letter, same = place_markers(reading, at)
    assert just_letter.walls == [] and same == markers  # today's answer: the wall goes too


def test_keep_on_a_marker_blob_gives_back_its_fallback_cover() -> None:
    """The paper B is a marker blob with a cover to give back: kept, it stays as that cover."""
    reading = read_sketch(load_image(SAMPLES / "paper-sketch.png"))
    at = at_true_letters("paper-sketch", reading)
    b = reading.cutouts[at["B"]]
    assert b.read_as == "marker" and b.fallback_cover is not None
    placed, markers = place_markers(reading, at, keep={at["B"]})
    assert placed.covers == [*reading.covers, b.fallback_cover]
    assert markers.spawn_b == b.position[:2]
    assert place_markers(reading, at)[0].covers == reading.covers  # just the letter: no cover


def test_keep_on_a_mark_read_as_a_cover_keeps_the_cover() -> None:
    """The digital B is one closed outline, read as a cover."""
    reading = read_sketch(load_image(SAMPLES / "digital-sketch.png"))
    at = at_true_letters("digital-sketch", reading)
    b = reading.cutouts[at["B"]]
    assert b.read_as == "cover" and b.cover is not None
    kept, _ = place_markers(reading, at, keep={at["B"]})
    assert kept.covers == reading.covers
    gone, _ = place_markers(reading, at)
    assert gone.covers == [c for i, c in enumerate(reading.covers) if i != b.cover]


@pytest.mark.parametrize(
    ("draws", "kept"),
    [
        ((wall(97), A80), False),  # 96 px against the B's 84: 1.14
        ((A80,), False),  # a lone A, 93 px: 1.11
        ((wall(120), lambda p: _draw_a(p, 620, 500, 80)), True),  # 119 px: 1.42
        ((wall(140), lambda p: _draw_a(p, 650, 500, 40)), True),  # 139 px: 1.65
    ],
    ids=["80 A on a 97 px wall", "lone 80 A", "80 A on a 120 px wall", "40 A on a 140 px wall"],
)
def test_skip_keeps_a_mark_at_least_1_3_times_the_bigger_other_letter(draws, kept) -> None:
    reading = sheet(*draws)
    at = at_letters(reading)
    assert skip_keeps(reading, at) == ({at["A"]} if kept else set())


def test_neither_sample_keeps_a_wall_on_skip(sample) -> None:
    """Sizes against the bigger other letter: digital 0.69, 1.18, 0.85; paper 0.93, 1.08, 0.41."""
    name, reading = sample
    assert skip_keeps(reading, at_true_letters(name, reading)) == set()
