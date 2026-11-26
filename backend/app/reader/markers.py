"""Jev reads the small cutouts as A, B, X or other: the only text on the sketch that is read."""

import io
import re
from dataclasses import dataclass, replace

import numpy as np
from PIL import Image

from app.layout import Layout, Markers
from app.llm.decision import AskUser, Choice, ChoiceAnswer, DecisionClient, Picture
from app.prompts import load_prompt
from app.reader.sketch import Cutout, Reading

LETTERS = ("A", "B", "X")
OTHER = "other"
CUTOUT_PX = 160  # the width a cutout is sent at; Jev reads these as well as full-size crops


@dataclass(frozen=True)
class Letter:
    """What Jev made of one cutout, `reading.cutouts[index]`; no `label` if it gave no answer."""

    index: int
    label: str | None  # "A", "B", "X" or "other"
    confidence: float
    probabilities: dict[str, float]
    reason: str = ""  # why there is no label


def _picture(image: np.ndarray) -> Picture:
    crop = Image.fromarray(image).convert("RGB")
    height = max(1, round(CUTOUT_PX * crop.height / crop.width))
    out = io.BytesIO()
    crop.resize((CUTOUT_PX, height), Image.LANCZOS).save(out, "PNG")
    return Picture(out.getvalue())


def _sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (\w+)\n", text, flags=re.MULTILINE)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2], strict=True)}


def _options(text: str) -> dict[str, str]:
    return dict(line[2:].split(": ", 1) for line in text.splitlines() if line.startswith("- "))


def ask_letters(reading: Reading, client: DecisionClient) -> list[Letter]:
    """Every cutout goes to Jev in one request; one `Letter` per cutout, in the reading's order."""
    if not reading.cutouts:
        return []
    prompt = load_prompt("marker_cutouts")
    names = [f"cutout_{i:02d}" for i in range(len(reading.cutouts))]
    state: list[str | Picture] = [_sections(prompt.render(name=names[0]))["intro"]]
    questions = {}
    for name, cutout in zip(names, reading.cutouts, strict=True):
        text = _sections(prompt.render(name=name))
        state += [text["label"], _picture(cutout.image)]
        questions[name] = Choice(instructions=text["question"], options=_options(text["options"]))
    answers = client.decide(state, questions)
    return [_letter(i, answers[name]) for i, name in enumerate(names)]


def _letter(index: int, answer) -> Letter:
    if isinstance(answer, AskUser):
        return Letter(index, None, 0.0, {}, answer.reason)
    assert isinstance(answer, ChoiceAnswer)  # a Choice question gets a ChoiceAnswer or AskUser
    return Letter(index, answer.choice, answer.confidence, dict(answer.probabilities))


@dataclass(frozen=True)
class Candidate:
    """A cutout the user may pick as a marker, with what Jev made of it."""

    index: int  # into `reading.cutouts`
    cutout: Cutout
    label: str | None
    probabilities: dict[str, float]


@dataclass(frozen=True)
class MarkerQuestion:
    """The markers are not certain: the user says which cutout is A, B and X."""

    reason: str
    candidates: tuple[Candidate, ...]


def read_markers(reading: Reading, client: DecisionClient) -> Layout | MarkerQuestion:
    """The layout when Jev finds exactly one A, one B and one X, else a question for the user."""
    return check_markers(reading, ask_letters(reading, client))


def check_markers(reading: Reading, letters: list[Letter]) -> Layout | MarkerQuestion:
    """Exactly one A, one B and one X, an answer for every cutout and no drawing lost, else ask."""
    by_label: dict[str, list[int]] = {name: [] for name in LETTERS}
    for letter in letters:
        if letter.label in by_label:
            by_label[letter.label].append(letter.index)
    unanswered = [x for x in letters if x.label is None]
    wrong = {name: len(found) for name, found in by_label.items() if len(found) != 1}
    if unanswered or wrong:
        found = ", ".join(f"{len(by_label[name])} of {name}" for name in LETTERS)
        reason = f"Expected one A, one B and one X, found {found}."
        if unanswered:
            reason += f" Jev gave no answer for {len(unanswered)} of {len(letters)} cutouts."
        return MarkerQuestion(reason, _candidates(reading, letters))
    at = {name: found[0] for name, found in by_label.items()}
    if lost := _lost_drawings(reading, set(at.values())):
        reason = f"{len(lost)} small drawn part(s) are not A, B or X and cannot be kept as shapes."
        return MarkerQuestion(reason, _candidates(reading, letters))
    return _layout(reading, at)


def _candidates(reading: Reading, letters: list[Letter]) -> tuple[Candidate, ...]:
    """Every cutout, with Jev's label as a hint: Jev's probabilities never narrow the choice."""
    return tuple(
        Candidate(x.index, reading.cutouts[x.index], x.label, x.probabilities) for x in letters
    )


def _lost_drawings(reading: Reading, letters: set[int]) -> list[int]:
    """Marker blobs that are no letter and have no cover or walls to give back."""
    return [
        i
        for i, c in enumerate(reading.cutouts)
        if c.read_as == "marker"
        and i not in letters
        and c.fallback_cover is None
        and not c.fallback_walls
    ]


def _layout(reading: Reading, at: dict[str, int]) -> Layout:
    """Marker points replace the letters' walls and covers; other marker blobs give theirs back."""
    letter_cutouts = [reading.cutouts[i] for i in at.values()]
    drop_walls = {w for c in letter_cutouts for w in c.walls}
    drop_covers = {c.cover for c in letter_cutouts if c.cover is not None}
    walls = [w for i, w in enumerate(reading.walls) if i not in drop_walls]
    covers = [c for i, c in enumerate(reading.covers) if i not in drop_covers]
    for cutout in reading.cutouts:
        if cutout.read_as == "marker" and not any(cutout is c for c in letter_cutouts):
            covers += [cutout.fallback_cover] if cutout.fallback_cover else []
            walls += cutout.fallback_walls
    point = {name: reading.cutouts[i].position[:2] for name, i in at.items()}
    markers = Markers(spawn_a=point["A"], spawn_b=point["B"], objective=point["X"])
    return replace(reading, walls=walls, covers=covers, markers_confirmed=True).to_layout(markers)
