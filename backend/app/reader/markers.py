"""Jev reads the small cutouts as A, B, X or other: the only text on the sketch that is read."""

import io
from collections.abc import Collection, Sequence, Sized
from dataclasses import dataclass, replace

import numpy as np
from PIL import Image

from app.layout import Cover, Layout, Markers, over_a_cap
from app.llm.decision import AskUser, Choice, ChoiceAnswer, DecisionClient, Picture
from app.prompts import load_prompt, prompt_options, prompt_sections
from app.reader.sketch import Cutout, Reading

TOO_MUCH = "The sketch has too much in it to check"
TOO_MUCH_FIX = (
    "Draw fewer or straighter lines (a wavy line is read as many short walls) and try again."
)


class ReadError(ValueError):
    """The sketch cannot become a layout; the message is for the user."""


def refuse_over_cap(walls: Sized, covers: Sequence[Cover]) -> None:
    if too_many := over_a_cap(walls, covers):
        raise ReadError(f"{TOO_MUCH}: {too_many}. {TOO_MUCH_FIX}")


LETTERS = ("A", "B", "X")
OTHER = "other"
CUTOUT_PX = 160  # the width a cutout is sent at; Jev reads these as well as full-size crops
KEEP_SIZE = 1.3  # lone letters on a sheet of same-size letters measure at most 1.19
SPECK_PENS = 4.0  # long side in pen widths: pen dots measure at most 2.8, the smallest drawing 6.9
SPECK_INK = 30  # px of the part's own ink: specks hold at most 22, the smallest drawing 37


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


def ask_letters(reading: Reading, client: DecisionClient) -> list[Letter]:
    """Every cutout goes to Jev in one request; one `Letter` per cutout, in the reading's order."""
    if not reading.cutouts:
        return []
    prompt = load_prompt("marker_cutouts")
    names = [f"cutout_{i:02d}" for i in range(len(reading.cutouts))]
    state: list[str | Picture] = [prompt_sections(prompt.render(name=names[0]))["intro"]]
    questions = {}
    for name, cutout in zip(names, reading.cutouts, strict=True):
        text = prompt_sections(prompt.render(name=name))
        state += [text["label"], _picture(cutout.image)]
        questions[name] = Choice(
            instructions=text["question"], options=prompt_options(text["options"])
        )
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
    if lost := lost_drawings(reading, set(at.values())):
        reason = f"{len(lost)} small drawn part(s) are not A, B or X and cannot be kept as shapes."
        return MarkerQuestion(reason, _candidates(reading, letters))
    placed, markers = place_markers(reading, at)
    return placed.to_layout(markers)


def _candidates(reading: Reading, letters: list[Letter]) -> tuple[Candidate, ...]:
    """Every cutout, with Jev's label as a hint: Jev's probabilities never narrow the choice."""
    return tuple(
        Candidate(x.index, reading.cutouts[x.index], x.label, x.probabilities) for x in letters
    )


def specks(reading: Reading) -> list[int]:
    """Marker blobs with nothing to give back, under `SPECK_PENS` pens long and `SPECK_INK` px."""
    floor = SPECK_PENS * reading.pixels.pen_px if reading.pixels is not None else 0.0
    return [
        i
        for i, c in enumerate(reading.cutouts)
        if c.read_as == "marker"
        and c.fallback_cover is None
        and not c.fallback_walls
        and max(c.box_px[2], c.box_px[3]) < floor
        and c.ink_px < SPECK_INK
    ]


def lost_drawings(reading: Reading, letters: set[int]) -> list[int]:
    """Marker blobs that are no letter, no speck and have no cover or walls to give back."""
    dust = set(specks(reading))
    return [
        i
        for i, c in enumerate(reading.cutouts)
        if c.read_as == "marker"
        and i not in letters
        and i not in dust
        and c.fallback_cover is None
        and not c.fallback_walls
    ]


def skip_keeps(reading: Reading, at: dict[str, int]) -> set[int]:
    """Letter marks at least `KEEP_SIZE` times the bigger of the other two: walls kept on skip."""
    size = {i: reading.cutouts[i].size_px for i in at.values()}
    return {i for i in size if size[i] >= KEEP_SIZE * max(v for j, v in size.items() if j != i)}


def place_markers(
    reading: Reading, at: dict[str, int], keep: Collection[int] = ()
) -> tuple[Reading, Markers]:
    """Marker points replace the letters' walls and covers; other marker blobs give theirs back.

    `at` maps "A", "B" and "X" to cutout indices. A letter in `keep` (a wall was drawn under it)
    keeps what its mark was read as. A blob that is no letter and has nothing to give back is left
    out (see `lost_drawings`).
    """
    gone = [reading.cutouts[i] for i in at.values() if i not in keep]
    drop_walls = {w for c in gone for w in c.walls}
    drop_covers = {c.cover for c in gone if c.cover is not None}
    walls = [w for i, w in enumerate(reading.walls) if i not in drop_walls]
    covers = [c for i, c in enumerate(reading.covers) if i not in drop_covers]
    for cutout in reading.cutouts:
        if cutout.read_as == "marker" and not any(cutout is c for c in gone):
            covers += [cutout.fallback_cover] if cutout.fallback_cover else []
            walls += cutout.fallback_walls
    refuse_over_cap(walls, covers)  # blobs give back what the reader never counted
    point = {name: reading.cutouts[i].position[:2] for name, i in at.items()}
    markers = Markers(spawn_a=point["A"], spawn_b=point["B"], objective=point["X"])
    return replace(reading, walls=walls, covers=covers, markers_confirmed=True), markers
