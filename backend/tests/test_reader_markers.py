"""Marker letters: Jev reads the cutouts (recorded answers); nothing else on the sketch is read."""

import json
from pathlib import Path

import httpx2
import pytest

from app.llm.decision import DecisionClient
from app.prompts import PROMPTS_DIR
from app.reader import Reading, load_image, read_sketch
from app.reader.markers import ask_letters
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
