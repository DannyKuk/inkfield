"""Ground behind a closed gap that markers walk to: the user says if it is outside the map."""

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from app.layout import Layout
from app.rules.config import Config
from app.rules.grid import Grid
from app.rules.map_area import CutOff, Gap, Point, cut_off_ground

KIND = "outside"
OUTSIDE, MAP = "outside", "map"
OPTIONS = {OUTSIDE: "Outside the map", MAP: "Part of the map"}
CONTEXT_M = 10.0  # walls this close to the region's box are sent along, to draw round it


@dataclass(frozen=True)
class OutsideQuestion:
    """One region: `point` goes into the layout's `outside` list if the user picks "outside"."""

    area_m2: float  # the ground markers walk to today
    point: Point
    outline: tuple[Point, ...]  # the region's polygon in metres, to show it
    gaps: tuple[Gap, ...]  # where the outline is taken to run, to draw dashed
    text: str
    walls: tuple[Gap, ...] = ()  # the walls round it, for context


def find_outside_questions(layout: Layout, config: Config | None = None) -> list[OutsideQuestion]:
    """One question per region of cut-off ground worth asking about, biggest first."""
    grid = Grid.from_layout(layout)
    return [_question(layout, grid, cut) for cut in cut_off_ground(layout, grid, config)]


def _question(layout: Layout, grid: Grid, cut: CutOff) -> OutsideQuestion:
    outline = _outline(grid, cut.region)
    gaps = "gaps" if len(cut.gaps) > 1 else "gap"
    text = "Is the tinted ground outside the map?"
    text += f" Markers can walk through the dashed {gaps} to {cut.walked_m2:.0f} m² of ground."
    return OutsideQuestion(
        cut.walked_m2, cut.point, outline, cut.gaps, text, _walls_near(layout, outline)
    )


def _walls_near(layout: Layout, outline: tuple[Point, ...]) -> tuple[Gap, ...]:
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    x0, x1, y0, y1 = (
        min(xs) - CONTEXT_M,
        max(xs) + CONTEXT_M,
        min(ys) - CONTEXT_M,
        max(ys) + CONTEXT_M,
    )
    return tuple(
        (w.a, w.b)
        for w in layout.walls
        if max(w.a[0], w.b[0]) >= x0
        and min(w.a[0], w.b[0]) <= x1
        and max(w.a[1], w.b[1]) >= y0
        and min(w.a[1], w.b[1]) <= y1
    )


def _outline(grid: Grid, region: np.ndarray) -> tuple[Point, ...]:
    """The region's cells traced as one polygon (its biggest part), in metres."""
    contours, _ = cv2.findContours(
        region.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    biggest = max(contours, key=cv2.contourArea)
    points = cv2.approxPolyDP(biggest, 1.0, closed=True)[:, 0, :]
    if len(points) < 3:
        points = biggest[:, 0, :]
    return tuple(grid.centre_of((int(r), int(c))) for c, r in points)


def outside_ask(question: OutsideQuestion) -> dict[str, Any]:
    """The question for the read stage: both options carry the region, so each can be drawn."""
    area = {
        "polygon": [list(p) for p in question.outline],
        "area_m2": question.area_m2,
        "gaps": [[list(a), list(b)] for a, b in question.gaps],
        "point": list(question.point),
        "walls": [[list(a), list(b)] for a, b in question.walls],
    }
    options = [{"id": i, "label": label, "area": area} for i, label in OPTIONS.items()]
    return {"kind": KIND, "question": question.text, "options": options}


def apply_outside_answers(
    layout: Layout, questions: list[OutsideQuestion], answers: list[str | None]
) -> Layout:
    """The layout with a point for every region answered "outside"; no answer keeps the ground."""
    if len(answers) != len(questions):
        raise ValueError("one answer (or None) per question")
    bad = {a for a in answers if a is not None and a not in OPTIONS}
    if bad:
        raise ValueError(f"an answer must be one of {sorted(OPTIONS)}, got {sorted(bad)}")
    points = [q.point for q, a in zip(questions, answers, strict=True) if a == OUTSIDE]
    return Layout.model_validate({**layout.model_dump(), "outside": [*layout.outside, *points]})
