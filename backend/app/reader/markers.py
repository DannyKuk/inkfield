"""Jev reads the small cutouts as A, B, X or other: the only text on the sketch that is read."""

import io
import re
from dataclasses import dataclass

import numpy as np
from PIL import Image

from app.llm.decision import AskUser, Choice, ChoiceAnswer, DecisionClient, Picture
from app.prompts import load_prompt
from app.reader.sketch import Reading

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
