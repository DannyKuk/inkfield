"""Writing on the sheet: a line off the drawing is set aside, a line on it is asked about."""

import asyncio
import json
from functools import cache
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.agent import read_stage
from app.main import create_app
from app.reader import Reading, load_image, read_sketch
from app.reader.ink import ink_layers
from app.settings import Settings
from tests.test_api_runs import settle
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
