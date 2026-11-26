"""Large closed-in areas: block or room. Code finds them, Jev (replayed) leans, the user decides."""

from io import BytesIO
from pathlib import Path

import httpx2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.layout import Cover, Layout, Markers, Wall
from app.llm.cost import BudgetExceeded, CallStore, RunLedger, UnknownPrice
from app.llm.decision import AskUser, DecisionClient, JevAuthError, JevBadRequest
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
    assert [(a.kind, round(a.area_m2, -1)) for a in areas] == [("walls", 250), ("cover", 120)]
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


def test_a_plain_closed_box_wider_than_a_cover_is_asked_about():
    reading = read_sketch(synthetic_sketch(overshoot=False))
    assert "walls" in [a.kind for a in find_enclosed_areas(reading, MARKERS)]


def _square(side_m: float) -> np.ndarray:
    """One closed square of lines, the page otherwise empty (10 px per m)."""
    image = Image.new("L", (800, 450), 255)
    px = round(side_m * 10)
    ImageDraw.Draw(image).rectangle([200, 100, 200 + px, 100 + px], outline=0, width=4)
    return np.asarray(image.convert("RGB"))


def test_a_closed_shape_is_asked_about_from_the_thresholds_floor_area(synthetic):
    kinds = {
        side: [a.kind for a in find_enclosed_areas(read_sketch(_square(side)), MARKERS)]
        for side in (6.0, 9.0)
    }
    assert kinds == {6.0: [], 9.0: ["cover"]}


@pytest.mark.parametrize("kind", ["walls", "cover"])
def test_both_kinds_are_cut_off_at_the_same_floor_area(synthetic, kind):
    config = load_config()
    (area,) = [a for a in find_enclosed_areas(synthetic, MARKERS, config) if a.kind == kind]

    def kinds_at(min_area: float) -> list[str]:
        sealed = {**config["sealed_areas"], "min_area_m2": min_area}
        return [
            a.kind
            for a in find_enclosed_areas(synthetic, MARKERS, {**config, "sealed_areas": sealed})
        ]

    assert kind in kinds_at(area.area_m2)
    assert kind not in kinds_at(area.area_m2 + 0.1)


class Plan:
    """A reading made of given walls and covers (metres)."""

    def __init__(self, walls, covers=()):
        self.size_m, self.walls, self.covers = (80.0, 45.0), list(walls), list(covers)

    def to_layout(self, markers):
        return Layout(
            version=1, size_m=self.size_m, walls=self.walls, covers=self.covers, markers=markers
        )


def rect(x0, y0, x1, y1):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [Wall(a=corners[i - 1], b=p) for i, p in enumerate(corners)]


def square(x0, y0, side):
    points = [(x0, y0), (x0 + side, y0), (x0 + side, y0 + side), (x0, y0 + side)]
    return Cover(points=points, height="full")


FRAME = rect(2, 2, 78, 43)
ROOM = rect(30, 10, 55, 22)  # 25 x 12 m, sealed
GOOD = Markers(spawn_a=(5.0, 40.0), spawn_b=(75.0, 40.0), objective=(20.0, 30.0))


def test_the_plan_helper_finds_the_sealed_room():
    assert [a.kind for a in find_enclosed_areas(Plan(FRAME + ROOM), GOOD)] == ["walls"]


@pytest.mark.parametrize(
    "markers",
    [
        # both spawns inside the sealed room: the play area is the unreached one
        Markers(spawn_a=(40.0, 15.0), spawn_b=(42.0, 16.0), objective=(20.0, 30.0)),
    ],
)
def test_misplaced_markers_do_not_turn_the_play_area_into_a_question(markers):
    assert find_enclosed_areas(Plan(FRAME + ROOM), markers) == []
    assert ask_block_or_room(Plan(FRAME + ROOM), markers, NoCall()) == []


def test_spawns_outside_the_frame_leave_only_the_sealed_room_not_the_play_area():
    markers = Markers(spawn_a=(0.5, 0.5), spawn_b=(1.0, 1.0), objective=(20.0, 30.0))
    areas = find_enclosed_areas(Plan(FRAME + ROOM), markers)
    assert [(a.kind, round(a.area_m2, -1)) for a in areas] == [("walls", 260)]  # the room only


def test_a_room_holding_the_objective_is_not_a_block_question():
    markers = Markers(spawn_a=(5.0, 40.0), spawn_b=(75.0, 40.0), objective=(40.0, 15.0))
    assert find_enclosed_areas(Plan(FRAME + ROOM), markers) == []


def test_a_box_inside_a_sealed_area_is_asked_about_once():
    plan = Plan(FRAME + ROOM, [square(35, 12, 8)])
    assert [a.kind for a in find_enclosed_areas(plan, GOOD)] == ["walls"]


@pytest.mark.parametrize(
    "error",
    [BudgetExceeded("spent"), UnknownPrice("no price"), JevAuthError("key"), JevBadRequest("bad")],
)
def test_a_call_that_raises_still_asks_the_user(synthetic, error):
    class Raising:
        def decide(self, state, questions):
            raise error

    questions = ask_block_or_room(synthetic, MARKERS, Raising())
    assert len(questions) == 2
    assert all(q.suggestion is None and type(error).__name__ in q.reason for q in questions)


def test_a_central_building_with_a_corridor_round_it_is_asked_about():
    plan = Plan(FRAME + rect(10, 6, 76, 41))
    markers = Markers(spawn_a=(5.0, 20.0), spawn_b=(77.0, 20.0), objective=(5.0, 30.0))
    assert [a.kind for a in find_enclosed_areas(plan, markers)] == ["walls"]


def poly(*points):
    return Cover(points=list(points), height="full")


@pytest.mark.parametrize(
    "shape",
    [
        poly((10, 5), (25, 5), (25, 9), (14, 9), (14, 20), (10, 20)),  # L
        poly((10, 5), (30, 5), (30, 20), (24, 20), (24, 10), (16, 10), (16, 20), (10, 20)),  # U
        poly((10, 5), (30, 5), (30, 10), (15, 10), (15, 15), (30, 15), (30, 20), (10, 20)),  # C
    ],
    ids=["L", "U", "C"],
)
def test_large_bent_outlines_are_asked_about(shape):
    (area,) = find_enclosed_areas(Plan(FRAME, [shape]), GOOD)
    assert area.kind == "cover" and area.area_m2 >= 50


def test_a_sealed_ring_round_the_arena_is_asked_about():
    rings = rect(8, 8, 72, 37) + rect(4, 4, 76, 41) + rect(20, 12, 60, 33)
    markers = Markers(spawn_a=(30.0, 20.0), spawn_b=(50.0, 25.0), objective=(40.0, 22.0))
    areas = find_enclosed_areas(Plan(FRAME + rings), markers)
    assert areas and all(a.kind == "walls" for a in areas)


SECOND_ROOM = rect(55, 10, 70, 22)  # sealed, shares the room's right wall
NARROW_ROOM = rect(55, 10, 65, 22)  # the same, with less floor than the outline across it
TWO_ROOMS = ["cover", "walls", "walls"]  # neither room settles the outline's part in the other


@pytest.mark.parametrize(
    ("walls", "shape", "asked"),
    [
        (ROOM, square(35, 12, 8), ["walls"]),
        (ROOM, poly((30, 12), (40, 12), (40, 20), (30, 20)), ["walls"]),
        (ROOM, poly((32, 11), (48, 11), (48, 21), (32, 21)), ["walls"]),
        (ROOM, poly((45, 14), (62, 14), (62, 20), (45, 20)), ["cover", "walls"]),
        (ROOM, poly((40, 13), (56, 13), (56, 21), (40, 21)), ["cover", "walls"]),
        (ROOM, poly((45, 16), (60, 16), (60, 26), (45, 26)), ["cover", "walls"]),
        (ROOM, poly((55, 12), (70, 12), (70, 20), (55, 20)), ["cover", "walls"]),
        (ROOM, poly((60, 28), (75, 28), (75, 36), (60, 36)), ["cover", "walls"]),
        (ROOM, poly((25, 6), (60, 6), (60, 26), (25, 26)), ["cover"]),
        (ROOM, poly((30, 10), (55, 10), (55, 22), (30, 22)), ["cover"]),
        (ROOM + SECOND_ROOM, poly((45, 14), (62, 14), (62, 20), (45, 20)), TWO_ROOMS),
        (ROOM + NARROW_ROOM, poly((35, 14), (60, 14), (60, 20), (35, 20)), TWO_ROOMS),
    ],
    ids=[
        "inside",
        "inside-flush-against-the-wall",
        "inside-bigger-than-the-rooms-floor-left",
        "straddles-one-wall",
        "pokes-one-cell-past-the-wall",
        "straddles-a-corner",
        "touches-the-wall-from-outside",
        "fully-outside",
        "contains-the-room",
        "drawn-on-the-rooms-walls",
        "spans-two-sealed-rooms",
        "spans-two-sealed-rooms-with-more-floor-than-one",
    ],
)
def test_an_outline_is_asked_on_its_own_unless_all_its_floor_is_in_one_asked_area(
    walls, shape, asked
):
    assert sorted(a.kind for a in find_enclosed_areas(Plan(FRAME + walls, [shape]), GOOD)) == asked


def test_the_straddling_outline_gets_its_own_question_with_its_outline():
    class Unsure:
        def decide(self, state, questions):
            return {name: AskUser("unsure") for name in questions}

    shape = poly((45, 14), (62, 14), (62, 20), (45, 20))
    questions = ask_block_or_room(Plan(FRAME + ROOM, [shape]), GOOD, Unsure())
    assert [(q.kind, q.cover) for q in questions] == [("walls", None), ("cover", 0)]
    assert questions[1].outline == tuple((float(x), float(y)) for x, y in shape.points)
