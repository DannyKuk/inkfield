"""Rule 9 against the example layouts of what counts as one passage."""

import math
import random

import pytest

from app.layout import Layout
from app.rules.base import run_rule
from tests.rule9_cases import CASES, MAIN_WRONG, TURNED_WRONG, box, boxes, hall, matched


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
    if case.width is not None:
        assert f"only {case.width:.1f} m wide" in r.explanation, r.explanation


def turned(layout: Layout) -> Layout:
    """The layout mirrored across its diagonal (x and y swapped)."""
    d = layout.model_dump(mode="json")
    swap = lambda p: [p[1], p[0]]  # noqa: E731
    d["size_m"] = swap(d["size_m"])
    d["walls"] = [{"a": swap(w["a"]), "b": swap(w["b"])} for w in d["walls"]]
    d["covers"] = [{**c, "points": [swap(p) for p in c["points"]]} for c in d["covers"]]
    d["markers"] = {k: swap(v) for k, v in d["markers"].items()}
    d["outside"] = [swap(p) for p in d["outside"]]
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
    d["outside"] = [move(p) for p in d["outside"]]
    return Layout.model_validate(d)


def test_every_known_failure_names_a_case():
    assert set(MAIN_WRONG) | set(TURNED_WRONG) <= {c.id for c in CASES}


# --- narrow halls at any angle ----------------------------------------------------------------

HALL_CENTRE = (30.0, 25.0)
HALL_DOORS = [(19.0, 19.5), (20.0, 20.5), (22.0, 25.0), (30.0, 30.0), (40.5, 41.0)]


def _turn(deg: float):
    a = math.radians(deg)
    cx, cy = HALL_CENTRE
    return lambda p: (
        cx + (p[0] - cx) * math.cos(a) - (p[1] - cy) * math.sin(a),
        cy + (p[0] - cx) * math.sin(a) + (p[1] - cy) * math.cos(a),
    )


@pytest.mark.parametrize("door", [0.6, 1.0])
@pytest.mark.parametrize("doors", HALL_DOORS, ids=[f"{t}-{b}" for t, b in HALL_DOORS])
@pytest.mark.parametrize("deg", [0, 15, 30, 45, 60, 75])
@pytest.mark.parametrize("clear", [0.5, 0.6, 0.8, 1.0])
def test_rule9_a_narrow_hall_at_any_angle_has_its_doors_and_one_lane(clear, deg, doors, door):
    """A closed hall 24 m long and `clear` m wide with a door in each long wall: three markers."""
    top_x, bottom_x = doors
    walls, _ = hall([(top_x, door)], [(bottom_x, door)], clear=clear, x0=18.0, x1=42.0, top=24.0)
    turn = _turn(deg)
    outline = [{"a": list(p), "b": list(q)} for p, q in box(1.0, 1.0, 59.0, 49.0)]
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [60.0, 50.0],
            "walls": outline + [{"a": list(turn(p)), "b": list(turn(q))} for p, q in walls],
            "covers": [],
            "markers": {"spawn_a": [3.0, 3.0], "spawn_b": [57.0, 47.0], "objective": [10.0, 2.0]},
        }
    )
    r = run_rule(9, layout)
    back = _turn(-deg)
    found = [back(p) for p in r.location]
    low = 24.0 + clear + 0.4
    assert len(found) == 3, f"{len(found)} markers at {r.location}"
    for d in ((top_x, 24.0), (bottom_x, low)):
        near = [p for p in found if math.dist(p, d) <= 0.3]
        assert near, f"no marker at the door {d}: {found}"
        found.remove(near[0])
    x, y = found[0]
    assert 17.9 <= x <= 42.1 and 24.1 <= y <= low - 0.1, f"lane marker off the hall: {(x, y)}"
