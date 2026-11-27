"""Ground behind a closed gap that markers walk to: the user says if it is outside the map."""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations
from typing import Any

import cv2
import numpy as np

from app.layout import Layout
from app.rules.config import Config
from app.rules.grid import Grid
from app.rules.map_area import CutOff, Gap, Point, cut_off_ground, lost_ground

KIND = "outside"
CLASH_KIND = "outside_clash"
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


def _area(question: OutsideQuestion) -> dict[str, Any]:
    return {
        "polygon": [list(p) for p in question.outline],
        "area_m2": question.area_m2,
        "gaps": [[list(a), list(b)] for a, b in question.gaps],
        "point": list(question.point),
        "walls": [[list(a), list(b)] for a, b in question.walls],
    }


def outside_ask(question: OutsideQuestion) -> dict[str, Any]:
    """The question for the read stage: both options carry the region, so each can be drawn."""
    area = _area(question)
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


@dataclass(frozen=True)
class Clash:
    """A region not answered "outside" that the "outside" answers cut off from every marker."""

    kept: int  # its question
    by: tuple[int, ...]  # the "outside" answers that cut it off: the fewest that, changed, keep it
    alone: bool = True  # each of `by` alone keeps it; False: only all of `by` together


def find_clashes(
    layout: Layout,
    questions: list[OutsideQuestion],
    answers: list[str | None],
    config: Config | None = None,
) -> list[Clash]:
    """Each region answered "part of the map" or skipped that the answers still take away."""
    outside = [i for i, a in enumerate(answers) if a == OUTSIDE]
    if len(outside) < 2:  # a lone answer never takes more than its question shows
        return []
    grid = Grid.from_layout(layout)
    regions = {c.point: c.region for c in cut_off_ground(layout, grid, config)}

    def lost(which: list[int]) -> np.ndarray:
        points = [questions[i].point for i in which]
        with_points = {**layout.model_dump(), "outside": [*layout.outside, *points]}
        return lost_ground(Layout.model_validate(with_points), grid, config)

    gone, found = lost(outside), []
    for k, question in enumerate(questions):
        region = regions.get(question.point)
        if answers[k] == OUTSIDE or region is None or not (region & gone).any():
            continue

        def keeps(change: set[int], region: np.ndarray = region) -> bool:
            return not (region & lost([i for i in outside if i not in change])).any()

        found.append(Clash(k, *_blocking(outside, keeps)))
    return found


def _blocking(
    outside: list[int], keeps: Callable[[set[int]], bool]
) -> tuple[tuple[int, ...], bool]:
    """The fewest "outside" answers that, changed, keep the region: each one when one is enough;
    else that set, or every answer in some smallest set when there are several."""
    for size in range(1, len(outside) + 1):
        if found := [set(c) for c in combinations(outside, size) if keeps(set(c))]:
            return tuple(sorted(set().union(*found))), size == 1
    return tuple(outside), False  # changing them all keeps any region


def clash_ask(
    questions: list[OutsideQuestion], answers: list[str | None], clash: Clash
) -> dict[str, Any]:
    """The clash for the read stage: leave the region off the map, or keep one "outside" answer's
    ground (all of them when no one alone keeps it) on the map instead."""
    kept = questions[clash.kept]
    said = "said it is part of the map" if answers[clash.kept] == MAP else "skipped it"
    sizes, names = _sizes(questions, clash.by)
    note = (
        f"You {said}, but markers can reach it only through ground you called outside: the "
        + " and the ".join(names)
        + " (outlined). Skip leaves it off the map."
    )
    others = [
        {
            "polygon": [list(p) for p in questions[j].outline],
            "area_m2": questions[j].area_m2,
            "label": size,
        }
        for j, size in zip(clash.by, sizes, strict=True)
    ]
    area = {**_area(kept), "others": others}
    options = [{"id": OUTSIDE, "label": OPTIONS[OUTSIDE], "area": area}]
    for j, name in zip(clash.by if clash.alone else [], names, strict=False):
        options.append({"id": f"{MAP}:{j}", "label": f"Keep the {name} on the map"})
    if not clash.alone:
        ids = ",".join(map(str, clash.by))
        options.append({"id": f"{MAP}:{ids}", "label": "Keep all of that on the map"})
    text = "Your answers clash: is the tinted ground outside the map after all?"
    return {"kind": CLASH_KIND, "question": text, "note": note, "options": options}


def _sizes(questions: list[OutsideQuestion], which: tuple[int, ...]) -> tuple[list[str], list[str]]:
    """Each region's size as shown on its outline, and as named in the text: told apart by a
    tenth of a m², else by where it lies, when two would read the same."""
    m2 = [questions[j].area_m2 for j in which]
    sizes = [f"{_half_up(a)}\u00a0m²" for a in m2]  # a size stays on one line
    if len(set(sizes)) == len(sizes):
        return sizes, sizes
    sizes = [f"{_half_up(a * 10) / 10:.1f}\u00a0m²" for a in m2]
    if len(set(sizes)) == len(sizes):
        return sizes, sizes
    points = np.array([questions[j].point for j in which])
    names = []
    for size, (dx, dy) in zip(sizes, points - points.mean(axis=0), strict=True):
        if abs(dx) >= abs(dy):  # y points down
            names.append(f"{size} on the {'right' if dx > 0 else 'left'}")
        else:
            names.append(f"{size} at the {'bottom' if dy > 0 else 'top'}")
    return sizes, names


def _half_up(x: float) -> int:
    """Rounded as the app rounds (half up), not Python's half to even."""
    return int(np.floor(x + 0.5))


def settle_clashes(
    layout: Layout,
    questions: list[OutsideQuestion],
    answers: list[str | None],
    replies: list[str],
    config: Config | None = None,
) -> tuple[Clash | None, list[str | None]]:
    """The answers with the user's replies to the clashes, in order, and the clash still to ask
    about (None: none left). A skip lets that region go and moves on to the next clash."""
    answers, let_go = list(answers), set()

    def next_clash() -> Clash | None:
        clashes = find_clashes(layout, questions, answers, config)
        return next((c for c in clashes if c.kept not in let_go), None)

    for reply in replies:
        if (clash := next_clash()) is None:
            break
        if reply == OUTSIDE:
            answers[clash.kept] = OUTSIDE
        elif reply.startswith(f"{MAP}:"):
            for j in reply.removeprefix(f"{MAP}:").split(","):
                answers[int(j)] = MAP
        else:
            let_go.add(clash.kept)
    return next_clash(), answers
