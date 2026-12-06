"""The read stage: the code reader, Jev's letters, walls under them, block or room, then outside.

Each pass reads the sketch again (code only) and replays the earlier answers, so the graph can
pause on one question at a time. Jev's answers are kept in the state: no call is made twice.
"""

import asyncio
import base64
import io
import json
import logging
import math
import os
import pickle
import signal
import sys
import tempfile
from collections.abc import Callable, Collection, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from app.layout import MAX_SIDE_M, Cover, Layout, Markers, Wall
from app.llm.cost import ledger_for
from app.llm.decision import DecisionClient
from app.reader import Reading
from app.reader.markers import (
    LETTERS,
    OTHER,
    Letter,
    MarkerQuestion,
    ReadError,
    ask_letters,
    check_markers,
    lost_drawings,
    place_markers,
    refuse_over_cap,
    skip_keeps,
)
from app.reader.outside import (
    OPTIONS as OUTSIDE_OPTIONS,
)
from app.reader.outside import (
    OutsideQuestion,
    apply_outside_answers,
    clash_ask,
    find_outside_questions,
    outside_ask,
    settle_clashes,
)
from app.reader.shapes import ShapeQuestion, ask_block_or_room
from app.reader.sketch import note_boxes
from app.settings import Settings

log = logging.getLogger(__name__)

SKIP = "skip"
SKETCH_IMAGE = "sketch.png"  # in the run's folder: the image the reader read
ROUND = 0  # questions while reading come before the first fix round
THUMB_PX = 96  # longest side of a cutout picture in a question
CONTEXT_PX = 200  # longest side of the wider picture of a letter in the wall question
CONTEXT_PAD = 2.0  # that picture reaches this many mark-sizes past the mark on every side
OUTLINE = (214, 20, 120)  # the mark's box in that picture
OUTLINE_HALO = (255, 255, 255)  # a white edge round the box for dark crops
OUTLINE_WIDTH = 4
OUTLINE_EDGE = 2
NOTE_OUTLINE = (0, 90, 230)  # thin boxes round each part a note answer takes out
NOTE_OUTLINE_WIDTH = 2
MAX_LETTERS_ANSWER = 10_000  # characters; a pick per mark is about 12
WALL_PICKS = ("letter", "keep")  # per letter mark: just the letter, or keep the wall drawn there
WALL_QUESTION = "Does a wall touch any of these letters?"
WRITING_QUESTION = "Is this writing a note, or part of the map?"
WRITING_OPTIONS = {"note": "A note: leave it off the map", "map": "Part of the map: read it"}
WRITING_PX = 480  # longest side of the picture of a line of writing: big enough to read it
WRITING_PAD = 2.0  # band heights of sketch round the line in its picture, so nearby walls show
AREA_LABELS = {"block": "Solid block", "room": "Room with a missing door"}
BACKEND_DIR = Path(__file__).resolve().parents[2]  # the child imports `app` from here
WORKER_ARGS = ("-m", "app.agent.read_worker")
TIMEOUT_S = 60.0  # a sketch reads in about a second; random noise takes minutes
STDERR_TAIL_BYTES = 2000  # of the child's stderr, kept for the log


def decision_client(run_id: str, settings: Settings) -> DecisionClient:
    """Jev for one run, its calls on the run's ledger. Tests replace this."""
    return DecisionClient(settings, ledger=ledger_for(run_id, settings))


@dataclass(frozen=True)
class ReadResult:
    question: dict[str, Any] | None  # {"key", "ask"}; `ask` is the interrupt value
    layout: dict[str, Any] | None  # set once nothing is left to ask
    memo: dict[str, Any]  # Jev's answers, kept in the state
    cost_usd: float  # spent on this pass
    again: bool = False  # Jev was asked: store its answers and cost, then read again
    markers: tuple[int, ...] = ()  # cutouts read as A, B and X so far; none before they are picked


class _Pass:
    """One pass over the sketch with the answers so far."""

    def __init__(
        self,
        reading: Reading,
        memo: dict[str, Any],
        answers: dict[str, str],
        client: Callable[[], DecisionClient],
    ) -> None:
        self.reading = reading
        self.memo, self.answers = dict(memo), answers
        self._make_client, self._client = client, None
        self._spent_before = 0.0
        self.placed: Reading = self.reading
        self.at: dict[str, int] | None = None  # "A", "B" and "X" to cutout indices
        self.markers: Markers | None = None
        self.layout: Layout | None = None  # set by the last phase
        self.called = False  # a phase asked Jev on this pass

    def client(self) -> DecisionClient:
        if self._client is None:
            self._client = self._make_client()
            self._spent_before = self._client.ledger.spent if self._client.ledger else 0.0
        return self._client

    def marked(self) -> tuple[int, ...]:
        return tuple(self.at.values()) if self.at else ()

    def spent(self) -> float:
        if self._client is None or self._client.ledger is None:
            return 0.0
        return self._client.ledger.spent - self._spent_before


def _ask(
    key: str, question: str, options: list[dict[str, Any]], kind: str, **extra: Any
) -> dict[str, Any]:
    ask = {"kind": kind, "round": ROUND, "question": question, "options": options, "skip": SKIP}
    return {"key": key, "ask": {**ask, **extra}}


def _thumbnail(image: np.ndarray) -> str:
    """A small grey PNG of a cutout as a data URL: a few kB, so it fits in the event log."""
    picture = Image.fromarray(image).convert("L")
    picture.thumbnail((THUMB_PX, THUMB_PX))
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def _context_image(reading: Reading, index: int) -> str | None:
    """The sketch round a mark, wide enough to tell a wall near it from one under it, boxed."""
    x, y, w, h = reading.cutouts[index].box_px
    return _boxed_image(reading, (x, y, w, h), max(w, h, 12) * CONTEXT_PAD, CONTEXT_PX)


def _boxed_image(
    reading: Reading,
    box: tuple[int, int, int, int],
    pad: float,
    size_px: int,
    parts: Sequence[tuple[int, int, int, int]] = (),
) -> str | None:
    """The sketch round a box, `pad` px past it on every side, with the box drawn on it, and a
    thin box round each of `parts`."""
    if reading.image is None:
        return None
    x, y, w, h = box
    height, width = reading.image.shape[:2]
    left, top = max(0, int(x - pad)), max(0, int(y - pad))
    right, bottom = min(width, int(x + w + pad)), min(height, int(y + h + pad))
    if right <= left or bottom <= top:
        return None
    picture = Image.fromarray(reading.image[top:bottom, left:right]).convert("RGB")
    scale = min(1.0, size_px / max(picture.size))
    size = (max(1, round(picture.width * scale)), max(1, round(picture.height * scale)))
    picture = picture.resize(size, Image.LANCZOS)
    x0, y0 = math.floor((x - left) * scale), math.floor((y - top) * scale)
    x1, y1 = math.ceil((x + w - left) * scale), math.ceil((y + h - top) * scale)
    draw = ImageDraw.Draw(picture)  # PIL draws a border inward: both rings sit outside the mark
    e, m = OUTLINE_WIDTH, OUTLINE_EDGE
    draw.rectangle(
        [x0 - e - m, y0 - e - m, x1 + e + m - 1, y1 + e + m - 1], outline=OUTLINE_HALO, width=m
    )
    draw.rectangle([x0 - e, y0 - e, x1 + e - 1, y1 + e - 1], outline=OUTLINE, width=e)
    t = NOTE_OUTLINE_WIDTH
    for px, py, pw, ph in parts:
        a, b = math.floor((px - left) * scale), math.floor((py - top) * scale)
        c, d = math.ceil((px + pw - left) * scale), math.ceil((py + ph - top) * scale)
        draw.rectangle([a - t, b - t, c + t - 1, d + t - 1], outline=NOTE_OUTLINE, width=t)
    out = io.BytesIO()
    picture.save(
        out, "JPEG", quality=70, subsampling=0
    )  # a photo: a PNG of it is ten times the size
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def _cutout_option(reading: Reading, index: int, read: str | None, lost: bool) -> dict[str, Any]:
    cutout = reading.cutouts[index]
    x, y, radius = cutout.position
    wide = _context_image(reading, index)
    return {
        "id": f"c{index}",
        "label": f"Mark {index + 1}",
        "image": _thumbnail(cutout.image),
        "read": read,
        "position": [x, y],
        "radius": radius,
        "lost": lost,
        **({"context_image": wide} if wide else {}),
    }


def _picks(question: dict[str, Any], answer: str, name: str, what: str) -> dict[str, Any]:
    """A JSON object with a pick for every option id; the values are checked by the caller."""
    if len(answer) > MAX_LETTERS_ANSWER:  # also keeps deeply nested JSON from the parser
        raise ValueError(f"the {name} answer is longer than {MAX_LETTERS_ANSWER} characters")
    try:
        picks = json.loads(answer)
    except ValueError, RecursionError:
        raise ValueError(f"the {name} answer must be a JSON object: option id to {what}") from None
    ids = {option["id"] for option in question["options"]}
    if not isinstance(picks, dict) or picks.keys() != ids:
        raise ValueError(f"the {name} answer must map every option id {sorted(ids)} to {what}")
    return picks


def letter_picks(question: dict[str, Any], answer: str) -> dict[str, str]:
    """The letters answer, `{"c0": "A", ...}` with a pick for every option, checked."""
    picks = _picks(question, answer, "letters", "a letter")  # a `lost` mark goes only if labelled
    if not all(value in (*LETTERS, OTHER) for value in picks.values()):
        raise ValueError(f"each pick must be one of {[*LETTERS, OTHER]}")
    if sorted(v for v in picks.values() if v != OTHER) != sorted(LETTERS):
        raise ValueError("pick exactly one A, one B and one X")
    return picks


def wall_picks(question: dict[str, Any], answer: str) -> dict[str, str]:
    """The letter-wall answer, `{"c2": "keep", ...}` with a pick for every letter mark, checked."""
    picks = _picks(question, answer, "letter_wall", "letter or keep")
    if not all(value in WALL_PICKS for value in picks.values()):
        raise ValueError(f"each pick must be one of {list(WALL_PICKS)}")
    return picks


ANSWER_CHECKS = {"letters": letter_picks, "letter_wall": wall_picks}  # more than an option id


# -- phases: each returns the next question, or None when it is done ---------------------------
def _writing(p: _Pass) -> dict[str, Any] | None:
    """A line of writing on the drawing: the user says note or map before anything reads it.

    The reader sets a note aside on the next pass (`notes`), so its letters never reach Jev.
    """
    found = p.reading.pixels.writing if p.reading.pixels is not None else []
    for i, line in enumerate(found):
        if line.inside and f"writing:{i}" not in p.answers:
            _, _, w, h = line.box
            pad = max(WRITING_PAD * h, (WRITING_PX - w) / 2)  # a short line: sketch to full width
            note = p.reading.pixels.note_ink.get(i) if p.reading.pixels is not None else None
            parts = note_boxes(note) if note is not None else []
            image = _boxed_image(p.reading, line.box, pad, WRITING_PX, parts)
            options = [{"id": k, "label": label} for k, label in WRITING_OPTIONS.items()]
            extra = {"image": image} if image else {}
            return _ask(f"writing:{i}", WRITING_QUESTION, options, kind="writing", **extra)
    return None


def notes(answers: dict[str, str]) -> tuple[int, ...]:
    """The lines of writing the user called notes, for the reader to set aside."""
    found = [k.removeprefix("writing:") for k, v in answers.items() if v == "note"]
    return tuple(sorted(int(i) for i in found if i.isdigit()))  # other keys keep their prefix


def _markers(p: _Pass) -> dict[str, Any] | None:
    """Exactly one A, one B and one X; when the count is off, the user labels the marks."""
    if (found := len(p.reading.cutouts)) < len(LETTERS):  # before paying for an answer
        raise ReadError(f"Found {found} small marks, so A, B and X can't all be on the sketch.")
    if (stored := p.memo.get("letters")) is None:
        letters = ask_letters(p.reading, p.client())
        p.memo["letters"] = [asdict(x) for x in letters]
        p.called = True
    else:
        letters = [Letter(**x) for x in stored]
    checked = check_markers(p.reading, letters)
    if isinstance(checked, Layout):
        at = {x.label: x.index for x in letters if x.label in LETTERS}
    else:
        question = _letters_question(p, checked, letters)
        answer = p.answers.get("letters")
        if answer is None:
            return question
        if answer == SKIP:
            raise ReadError("No marks were chosen as A, B and X: a map needs one of each.")
        picks = letter_picks(question["ask"], answer)
        at = {label: int(i.removeprefix("c")) for i, label in picks.items() if label in LETTERS}
    p.at = at
    return None


def _letters_question(p: _Pass, checked: MarkerQuestion, letters: list[Letter]) -> dict[str, Any]:
    """Every mark at once, with what Jev read; a mark marked `lost` is left out unless a letter."""
    read = {x.index: x.label for x in letters}
    lost = set(lost_drawings(p.reading, set()))
    options = [
        _cutout_option(p.reading, c.index, read.get(c.index), c.index in lost)
        for c in checked.candidates
    ]
    text = f"Which marks are A, B and X? {checked.reason}"
    on_map = {"size_m": list(p.reading.size_m), "walls": _wall_lines(p.reading.walls)}
    return _ask("letters", text, options, kind="letters", **on_map)


def _wall_lines(walls: list[Wall]) -> list[list[list[float]]]:
    """The walls as `[[x, y], [x, y]]` pairs in metres, to the centimetre, for a small preview."""
    return [[[round(c, 2) for c in w.a], [round(c, 2) for c in w.b]] for w in walls]


def _letter_walls(p: _Pass) -> dict[str, Any] | None:
    """Once per sheet: a wall drawn under a letter stays when the user says so. No model call."""
    assert p.at is not None
    kept = skip_keeps(p.reading, p.at)
    options = [_wall_option(p.reading, letter, p.at[letter], kept) for letter in LETTERS]
    question = _ask("letter_wall", WALL_QUESTION, options, kind="letter_wall")
    answer = p.answers.get("letter_wall")
    if answer is None:
        return question
    if answer == SKIP:
        keep = kept
    else:
        picks = wall_picks(question["ask"], answer)
        keep = {int(i.removeprefix("c")) for i, pick in picks.items() if pick == "keep"}
    p.placed, p.markers = place_markers(p.reading, p.at, keep)
    return None


def _wall_option(reading: Reading, letter: str, index: int, kept: set[int]) -> dict[str, Any]:
    option = _cutout_option(reading, index, letter, lost=False)
    del option["lost"]
    return {**option, "label": letter, "skip_keeps": index in kept}


def _shapes(p: _Pass) -> dict[str, Any] | None:
    """Large areas nobody can reach: the user says block or room, Jev's lean is only shown."""
    assert p.markers is not None
    if (stored := p.memo.get("shapes")) is None:
        stored = [_shape_memo(q) for q in ask_block_or_room(p.placed, p.markers, p.client())]
        p.memo["shapes"] = stored
        p.called = bool(stored)  # no area means no call
    walls, covers, gone = list(p.placed.walls), list(p.placed.covers), set()
    for i, area in enumerate(stored):
        answer = p.answers.get(f"area:{i}")
        if answer is None:
            return _area_question(i, area)
        if area["kind"] == "cover" and answer == "room":  # its outline becomes walls
            points = covers[area["cover"]].points
            walls += [Wall(a=points[j - 1], b=point) for j, point in enumerate(points)]
            gone.add(area["cover"])
        elif area["kind"] == "walls" and answer == "block":  # filled, so nobody walks in
            outline = [tuple(x) for x in area["outline"]]
            covers.append(Cover.model_construct(points=outline, height="full"))  # checked below
    covers = [c for j, c in enumerate(covers) if j not in gone]
    refuse_over_cap(walls, covers)
    covers = [Cover(points=c.points, height=c.height) for c in covers]  # now checked in full
    p.placed = replace(p.placed, walls=walls, covers=covers)
    return None


def _shape_memo(q: ShapeQuestion) -> dict[str, Any]:
    return {
        "kind": q.kind,
        "area_m2": q.area_m2,
        "text": q.text,
        "cover": q.cover,
        "outline": [list(point) for point in q.outline],
        "suggestion": q.suggestion,
        "probabilities": q.probabilities or {},
    }


def _area_question(i: int, area: dict[str, Any]) -> dict[str, Any]:
    """Both options carry the same area and Jev's lean, so each option can be drawn alone."""
    shape = {"polygon": area["outline"], "area_m2": area["area_m2"]}
    options = [
        {
            "id": choice,
            "label": label,
            "area": shape,
            "suggestion": area["suggestion"],
            "probability": area["probabilities"].get(choice),
        }
        for choice, label in AREA_LABELS.items()
    ]
    return _ask(f"area:{i}", area["text"], options, kind="block_or_room")


def _outside(p: _Pass) -> dict[str, Any] | None:
    """Ground markers walk to behind a closed gap: the user says if it is outside the map."""
    assert p.markers is not None
    layout = p.placed.to_layout(p.markers)
    if (stored := p.memo.get("outside")) is None:  # found once: a "map" answer stores nothing
        stored = [_outside_memo(q) for q in find_outside_questions(layout)]
        p.memo["outside"] = stored
    questions = [_outside_question(q) for q in stored]
    answers = []
    for i, question in enumerate(questions):
        answer = p.answers.get(f"outside:{i}")
        if answer is None:
            ask = outside_ask(question)
            return _ask(f"outside:{i}", ask["question"], ask["options"], kind=ask["kind"])
        answers.append(answer if answer in OUTSIDE_OPTIONS else None)  # skip keeps the ground
    replies: list[str] = []  # answers that cut off a region kept on the map: the user picks one
    while (reply := p.answers.get(f"outside_clash:{len(replies)}")) is not None:
        replies.append(reply)
    clash, answers = settle_clashes(layout, questions, answers, replies)
    if clash is not None:
        ask = clash_ask(questions, answers, clash)
        key = f"outside_clash:{len(replies)}"
        return _ask(key, ask["question"], ask["options"], kind=ask["kind"], note=ask["note"])
    p.layout = apply_outside_answers(layout, questions, answers)
    return None


def _outside_memo(q: OutsideQuestion) -> dict[str, Any]:
    return {
        "area_m2": q.area_m2,
        "point": list(q.point),
        "outline": [list(point) for point in q.outline],
        "gaps": [[list(a), list(b)] for a, b in q.gaps],
        "text": q.text,
        "walls": [[list(a), list(b)] for a, b in q.walls],
    }


def _outside_question(memo: dict[str, Any]) -> OutsideQuestion:
    def point(p: list[float]) -> tuple[float, float]:
        return float(p[0]), float(p[1])

    return OutsideQuestion(
        area_m2=memo["area_m2"],
        point=point(memo["point"]),
        outline=tuple(point(p) for p in memo["outline"]),
        gaps=tuple((point(a), point(b)) for a, b in memo["gaps"]),
        text=memo["text"],
        walls=tuple((point(a), point(b)) for a, b in memo["walls"]),
    )


# In order; a new kind of question: a phase.
PHASES = (_writing, _markers, _letter_walls, _shapes, _outside)


def _stop(proc: asyncio.subprocess.Process) -> None:
    """Kills the reader's process group."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:  # already gone, or a zombie group leader (PermissionError on macOS)
        pass


async def read_image(image: Path, notes: Collection[int] = ()) -> Reading:
    """The code reader on the stored image, in a child process a time limit or a cancel ends.

    `notes` are lines of writing the user called notes: the reader sets them aside.
    """
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        *WORKER_ARGS,
        str(image),
        *(str(i) for i in notes),
        cwd=BACKEND_DIR,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT_S)
    except TimeoutError:
        raise ReadError(
            f"Reading the sketch took longer than {TIMEOUT_S:.0f} seconds, so it was stopped."
            " A photo of a clean sheet with dark lines reads in a second or two."
        ) from None
    finally:  # also on a cancel: no reader left running
        if proc.returncode is None:
            _stop(proc)
            await proc.wait()
    if proc.returncode != 0:
        tail = err[-STDERR_TAIL_BYTES:].decode(errors="replace")
        log.warning("reading failed (exit %s): %s", proc.returncode, tail)
        raise ReadError(
            f"The sketch could not be read: the reader stopped with code {proc.returncode}."
        )
    reading: Reading = pickle.loads(out)  # our own child's output, never the user's bytes
    if max(reading.size_m) > MAX_SIDE_M:
        raise ReadError(
            f"The picture is too long and narrow: the map would be {reading.size_m[0]:g} by "
            f"{reading.size_m[1]:g} m, and the most is {MAX_SIDE_M:g} m on a side."
            " Take the photo closer to square."
        )
    refuse_over_cap(reading.walls, reading.covers)
    return reading


def keep_image(reading: Reading, path: Path) -> None:
    """Saves the image the reader read, pixels only, so the editor can draw it under the map."""
    if reading.image is None or path.exists():  # every pass reads again: save it once
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as tmp:
            Image.fromarray(reading.image).save(tmp, "PNG")  # no pnginfo, exif or icc_profile
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def read_upload(
    reading: Reading,
    memo: dict[str, Any],
    answers: dict[str, str],
    client: Callable[[], DecisionClient],
) -> ReadResult:
    """The next question, the layout once every question is answered, or `again` after a call.

    A pass that asked Jev ends right there, so its answer and cost reach the state even if a
    later step fails.
    """
    p = _Pass(reading, memo, answers, client)
    for phase in PHASES:
        question = phase(p)
        if p.called:
            return ReadResult(None, None, p.memo, p.spent(), True, p.marked())
        if question is not None:
            return ReadResult(question, None, p.memo, p.spent(), False, p.marked())
    assert p.layout is not None
    layout = p.layout.model_dump(mode="json")
    return ReadResult(None, layout, p.memo, p.spent(), False, p.marked())
