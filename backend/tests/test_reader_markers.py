"""Marker letters: Jev reads the cutouts (recorded answers); nothing else on the sketch is read."""

import json
from pathlib import Path

import httpx2
import pytest

from app.layout import Layout
from app.llm.decision import DecisionClient
from app.prompts import PROMPTS_DIR
from app.reader import Reading, load_image, read_sketch
from app.reader.markers import MarkerQuestion, ask_letters, read_markers
from tests.test_llm_factory import settings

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
