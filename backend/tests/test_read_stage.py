"""The read stage: a photo is read for real; letters, block or room and outside pause the run."""

import base64
import io
import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.agent import read_stage
from app.agent.runs import RUNS_DB, PipelineRunner
from app.layout import MAX_COVER_POINTS, MAX_WALLS, Cover, Layout, Wall
from app.llm.cost import CallStore, ledger_for
from app.llm.decision import DecisionClient
from app.main import create_app
from app.reader import load_image, read_sketch
from app.reader.markers import Letter, check_markers, place_markers, read_markers
from app.reader.sketch import Cutout, Reading
from app.settings import Settings
from tests.replay import replay_settings
from tests.test_api_runs import settle
from tests.test_llm_factory import settings as live_settings
from tests.test_map_area import loose_outline, lost
from tests.test_map_area import sample as fixture
from tests.test_pipeline import with_runner
from tests.test_reader import _draw_a, _draw_b, _draw_x, _stroke

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "docs" / "samples" / "paper-sketch.png"
LETTERS = Path(__file__).parent / "fixtures" / "jev" / "paper-sketch.letters.json"
PX_PER_M = 1500 / 80  # the paper sample is 1500 px wide, read as 80 m
COVER_BOX = (640, 650, 940, 800)  # 16 x 8 m: a closed outline, read as a cover
WALLS_BOX = (620, 640, 1060, 800)  # 23.5 x 8.5 m: too wide for a cover, read as walls


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def paper(box: tuple[int, int, int, int] | None = None) -> Image.Image:
    """The paper sample, with a closed box drawn in its empty bottom right if asked."""
    image = Image.open(PAPER).convert("RGB")
    if box:
        x0, y0, x1, y1 = box
        draw = ImageDraw.Draw(image)
        draw.line([(x0 - 10, y0), (x1, y0)], fill=(40, 40, 40), width=3)
        draw.line([(x1, y0), (x1, y1), (x0, y1), (x0, y0)], fill=(40, 40, 40), width=3)
    return image


def true_labels(image: Image.Image) -> list[str]:
    """A, B, X or other for each cutout, from the letter boxes measured on the paper sample."""
    truth = {tuple(c["box_px"]): c["truth"] for c in json.loads(LETTERS.read_text())["cutouts"]}

    def near(box) -> str:
        found = [v for k, v in truth.items() if abs(k[0] - box[0]) <= 4 and abs(k[1] - box[1]) <= 4]
        return found[0] if found else "other"

    return [near(c.box_px) for c in read_sketch(np.asarray(image)).cutouts]


def pick(label: str, options: tuple[str, ...], p: float = 1.0) -> dict[str, Any]:
    rest = (1 - p) / (len(options) - 1)
    probabilities = {name: p if name == label else rest for name in options}
    return {"type": "choice", "choice": label, "probabilities": probabilities, "confidence": p}


class FakeJev:
    """Stand-in Jev answers (no model call): letters in cutout order, a lean for every area."""

    def __init__(self, labels: list[str], lean: str = "block") -> None:
        self.labels, self.lean, self.requests = labels, lean, []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        questions = json.loads(request.content)["questions"]
        self.requests.append(questions)
        answers = {}
        for i, (name, question) in enumerate(questions.items()):
            if "A" in question["criteria"]:
                answers[name] = pick(self.labels[i], ("A", "B", "X", "other"))
            else:
                answers[name] = pick(self.lean, ("block", "room"), 0.7)
        usage = {"input_tokens": 1000, "output_tokens": 10, "cost": CALL_COST}
        return httpx2.Response(200, json={"answers": answers, "usage": usage})


CALL_COST = 0.0005  # what each stand-in call bills


def use_jev(monkeypatch: pytest.MonkeyPatch, jev: FakeJev, billed: bool = False) -> None:
    """Every run asks `jev`; with `billed` its calls go on the run's ledger, as in the app."""
    transport = httpx2.MockTransport(jev)
    live = live_settings(model_mode="live")

    def make(run_id: str, settings: Settings) -> DecisionClient:
        ledger = ledger_for(run_id, settings) if billed else None
        return DecisionClient(live, ledger=ledger, transport=transport)

    monkeypatch.setattr(read_stage, "decision_client", make)


def start(client: TestClient, image: Image.Image) -> dict[str, Any]:
    response = client.post("/runs", files={"image": ("sketch.png", png(image), "image/png")})
    assert response.status_code == 202, response.text
    return settle(client, response.json()["id"])


def send(client: TestClient, run: dict[str, Any], answer: str) -> Any:
    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": answer}
    return client.post(f"/runs/{run['id']}/answer", json=body)


def replayed_layout(outside: bool = True) -> dict[str, Any]:
    """The paper sample read with Jev's recorded answers, outside the pipeline."""
    reading = read_sketch(load_image(PAPER))
    layout = read_markers(reading, DecisionClient(replay_settings(), ledger=None))
    return {**layout.model_dump(mode="json"), "outside": [PAPER_OUTSIDE] if outside else []}


PAPER_OUTSIDE = [9.75, 46.75]  # the answer point behind the bottom-left gap, as in the fixture


def just_letters(question: dict[str, Any]) -> str:
    return json.dumps({o["id"]: "letter" for o in question["options"]})


def past_letter_wall(client: TestClient, run: dict[str, Any], answer: str | None = None) -> Any:
    """Answers the letter-wall question, "just the letter" for every mark unless told otherwise."""
    assert (run["status"], run["question"]["kind"]) == ("waiting", "letter_wall")
    assert send(client, run, answer or just_letters(run["question"])).status_code == 202
    return settle(client, run["id"])


def past_outside(client: TestClient, run: dict[str, Any], answer: str = "outside") -> Any:
    """Answers the question about the ground behind the paper sample's bottom-left gap."""
    assert (run["status"], run["question"]["kind"]) == ("waiting", "outside")
    assert send(client, run, answer).status_code == 202
    return settle(client, run["id"])


def as_drawn(image: Image.Image) -> dict[str, Any]:
    """The layout with the true letters and no area answered, built by the reader alone."""
    reading = read_sketch(np.asarray(image))
    letters = [Letter(i, x, 1.0, {}) for i, x in enumerate(true_labels(image))]
    return check_markers(reading, letters).model_dump(mode="json")


def test_the_paper_sample_asks_about_the_ground_behind_its_gap_and_outside_drops_it(client):
    run = past_letter_wall(client, start(client, paper()))
    assert (run["status"], run["stage"]) == ("waiting", "read_question")
    question = run["question"]
    assert (question["kind"], question["round"], question["skip"]) == ("outside", 0, "skip")
    assert question["question"].startswith("Is the tinted ground outside the map?")
    assert "147 m²" in question["question"]
    assert [o["id"] for o in question["options"]] == ["outside", "map"]
    area = question["options"][0]["area"]
    assert area == question["options"][1]["area"]
    assert area["area_m2"] == 147.0 and len(area["polygon"]) >= 3
    assert area["point"] == PAPER_OUTSIDE == list(fixture("paper").outside[0])
    assert len(area["gaps"]) == 1 and len(area["walls"]) >= 2  # the 2.9 m gap and its walls
    assert run["versions"] == []
    assert send(client, run, "nonsense").status_code == 422
    run = past_outside(client, run)
    assert (run["status"], run["stage"]) == ("waiting", "approve")
    assert run["question"]["round"] == 1
    assert run["versions"][0]["note"] == "as read"
    first = client.get(f"/runs/{run['id']}").json()["layout"]
    assert first == replayed_layout()
    assert lost(Layout.model_validate(first)) == 588  # the fixture's 582, as this reader draws it
    assert run["cost_usd"] > 0  # the recorded letters call was billed to the run


@pytest.mark.parametrize("answer", ["map", "skip"])
def test_part_of_the_map_or_skip_keeps_the_ground(client, answer) -> None:
    run = past_outside(client, past_letter_wall(client, start(client, paper())), answer)
    assert (run["status"], run["stage"]) == ("waiting", "approve")
    layout = client.get(f"/runs/{run['id']}").json()["layout"]
    assert layout == replayed_layout(outside=False)
    assert lost(Layout.model_validate(layout)) == 0


def test_the_letter_wall_question_shows_the_three_marks_and_checks_the_answer(client) -> None:
    run = start(client, paper())
    assert (run["status"], run["stage"]) == ("waiting", "read_question")
    question = run["question"]
    assert (question["kind"], question["round"], question["skip"]) == ("letter_wall", 0, "skip")
    assert question["question"] == "Was a wall drawn under any of these letters?"
    options = question["options"]
    assert [(o["label"], o["read"]) for o in options] == [("A", "A"), ("B", "B"), ("X", "X")]
    labels = true_labels(paper())
    assert [o["id"] for o in options] == [f"c{labels.index(x)}" for x in "ABX"]
    assert all(o["image"].startswith("data:image/png;base64,") for o in options)
    assert all(len(o["position"]) == 2 and o["radius"] > 0 for o in options)
    wide = [o["context_image"] for o in options]  # the sketch round each mark, the mark boxed
    assert all(w.startswith("data:image/jpeg;base64,") and len(w) < 20_000 for w in wide)
    assert [o["skip_keeps"] for o in options] == [False, False, False]  # 0.93, 1.08 and 0.41
    picks = json.loads(just_letters(question))
    a = options[0]["id"]
    bad_answers = [
        "letter",
        "{not json",
        "[" * (read_stage.MAX_LETTERS_ANSWER - 1),
        json.dumps({**picks, "c99": "keep"}),
        json.dumps({k: v for k, v in picks.items() if k != a}),
        json.dumps({**picks, a: "A"}),
    ]
    for bad in bad_answers:
        response = send(client, run, bad)
        assert response.status_code == 422, bad[:40]
        assert response.json()["error"]["code"] == "invalid_answer"
    assert settle(client, run["id"])["status"] == "waiting"


@pytest.mark.parametrize("name", ["digital-sketch", "paper-sketch"])
@pytest.mark.parametrize("answer", ["letters", "skip"])
def test_both_samples_read_as_before_with_just_letters_or_skip(name, answer) -> None:
    """Recorded Jev answers; every later question skipped, so the layout is the letters' alone."""
    reading = read_sketch(load_image(ROOT / "docs" / "samples" / f"{name}.png"))
    jev = lambda: DecisionClient(replay_settings(), ledger=None)  # noqa: E731
    memo, answers, asked = {}, {}, []
    while (result := read_stage.read_upload(reading, memo, answers, jev)).layout is None:
        memo = result.memo
        if result.question:
            key, kind = result.question["key"], result.question["ask"]["kind"]
            asked.append(kind)
            walls = just_letters(result.question["ask"]) if answer == "letters" else "skip"
            answers[key] = walls if kind == "letter_wall" else "skip"
    assert asked[0] == "letter_wall" and asked.count("letter_wall") == 1
    before = read_markers(reading, jev())
    assert result.layout == {**before.model_dump(mode="json"), "outside": []}


def a_on_a_short_wall() -> Image.Image:
    """An 80 px A on a 97 px wall, a B on the left and an X on the right."""
    page = np.full((1000, 1500), 255, np.uint8)
    _draw_b(page, 200, 220, 80)
    _draw_x(page, 1200, 300, 60)
    _stroke(page, 600, 500, 697, 503)
    _draw_a(page, 608, 500, 80)
    return Image.fromarray(page).convert("RGB")


@pytest.mark.parametrize("keep", [True, False])
def test_keep_the_wall_under_an_a_keeps_it_and_places_the_marker(client, monkeypatch, keep):
    image = a_on_a_short_wall()
    reading = read_sketch(np.asarray(image))
    order = sorted(range(len(reading.cutouts)), key=lambda i: reading.cutouts[i].box_px[0])
    labels = [""] * len(order)
    for label, i in zip("BAX", order, strict=True):
        labels[i] = label
    use_jev(monkeypatch, FakeJev(labels))
    run = start(client, image)
    picks = json.loads(just_letters(run["question"]))
    a = reading.cutouts[order[1]]
    picks[f"c{order[1]}"] = "keep" if keep else "letter"
    run = past_letter_wall(client, run, json.dumps(picks))
    while run["status"] == "waiting" and run["stage"] == "read_question":
        run = past_outside(client, run, "skip")
    assert (run["status"], run["stage"]) == ("waiting", "approve")
    layout = client.get(f"/runs/{run['id']}").json()["layout"]
    assert layout["markers"]["spawn_a"] == list(a.position[:2])
    wall_ends = [[list(w.a), list(w.b)] for w in reading.walls]
    assert len(a.walls) == len(wall_ends) == 6  # the wall and the A's strokes, read as one mark
    assert [[w["a"], w["b"]] for w in layout["walls"]] == (wall_ends if keep else [])


def test_letters_pause_the_run_and_the_answer_resumes_it(client, monkeypatch) -> None:
    labels = true_labels(paper())
    wrong = ["other" if x == "A" else x for x in labels]  # Jev misses the A: the count is off
    use_jev(monkeypatch, FakeJev(wrong))
    run = start(client, paper())
    assert (run["status"], run["stage"]) == ("waiting", "read_question")
    question = run["question"]
    assert (question["kind"], question["round"], question["skip"]) == ("letters", 0, "skip")
    assert "found 0 of A" in question["question"]
    options = question["options"]
    assert [o["read"] for o in options] == wrong
    assert all(o["image"].startswith("data:image/png;base64,") for o in options)
    assert all(len(o["image"]) < 6000 for o in options)  # kept small: it is stored per question
    assert all(o["context_image"].startswith("data:image/jpeg;base64,") for o in options)
    assert all(len(o["position"]) == 2 and o["radius"] > 0 for o in options)
    assert [o["lost"] for o in options] == [x == "X" for x in labels]  # the paper X: 2 m, no shape
    reading = read_sketch(np.asarray(paper()))
    assert question["size_m"] == list(reading.size_m)
    assert question["walls"] == [  # as read, in metres to the centimetre
        [[round(c, 2) for c in w.a], [round(c, 2) for c in w.b]] for w in reading.walls
    ]
    assert question["walls"]
    assert [o["position"] for o in options] == [list(c.position[:2]) for c in reading.cutouts]
    assert run["versions"] == []  # nothing is read until the user answers

    picks = {o["id"]: label for o, label in zip(options, labels, strict=True)}
    partial = {k: v for k, v in picks.items() if v != "other"}  # every mark needs a label
    a, x = labels.index("A"), labels.index("X")
    bad_answers = [
        "A",
        "{not json",
        "[" * (read_stage.MAX_LETTERS_ANSWER - 1),  # deep nesting: refused, not a server error
        json.dumps({**picks, "c99": "A"}),
        json.dumps(partial),
        json.dumps({**picks, f"c{x}": "A"}),  # two A, no X
        json.dumps({**picks, f"c{x}": "other"}),  # no X
        json.dumps({**picks, f"c{a}": "Z"}),  # not a letter
    ]
    for bad in bad_answers:
        response = send(client, run, bad)
        assert response.status_code == 422, bad[:40]
        assert response.json()["error"]["code"] == "invalid_answer"
    too_big = send(client, run, "[" * 200_000)  # over the body limit
    assert (too_big.status_code, too_big.json()["error"]["code"]) == (413, "too_large")
    assert settle(client, run["id"])["status"] == "waiting"  # a refused answer changes nothing
    assert send(client, run, json.dumps(picks)).status_code == 202
    run = past_outside(client, past_letter_wall(client, settle(client, run["id"])))
    assert (run["status"], run["stage"], run["question"]["round"]) == ("waiting", "approve", 1)
    assert client.get(f"/runs/{run['id']}").json()["layout"] == replayed_layout()


def test_a_lost_mark_labelled_other_is_left_out(client, monkeypatch) -> None:
    """The user calls the tiny X "other" and a box X: the box becomes X, the tiny mark goes."""
    labels = true_labels(paper())
    use_jev(monkeypatch, FakeJev(["other"] * len(labels)))
    run = start(client, paper())
    options = run["question"]["options"]
    tiny = labels.index("X")
    box = next(i for i, o in enumerate(options) if labels[i] == "other" and not o["lost"])
    picks = {
        o["id"]: ("other" if i == tiny else "X" if i == box else labels[i])
        for i, o in enumerate(options)
    }
    assert send(client, run, json.dumps(picks)).status_code == 202
    run = past_outside(client, past_letter_wall(client, settle(client, run["id"])))
    layout = client.get(f"/runs/{run['id']}").json()["layout"]
    assert layout["markers"]["objective"] == options[box]["position"]
    before = replayed_layout()
    assert len(layout["covers"]) == len(before["covers"]) - 1  # the box is the marker now
    tx, ty = options[tiny]["position"]
    ends = [p for w in layout["walls"] for p in (w["a"], w["b"])]
    assert all(abs(x - tx) > 1 or abs(y - ty) > 1 for x, y in ends)  # nothing left of the mark


def test_skipping_the_letters_fails_the_run_with_a_reason(client, monkeypatch) -> None:
    use_jev(monkeypatch, FakeJev(["other"] * 7))
    run = start(client, paper())
    assert send(client, run, "skip").status_code == 202
    run = settle(client, run["id"])
    assert run["status"] == "failed"
    assert "A, B and X" in run["error"]


def test_a_sketch_without_marks_fails_without_asking(client) -> None:
    run = start(client, Image.new("RGB", (400, 300), "white"))
    assert run["status"] == "failed"
    assert "Found 0 small marks" in run["error"]


def box_m(box) -> tuple[float, float, float, float]:
    return tuple(v / PX_PER_M for v in box)


def inside(polygon, box) -> bool:
    x0, y0, x1, y1 = box_m(box)
    return all(x0 - 0.5 <= x <= x1 + 0.5 and y0 - 0.5 <= y <= y1 + 0.5 for x, y in polygon)


@pytest.mark.parametrize(
    ("box", "answer", "walls", "covers"),
    [
        (COVER_BOX, "room", 4, -1),  # the closed outline becomes four walls
        (COVER_BOX, "block", 0, 0),  # already a solid shape
        (WALLS_BOX, "block", 0, 1),  # filled with a full-height cover
        (WALLS_BOX, "room", 0, 0),  # a room with a missing door stays as drawn
        (WALLS_BOX, "skip", 0, 0),
    ],
)
def test_block_or_room_pauses_and_the_answer_decides(
    client, monkeypatch, box, answer, walls, covers
) -> None:
    image = paper(box)
    use_jev(monkeypatch, FakeJev(true_labels(image), lean="room"))
    run = past_letter_wall(client, start(client, image))
    assert (run["status"], run["stage"]) == ("waiting", "read_question")
    question = run["question"]
    assert (question["kind"], question["round"]) == ("block_or_room", 0)
    assert [o["id"] for o in question["options"]] == ["block", "room"]
    for option in question["options"]:
        assert option["suggestion"] == "room"
        assert len(option["area"]["polygon"]) >= 3 and inside(option["area"]["polygon"], box)
        assert option["area"]["area_m2"] >= 50
    assert send(client, run, answer).status_code == 202
    run = past_outside(client, settle(client, run["id"]), "map")
    assert (run["status"], run["stage"]) == ("waiting", "approve")
    layout = client.get(f"/runs/{run['id']}").json()["layout"]
    before = as_drawn(image)
    assert len(layout["walls"]) - len(before["walls"]) == walls
    assert len(layout["covers"]) - len(before["covers"]) == covers
    if covers == 1:
        assert layout["covers"][-1]["height"] == "full"
        assert inside(layout["covers"][-1]["points"], box)
    assert layout["markers"] == before["markers"]


def test_questions_survive_a_restart_and_jev_is_asked_and_billed_once(
    settings, monkeypatch, tmp_path
) -> None:
    """Letters, then block or room; the runner is closed in each pause and opened anew."""
    image = paper(WALLS_BOX)
    labels = true_labels(image)
    jev = FakeJev(["other" if x == "B" else x for x in labels])
    use_jev(monkeypatch, jev, billed=True)
    upload = tmp_path / "sketch.png"
    image.save(upload)

    async def begin(runner: PipelineRunner):
        run_id, graph_input = runner.create(upload=str(upload))
        return await runner.run(run_id, graph_input)

    run = with_runner(settings, begin)
    assert (run.status, run.stage, run.question["kind"]) == ("waiting", "read_question", "letters")
    picks = {o["id"]: x for o, x in zip(run.question["options"], labels, strict=True)}
    first_id = run.question["interrupt_id"]
    run = with_runner(settings, lambda r: r.answer(run.id, first_id, json.dumps(picks)))
    assert (run.status, run.question["kind"]) == ("waiting", "letter_wall")
    assert run.question["interrupt_id"] != first_id
    walls = just_letters(run.question)
    run = with_runner(settings, lambda r: r.answer(run.id, run.question["interrupt_id"], walls))
    assert (run.status, run.question["kind"]) == ("waiting", "block_or_room")
    run = with_runner(settings, lambda r: r.answer(run.id, run.question["interrupt_id"], "block"))
    assert (run.status, run.question["kind"]) == ("waiting", "outside")
    run = with_runner(settings, lambda r: r.answer(run.id, run.question["interrupt_id"], "outside"))
    assert (run.status, run.stage) == ("waiting", "approve")
    assert len(jev.requests) == 2  # one letters call, one block-or-room call, never repeated
    state = with_runner(settings, lambda r: r.state(run.id))
    answers = {
        "letters": json.dumps(picks),
        "letter_wall": walls,
        "area:0": "block",
        "outside:0": "outside",
    }
    assert state["read_answers"] == answers
    assert state["read_question"] is None
    billed = CallStore(settings.runs_dir / RUNS_DB).total(run.id)
    assert billed == pytest.approx(2 * CALL_COST)
    assert run.cost_usd == pytest.approx(billed)  # the run counts each call once


def test_a_read_that_fails_after_asking_jev_keeps_the_cost(client, monkeypatch) -> None:
    """Skip fails the run in a later pass: the letters call is still on the run, and only once."""
    jev = FakeJev(["other"] * 7)
    use_jev(monkeypatch, jev, billed=True)
    run = start(client, paper())
    assert run["cost_usd"] == pytest.approx(CALL_COST)
    send(client, run, "skip")
    run = settle(client, run["id"])
    assert (run["status"], run["cost_usd"]) == ("failed", pytest.approx(CALL_COST))
    assert len(jev.requests) == 1


def test_too_few_marks_fail_before_jev_is_asked(client, monkeypatch) -> None:
    jev = FakeJev([])
    use_jev(monkeypatch, jev, billed=True)
    image = Image.new("RGB", (800, 450), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((100, 100, 130, 130), outline=(0, 0, 0), width=3)  # one small box
    run = start(client, image)
    assert run["status"] == "failed" and "small marks" in run["error"]
    assert (jev.requests, run["cost_usd"]) == ([], 0.0)


def outside_pass(answers: dict[str, str], memo: dict[str, Any]) -> Any:
    """The outside phase on a layout whose 61 m² region is reached only through two others."""
    layout = loose_outline(1619)
    placed = type("Placed", (), {"to_layout": lambda self, markers: layout})()
    p = type("Pass", (), {})()
    p.markers, p.placed, p.memo, p.answers, p.layout = layout.markers, placed, memo, answers, None
    return p


@pytest.mark.parametrize(
    "reply, outside",
    [("outside", [0, 1, 2]), ("map:1", [2]), ("map:2", [1]), ("skip", [1, 2])],
)
def test_outside_answers_that_clash_ask_once_more_and_the_reply_changes_one(reply, outside):
    memo: dict[str, Any] = {}
    answers = {"outside:0": "map", "outside:1": "outside", "outside:2": "outside"}
    asked = [read_stage._outside(outside_pass(answers, memo))]  # the same prompt on every pass
    asked += [read_stage._outside(outside_pass(answers, memo))]
    assert asked[0] == asked[1]
    assert asked[0]["key"] == "outside_clash:0"
    assert (asked[0]["ask"]["kind"], asked[0]["ask"]["skip"]) == ("outside_clash", "skip")
    assert asked[0]["ask"]["note"].startswith("You said it is part of the map")
    p = outside_pass({**answers, "outside_clash:0": reply}, memo)
    assert read_stage._outside(p) is None
    points = [tuple(q["point"]) for q in memo["outside"]]
    assert p.layout.outside == [points[i] for i in outside]


def test_outside_answers_that_do_not_clash_ask_nothing_more():
    memo: dict[str, Any] = {}
    answers = {"outside:0": "outside", "outside:1": "outside", "outside:2": "map"}
    p = outside_pass(answers, memo)
    assert read_stage._outside(p) is None
    assert len(p.layout.outside) == 2


def shapes_pass(reading: Reading, memo: dict[str, Any], answers: dict[str, str]) -> Any:
    p = type("Pass", (), {})()
    p.markers, p.placed, p.memo, p.answers, p.called = object(), reading, memo, answers, False
    return p


def a_reading(n_walls: int, covers: list[Cover]) -> Reading:
    return Reading(
        size_m=(80.0, 60.0),
        walls=[Wall(a=(1.0, 1.0), b=(2.0, 2.0))] * n_walls,
        covers=covers,
        marker_candidates=[],
        pixels=None,  # type: ignore[arg-type]
    )


def area_memo(kind: str, cover: int | None, outline: list[tuple[float, float]]) -> dict[str, Any]:
    return {
        "kind": kind,
        "area_m2": 100.0,
        "text": "?",
        "cover": cover,
        "outline": [list(x) for x in outline],
        "suggestion": "room",
        "probabilities": {},
    }


def ring(n: int) -> list[tuple[float, float]]:
    return [(10.0 + i % 8, 10.0 + i // 8) for i in range(n)]


def test_a_room_answer_that_makes_too_many_walls_fails_in_plain_words() -> None:
    cover = Cover(points=ring(20), height="low")
    p = shapes_pass(
        a_reading(MAX_WALLS - 10, [cover]),
        {"shapes": [area_memo("cover", 0, ring(20))]},
        {"area:0": "room"},
    )
    with pytest.raises(read_stage.ReadError, match="too much in it to check: 160 walls"):
        read_stage._shapes(p)


def test_a_block_answer_with_too_many_corners_fails_in_plain_words() -> None:
    p = shapes_pass(
        a_reading(3, []),
        {"shapes": [area_memo("walls", None, ring(MAX_COVER_POINTS + 1))]},
        {"area:0": "block"},
    )
    with pytest.raises(read_stage.ReadError, match="corners on one cover"):
        read_stage._shapes(p)


def test_an_answer_within_the_caps_still_goes_through() -> None:
    cover = Cover(points=ring(20), height="low")
    memo = {"shapes": [area_memo("cover", 0, ring(20))]}
    p = shapes_pass(a_reading(5, [cover]), memo, {"area:0": "room"})
    assert read_stage._shapes(p) is None
    assert len(p.placed.walls) == 25 and p.placed.covers == []


def blob_reading(fallback_cover: Cover | None, fallback_walls: tuple[Wall, ...], n_walls: int):
    """Three letter marks and a fourth blob that is no letter and gives back a cover or walls."""
    box = (0, 0, 1, 1)
    image = np.zeros((1, 1))
    marks = [Cutout((5.0 * i, 5.0, 1.0), box, image, "marker", i, None, ()) for i in range(3)]
    marks.append(
        Cutout((20.0, 5.0, 1.0), box, image, "marker", 3, None, (), fallback_cover, fallback_walls)
    )
    reading = a_reading(n_walls, [])
    return replace(reading, cutouts=marks)


LETTER_LABELS = [Letter(i, label, 1.0, {}) for i, label in enumerate(["A", "B", "X", "other"])]


def test_a_blob_whose_cover_is_over_the_corner_cap_fails_before_any_question() -> None:
    wavy = Cover.model_construct(points=ring(MAX_COVER_POINTS + 1), height="low")
    reading = blob_reading(wavy, (), 3)
    with pytest.raises(read_stage.ReadError, match="corners on one cover"):
        check_markers(reading, LETTER_LABELS)
    with pytest.raises(read_stage.ReadError, match="corners on one cover"):
        place_markers(reading, {"A": 0, "B": 1, "X": 2}, keep={0})


def test_a_blob_that_gives_back_walls_over_the_wall_cap_fails_in_plain_words() -> None:
    walls = (Wall(a=(1.0, 1.0), b=(2.0, 2.0)),) * 3
    reading = blob_reading(None, walls, MAX_WALLS)
    with pytest.raises(read_stage.ReadError, match=f"{MAX_WALLS + 3} walls, and a map can have"):
        check_markers(reading, LETTER_LABELS)


def test_a_block_answer_builds_a_checked_cover() -> None:
    p = shapes_pass(
        a_reading(3, []), {"shapes": [area_memo("walls", None, ring(2))]}, {"area:0": "block"}
    )
    with pytest.raises(ValidationError):
        read_stage._shapes(p)


def _boxed(paper: int, ink: int) -> tuple[np.ndarray, np.ndarray]:
    """The context picture of a 20 px mark in the middle of a flat crop, and the crop itself."""
    image = np.full((100, 100, 3), paper, np.uint8)
    image[40:60, 40:60] = ink
    cutout = SimpleNamespace(box_px=(40, 40, 20, 20))
    reading = SimpleNamespace(image=image, cutouts=[cutout])
    url = read_stage._context_image(reading, 0)  # type: ignore[arg-type]
    assert url
    shown = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGB")
    return np.asarray(shown).astype(int), image.astype(int)


@pytest.mark.parametrize(("paper", "ink"), [(235, 30), (25, 225)])
def test_the_letter_box_rings_the_mark_without_covering_it(paper: int, ink: int) -> None:
    shown, image = _boxed(paper, ink)
    assert np.abs(shown[40:60, 40:60] - image[40:60, 40:60]).mean() < 8  # the mark is untouched
    assert np.abs(shown[36:40, 40:60] - read_stage.OUTLINE).sum(axis=-1).mean() < 40  # magenta
    assert np.abs(shown[34:36, 40:60] - 255).mean() < 25  # the white edge outside it
    assert np.abs(shown[40:60, 60:64] - read_stage.OUTLINE).sum(axis=-1).mean() < 40
