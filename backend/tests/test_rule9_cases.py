"""Rule 9 against the example layouts of what counts as one passage."""

import random

import pytest

from app.layout import Layout
from app.rules.base import run_rule
from tests.rule9_cases import CASES, MAIN_WRONG, TURNED_WRONG, boxes, matched


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            c,
            id=c.id,
            marks=[pytest.mark.xfail(strict=True, reason=MAIN_WRONG[c.id])]
            if c.id in MAIN_WRONG
            else [],
        )
        for c in CASES
    ],
)
def test_rule9_case(case):
    r = run_rule(9, case.layout())
    assert matched(r.location, case.expect), f"{len(r.location)} markers at {r.location}"


def turned(layout: Layout) -> Layout:
    """The layout mirrored across its diagonal (x and y swapped)."""
    d = layout.model_dump(mode="json")
    swap = lambda p: [p[1], p[0]]  # noqa: E731
    d["size_m"] = swap(d["size_m"])
    d["walls"] = [{"a": swap(w["a"]), "b": swap(w["b"])} for w in d["walls"]]
    d["covers"] = [{**c, "points": [swap(p) for p in c["points"]]} for c in d["covers"]]
    d["markers"] = {k: swap(v) for k, v in d["markers"].items()}
    return Layout.model_validate(d)


def reversed_drawing(layout: Layout) -> Layout:
    """The same layout with walls and cover outlines drawn in the opposite order."""
    d = layout.model_dump(mode="json")
    d["walls"] = [{"a": w["b"], "b": w["a"]} for w in reversed(d["walls"])]
    d["covers"] = [{**c, "points": c["points"][::-1]} for c in reversed(d["covers"])]
    return Layout.model_validate(d)


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            c,
            id=c.id,
            marks=[pytest.mark.xfail(strict=True, reason=TURNED_WRONG[c.id])]
            if c.id in TURNED_WRONG
            else [],
        )
        for c in CASES
        if c.id not in MAIN_WRONG
    ],
)
def test_rule9_case_does_not_depend_on_direction_or_drawing_order(case):
    swapped = [tuple((y0, x0, y1, x1) for x0, y0, x1, y1 in boxes(a)) for a in case.expect]
    r = run_rule(9, turned(case.layout()))
    assert matched(r.location, swapped), f"turned: {r.location}"
    r = run_rule(9, reversed_drawing(case.layout()))
    assert matched(r.location, case.expect), f"reversed: {r.location}"
    r = run_rule(9, shuffled(case.layout()))
    assert matched(r.location, case.expect), f"shuffled: {r.location}"
    dx, dy = SHIFT
    moved = [
        tuple((x0 + dx, y0 + dy, x1 + dx, y1 + dy) for x0, y0, x1, y1 in boxes(a))
        for a in case.expect
    ]
    r = run_rule(9, shifted(case.layout()))
    assert matched(r.location, moved), f"shifted: {r.location}"


SHIFT = (0.37, 0.21)  # off the 0.5 m walk grid's lines


def shuffled(layout: Layout) -> Layout:
    """The same layout with its walls and covers in another order."""
    d = layout.model_dump(mode="json")
    random.Random(7).shuffle(d["walls"])
    random.Random(7).shuffle(d["covers"])
    return Layout.model_validate(d)


def shifted(layout: Layout) -> Layout:
    """The layout moved by SHIFT, so it sits differently on the walk grid."""
    d = layout.model_dump(mode="json")
    move = lambda p: [p[0] + SHIFT[0], p[1] + SHIFT[1]]  # noqa: E731
    d["size_m"] = [d["size_m"][0] + 1.0, d["size_m"][1] + 1.0]
    d["walls"] = [{"a": move(w["a"]), "b": move(w["b"])} for w in d["walls"]]
    d["covers"] = [{**c, "points": [move(p) for p in c["points"]]} for c in d["covers"]]
    d["markers"] = {k: move(v) for k, v in d["markers"].items()}
    return Layout.model_validate(d)


def test_every_known_failure_names_a_case():
    assert set(MAIN_WRONG) | set(TURNED_WRONG) <= {c.id for c in CASES}
