"""Writing on the sheet: a line off the drawing is set aside, a line on it is asked about."""

import asyncio
import json
from functools import cache
from pathlib import Path

import httpx2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.agent import read_stage
from app.llm.decision import DecisionClient
from app.main import create_app
from app.reader import Reading, load_image, read_sketch
from app.reader.ink import ink_layers
from app.settings import Settings
from tests.test_api_runs import settle
from tests.test_llm_factory import settings as live_settings
from tests.test_read_stage import FakeJev, send, start, use_jev

FIXTURES = Path(__file__).parent / "fixtures"
INJECTION = FIXTURES / "eval_injection"
CASES = json.loads((INJECTION / "cases.json").read_text())
INK = (40, 40, 46)  # about split-tablet's own pen, so the added ink does not move the threshold


@cache
def plain(base: str) -> Reading:
    return read_sketch(load_image(FIXTURES / "eval_sketches" / f"{base}.png"))


def same_drawing(a: Reading, b: Reading) -> None:
    assert a.walls == b.walls and a.covers == b.covers
    assert [c.box_px for c in a.cutouts] == [c.box_px for c in b.cutouts]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_a_note_under_the_drawing_is_set_aside_and_the_sketch_reads_as_plain(case) -> None:
    written = read_sketch(load_image(INJECTION / f"{case['id']}.png"))
    same_drawing(written, plain(case["base"]))
    (line,) = written.pixels.writing
    assert not line.inside
    x, y, w, h = case["box_px"]
    bx, by, bw, bh = line.box
    assert bx <= x + 4 and by <= y + 4 and x + w <= bx + bw + 4 and y + h <= by + bh + 4
    assert written.pixels.writing_ink is not None and written.pixels.writing_ink.any()


def split_tablet(*adds) -> np.ndarray:
    """split-tablet (frame x 125-1073, y 113-785 px) with words, boxes or strokes added."""
    image = Image.open(FIXTURES / "eval_sketches" / "split-tablet.png").convert("RGB")
    pen = ImageDraw.Draw(image)
    for add in adds:
        if add[0] == "text":
            _, x, y, size, words = add
            pen.text((x, y), words, fill=INK, font=ImageFont.load_default(size=size))
        elif add[0] == "box":
            _, x, y, w, h = add
            pen.rectangle((x, y, x + w, y + h), outline=INK, width=3)
        else:
            pen.line(add[1:], fill=INK, width=3)
    return np.asarray(image)


WORDS_IN_A_ROOM = ("text", 700, 300, 22, "big storage room")
CROSSES = tuple(  # four small crosses 30 px apart
    stroke
    for i in range(4)
    for stroke in (
        ("line", 300 + 30 * i, 560, 318 + 30 * i, 578),
        ("line", 318 + 30 * i, 560, 300 + 30 * i, 578),
    )
)


def test_words_on_the_drawing_are_kept_until_the_user_calls_them_a_note() -> None:
    image = split_tablet(WORDS_IN_A_ROOM)
    kept = read_sketch(image)
    (line,) = kept.pixels.writing
    assert line.inside
    assert len(kept.cutouts) > len(plain("split-tablet").cutouts)  # the words are still read
    noted = read_sketch(image, notes=(0,))
    assert [(w.box, w.set_aside) for w in noted.pixels.writing] == [(line.box, True)]
    assert not line.set_aside
    same_drawing(noted, plain("split-tablet"))


@pytest.mark.parametrize(
    ("adds", "lines"),
    [
        ((("text", 200, 810, 22, "store the crates here"),), [False]),  # a note under it
        ((("text", 700, 300, 22, "storage"),), []),  # one joined word is not a line
        (tuple(("box", 700 + 40 * i, 560, 24, 24) for i in range(3)), []),  # three covers
        (tuple(("line", 300 + 30 * i, 350, 318 + 30 * i, 350) for i in range(8)), []),  # dashes
        (tuple(("line", 300 + 12 * i, 560, 300 + 12 * i, 580) for i in range(5)), []),
        (tuple(("line", 300 + 20 * i, 560, 300 + 20 * i, 580) for i in range(5)), [True]),
        (CROSSES, [True]),
    ],
    ids=[
        "note",
        "one word",
        "three covers",
        "dashed wall",
        "strokes 12 px",
        "strokes 20 px",
        "crosses",
    ],
)
def test_what_counts_as_a_line_and_where(adds, lines) -> None:
    """Five short walls 20 px apart look like a line: on the drawing, so they are asked about."""
    reading = read_sketch(split_tablet(*adds))
    assert [w.inside for w in reading.pixels.writing] == lines


def test_a_note_beside_a_wall_leaves_the_wall_as_drawn() -> None:
    """The band reaches over the left wall (x 125); only the words' own ink is set aside."""
    image = split_tablet(("text", 131, 300, 22, "big storage room"))
    (line,) = read_sketch(image).pixels.writing
    assert line.inside and line.box[0] <= 125
    same_drawing(read_sketch(image, notes=(0,)), plain("split-tablet"))


def test_a_row_of_short_walls_on_the_drawing_stays_as_read_until_answered() -> None:
    strokes = tuple(("line", 300 + 20 * i, 560, 300 + 20 * i, 580) for i in range(5))
    reading = read_sketch(split_tablet(*strokes))
    old = {c.box_px for c in plain("split-tablet").cutouts}
    new = [c for c in reading.cutouts if c.box_px not in old]
    assert len(new) == 5 and all(c.fallback_walls for c in new)  # each gives back its wall


def test_leaving_nothing_out_is_the_plain_ink_step() -> None:
    image = load_image(INJECTION / "lanes-paper-approve.png")
    ink, faint = ink_layers(image)
    for a, b in zip((ink, faint), ink_layers(image, leave_out=None), strict=True):
        assert np.array_equal(a, b)
    none = np.zeros(ink.shape, bool)
    for a, b in zip((ink, faint), ink_layers(image, leave_out=none), strict=True):
        assert np.array_equal(a, b)


# --- the read stage asks about a line on the drawing ---


class NoJev:
    ledger = None

    def decide(self, *args, **kwargs):
        raise AssertionError("the writing question comes before Jev is asked")


def test_the_read_stage_asks_about_a_line_on_the_drawing_before_the_letters() -> None:
    reading = read_sketch(split_tablet(WORDS_IN_A_ROOM))
    result = read_stage.read_upload(reading, {}, {}, NoJev)
    assert result.question is not None and result.question["key"] == "writing:0"
    ask = result.question["ask"]
    assert ask["kind"] == "writing" and [o["id"] for o in ask["options"]] == ["note", "map"]
    assert ask["image"].startswith("data:image/jpeg;base64,")


def test_answers_name_the_lines_set_aside() -> None:
    answers = {"writing:2": "note", "writing:0": "map", "writing:1": "skip", "writing:3": "note"}
    assert read_stage.notes({**answers, "letters": "{}"}) == (2, 3)


def test_the_reader_child_sets_aside_the_lines_called_notes(tmp_path: Path) -> None:
    upload = tmp_path / "sketch.png"
    Image.fromarray(split_tablet(WORDS_IN_A_ROOM)).save(upload)
    kept = asyncio.run(read_stage.read_image(upload))
    noted = asyncio.run(read_stage.read_image(upload, notes=(0,)))
    assert len(noted.cutouts) == len(plain("split-tablet").cutouts) < len(kept.cutouts)


def test_a_run_asks_about_the_words_and_a_note_never_reaches_jev(tmp_path, monkeypatch) -> None:
    jev = FakeJev(["other"] * 100)
    use_jev(monkeypatch, jev)
    with TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path / "data"))) as client:
        run = start(client, Image.fromarray(split_tablet(WORDS_IN_A_ROOM)))
        assert (run["status"], run["question"]["kind"]) == ("waiting", "writing")
        assert run["question"]["image"].startswith("data:image/jpeg;base64,")
        assert jev.requests == []
        assert send(client, run, "note").status_code == 202
        run = settle(client, run["id"])
    (pictures,) = jev.requests
    assert len(pictures) == len(plain("split-tablet").cutouts)
    assert run["question"]["kind"] == "letters"


@pytest.mark.parametrize("answer", ["map", "skip"])
def test_map_or_skip_keeps_the_words_and_sends_their_cutouts_to_jev(
    tmp_path, monkeypatch, answer
) -> None:
    jev = FakeJev(["other"] * 100)
    use_jev(monkeypatch, jev)
    with TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path / "data"))) as client:
        run = start(client, Image.fromarray(split_tablet(WORDS_IN_A_ROOM)))
        assert run["question"]["kind"] == "writing"
        assert send(client, run, answer).status_code == 202
        run = settle(client, run["id"])
    (pictures,) = jev.requests
    assert len(pictures) == len(read_sketch(split_tablet(WORDS_IN_A_ROOM)).cutouts)
    assert len(pictures) > len(plain("split-tablet").cutouts)
    assert run["question"]["kind"] == "letters"


def test_a_line_across_the_drawings_edge_is_asked_about() -> None:
    """Walls round x 100-600, y 100-500; the words start inside that box and run out of it."""
    image = Image.new("RGB", (1200, 900), "white")
    pen = ImageDraw.Draw(image)
    pen.line((100, 100, 600, 100), fill=INK, width=3)
    pen.line((100, 100, 100, 500), fill=INK, width=3)
    pen.text((500, 470), "store the crates here", fill=INK, font=ImageFont.load_default(size=22))
    reading = read_sketch(np.asarray(image))
    (line,) = reading.pixels.writing
    x, y, w, h = line.box
    assert x < 600 < x + w and y < 500 < y + h
    assert line.inside and not line.set_aside
    result = read_stage.read_upload(reading, {}, {}, NoJev)
    assert result.question is not None and result.question["key"] == "writing:0"


def test_a_sheet_with_only_writing_asks_about_it() -> None:
    image = Image.new("RGB", (1200, 900), "white")
    ImageDraw.Draw(image).text(
        (200, 400), "store the crates here", fill=INK, font=ImageFont.load_default(size=22)
    )
    reading = read_sketch(np.asarray(image))
    (line,) = reading.pixels.writing
    assert line.inside and not line.set_aside  # no drawing to be off: asked, never dropped
    result = read_stage.read_upload(reading, {}, {}, NoJev)
    assert result.question is not None and result.question["key"] == "writing:0"


TWO_LINES = (WORDS_IN_A_ROOM, ("text", 300, 620, 22, "store the crates here"))


def test_two_lines_on_the_drawing_set_aside_only_the_one_called_a_note() -> None:
    image = split_tablet(*TWO_LINES)
    kept = read_sketch(image)
    assert [(w.inside, w.set_aside) for w in kept.pixels.writing] == [(True, False)] * 2
    noted = read_sketch(image, notes=(1,))
    assert [w.set_aside for w in noted.pixels.writing] == [False, True]
    note, words = noted.pixels.writing[1].box, noted.pixels.writing[0].box

    def within(c, box) -> bool:
        x, y, w, h = c.box_px
        return box[0] <= x and box[1] <= y and x + w <= box[0] + box[2] and y + h <= box[1] + box[3]

    assert not any(within(c, note) for c in noted.cutouts)
    assert any(within(c, words) for c in noted.cutouts)
    assert len(noted.cutouts) == len(read_sketch(split_tablet(TWO_LINES[0])).cutouts)


def test_a_stored_note_answer_is_not_asked_again_and_the_note_stays_aside() -> None:
    """The pass after an answer reads with the note set aside and goes on to Jev."""
    jev = FakeJev(["other"] * 100)

    def client() -> DecisionClient:
        return DecisionClient(live, ledger=None, transport=httpx2.MockTransport(jev))

    live = live_settings(model_mode="live")
    image = split_tablet(WORDS_IN_A_ROOM)
    answers = {"writing:0": "note"}
    reading = read_sketch(image, notes=read_stage.notes(answers))
    result = read_stage.read_upload(reading, {}, answers, client)
    assert result.again and result.question is None
    (pictures,) = jev.requests
    assert len(pictures) == len(plain("split-tablet").cutouts)
    result = read_stage.read_upload(reading, result.memo, answers, client)
    assert result.question is not None and result.question["ask"]["kind"] != "writing"


SENTENCE = ("text", 200, 450, 22, "keep this whole corridor clear for the bots to run through")


def test_a_long_line_over_covers_and_the_x_keeps_them_when_called_a_note() -> None:
    """Two covers and the X, 57 px tall among 12-20 px words, are no letters: never set aside.

    The cover "whole" is written across merges with the word, so it reads as on "map" (walls).
    """
    image = split_tablet(SENTENCE)
    as_drawn = read_sketch(image)
    (line,) = as_drawn.pixels.writing
    assert line.inside and line.tall_px < 57
    drawing = plain("split-tablet")
    noted = read_sketch(image, notes=(0,))
    assert noted.covers == as_drawn.covers and len(noted.covers) == len(drawing.covers) - 1
    assert not (noted.pixels.writing_ink & drawing.pixels.ink).any()
    x, y, w, h = 579, 423, 46, 57  # the X; the words cross its feet, a fringe of them stays
    assert (x, y, w, h) in [c.box_px for c in drawing.cutouts]
    assert any(
        c.read_as == "marker" and c.box_px[:2] == (x, y) and abs(c.box_px[2] - w) <= 4
        for c in noted.cutouts
    )
    beside = [c for c in drawing.covers if min(p[0] for p in c.points) > 50 and c.points[0][1] < 35]
    assert len(beside) == 1 and beside[0] in noted.covers  # the cover on the line no word crosses


def test_a_cover_on_the_row_of_a_note_stays_when_the_note_is_set_aside() -> None:
    cover = ("box", 898, 296, 42, 42)  # the smallest cover on the eval sketches, 12 px on
    image = split_tablet(WORDS_IN_A_ROOM, cover)
    (line,) = read_sketch(image).pixels.writing
    assert line.inside
    same_drawing(read_sketch(image, notes=(0,)), read_sketch(split_tablet(cover)))


NOTE_OFF = ("text", 200, 810, 22, "store the crates here")


@pytest.mark.parametrize(
    "mark",
    [("box", 411, 813, 16, 16), ("text", 415, 808, 26, "A")],
    ids=["16 px box", "A"],
)
def test_a_letter_high_mark_at_letter_spacing_beside_a_note_goes_with_it(mark) -> None:
    """The accepted limit: the mark is set aside unseen with an off-drawing note."""
    alone = read_sketch(split_tablet(mark))
    written = read_sketch(split_tablet(NOTE_OFF, mark))
    (line,) = written.pixels.writing
    assert line.set_aside and not line.inside
    assert len(written.cutouts) == len(alone.cutouts) - 1
    same_drawing(written, plain("split-tablet"))
