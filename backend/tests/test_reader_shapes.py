"""Large closed-in areas: block or room. Code finds them, Jev (replayed) leans, the user decides."""

from io import BytesIO
from pathlib import Path

import httpx2
import pytest
from PIL import Image

from app.layout import Layout, Markers
from app.llm.cost import CallStore, RunLedger
from app.llm.decision import DecisionClient
from app.prompts import load_prompt
from app.reader import load_image, read_sketch
from app.reader.shapes import (
    ask_block_or_room,
    find_enclosed_areas,
    render_area,
)
from app.rules.config import load_config
from tests.jev_shapes import MARKERS, synthetic_sketch
from tests.test_llm_factory import settings

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


class NoCall:
    """A client that fails the test if Jev is asked anything."""

    def decide(self, state, questions):
        raise AssertionError("Jev must not be called")


@pytest.fixture(scope="module")
def synthetic():
    return read_sketch(synthetic_sketch())


@pytest.mark.parametrize("sample", ["digital-sketch", "paper-sketch"])
def test_the_samples_have_nothing_to_ask(sample):
    reading = read_sketch(load_image(SAMPLES / f"{sample}.png"))
    markers = Layout.model_validate_json((FIXTURES / f"{sample}.layout.json").read_text()).markers
    assert ask_block_or_room(reading, markers, NoCall()) == []


def test_large_closed_areas_are_found_and_small_closed_shapes_are_not(synthetic):
    areas = find_enclosed_areas(synthetic, MARKERS)
    assert [(a.kind, round(a.area_m2, -1)) for a in areas] == [("walls", 250), ("cover", 150)]
    walls, outline = areas
    assert 4 < walls.point[0] < 28 and 4 < walls.point[1] < 16  # inside the 24 x 12 m box
    assert outline.cover is not None
    assert len(synthetic.covers) == 2  # the 4 x 4 m box is a cover, and no area is made of it


def test_a_doorway_makes_the_walled_area_a_room_nobody_asks_about():
    reading = read_sketch(synthetic_sketch(door=True))
    assert [a.kind for a in find_enclosed_areas(reading, MARKERS)] == ["cover"]


def test_an_area_a_spawn_stands_in_is_not_asked_about(synthetic):
    inside_walls = Markers(spawn_a=(16.0, 10.0), spawn_b=MARKERS.spawn_b, objective=(50.0, 25.0))
    assert [a.kind for a in find_enclosed_areas(synthetic, inside_walls)] == ["cover"]
    inside_cover = Markers(spawn_a=MARKERS.spawn_a, spawn_b=(48.0, 9.0), objective=(50.0, 25.0))
    assert [a.kind for a in find_enclosed_areas(synthetic, inside_cover)] == ["walls"]


def test_the_threshold_is_the_rule_ten_one(synthetic):
    config = load_config()
    assert len(find_enclosed_areas(synthetic, MARKERS, config)) == 2
    bigger = {**config, "sealed_areas": {**config["sealed_areas"], "min_area_m2": 200.0}}
    assert [a.kind for a in find_enclosed_areas(synthetic, MARKERS, bigger)] == ["walls"]


def test_jevs_recorded_lean_comes_with_the_question_for_the_user(synthetic, tmp_path):
    before = (list(synthetic.walls), list(synthetic.covers))
    led = RunLedger(CallStore(tmp_path / "runs.sqlite"), "run", 0.05)
    questions = ask_block_or_room(synthetic, MARKERS, DecisionClient(settings(), ledger=led))
    assert [(q.kind, q.options) for q in questions] == [("walls", ("block", "room"))] + [
        ("cover", ("block", "room"))
    ]
    for q in questions:
        assert q.suggestion in ("block", "room") and 0 <= q.confidence <= 1
        assert set(q.probabilities) == {"block", "room"} and q.reason == ""
        assert f"{q.area_m2:.0f} m²" in q.text and "missing door" in q.text
    (call,) = led.store.calls("run")  # one request for both areas
    assert call.cost_usd and call.cost_usd < 0.001
    assert (list(synthetic.walls), list(synthetic.covers)) == before  # the drawing is as drawn


def test_a_failed_jev_call_still_asks_the_user(synthetic):
    mock = httpx2.MockTransport(lambda request: httpx2.Response(503, text="down"))
    client = DecisionClient(settings(model_mode="live"), ledger=None, transport=mock)
    questions = ask_block_or_room(synthetic, MARKERS, client)
    assert len(questions) == 2
    assert all(q.suggestion is None and q.confidence == 0.0 and q.reason for q in questions)


def test_the_picture_shows_the_area_tinted_in_a_512_square(synthetic):
    layout = synthetic.to_layout(MARKERS)
    for area in find_enclosed_areas(synthetic, MARKERS):
        image = render_area(layout, area)
        picture = Image.open(BytesIO(image.png)).convert("RGB")
        assert picture.size == (512, 512)
        assert picture.getpixel((256, 256)) == (255, 150, 150)  # the area's middle is tinted


def test_the_prompt_file_has_every_section_and_both_options():
    prompt = load_prompt("shapes_block_or_room")
    assert prompt.model == "typesafe/jev-1.14"
    text = prompt.render(name="area_00", area="120", x=1.0, y=2.0)
    for section in ("## intro", "## label", "## question", "## options", "## ask"):
        assert section in text
    assert "- block:" in text and "- room:" in text
