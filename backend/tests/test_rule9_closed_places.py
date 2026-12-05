"""Rule 9 shuts every place under the closed width between two obstacles, not only the narrowest."""

import random

import pytest

from app.layout import Layout
from app.rules.base import RuleContext, run_rule
from app.rules.gaps import build_index, find_gaps, obstacles, rounded
from tests.rule9_cases import CASES, MAIN_WRONG, matched, pocket_u
from tests.test_rule9_edge_noise import nudged

ROWS = [
    "sealed-u-seam-0.4",
    "sealed-u-seam-0.3",
    "sealed-u-seam-0.23",
    "sealed-u-arms-off-0.4",
    "sealed-u-arms-off-0.3-0.4",
    "sealed-slit-into-strip",
    "sealed-slit-into-strip-lane",
    "touch-tilted-crate",
    "sealed-u-slit-0.45",
    "sealed-u-arms-off-0.6",
    "sealed-u-door",
    "sealed-u-wall-door-0.4",
    "sealed-u-wall-door-0.3",
    "door-crate-slot-by-jamb",
    "door-crate-slot-under-door",
    "door-crate-slots-both-sides",
]
BY_ID = {c.id: c for c in CASES}


@pytest.mark.parametrize(
    "case_id",
    [
        pytest.param(
            k,
            marks=[pytest.mark.xfail(strict=True, reason=MAIN_WRONG[k])] if k in MAIN_WRONG else [],
        )
        for k in ROWS
    ],
)
def test_a_closed_place_row_reads_the_same_after_float_noise(case_id):
    case = BY_ID[case_id]
    d = case.layout().model_dump(mode="json")
    for k in range(3):
        r = run_rule(9, Layout.model_validate(nudged(d, random.Random(f"{case_id}-{k}"))))
        assert matched(r.location, case.expect), f"nudge {k}: {r.location}"


def seams(layout: Layout) -> list[tuple[float, float]]:
    index = build_index(obstacles(layout))
    return sorted(
        (round(g.middle[0], 2), round(g.middle[1], 2))
        for g in find_gaps(RuleContext(layout), 2.0, index)
        if rounded(g.width) < 0.5
    )


def test_a_u_touching_the_wall_has_its_short_arms_slot_shut():
    # the left arm stands on the wall, so the pair touches; the right arm's 0.4 m slot is shut too
    layout = BY_ID["sealed-u-seam-0.4"].layout()
    assert any(20.0 <= x <= 21.0 and y < 1.6 for x, y in seams(layout))


def test_both_short_arms_of_a_u_are_shut_not_only_the_narrowest():
    layout = Layout.model_validate(
        BY_ID["sealed-u"].layout().model_dump(mode="json")
        | {"covers": [{"points": pocket_u(left=0.3, right=0.4), "height": "full"}]}
    )
    found = seams(layout)
    assert any(16.0 <= x <= 17.0 and y < 1.6 for x, y in found), found
    assert any(20.0 <= x <= 21.0 and y < 1.6 for x, y in found), found


def test_a_slot_of_half_a_metre_stays_open():
    layout = BY_ID["sealed-u-slit-0.45"].layout()
    assert not any(20.0 <= x <= 21.0 and y < 1.7 for x, y in seams(layout))


def test_a_door_beside_a_crates_slot_is_not_shut():
    # the slot between the crate and the wall is shut, the door beside it is not
    layout = BY_ID["door-crate-slot-by-jamb"].layout()
    found = seams(layout)
    assert any(17.0 <= x <= 19.0 and 15.2 <= y <= 15.5 for x, y in found), found
    assert not any(19.3 <= x <= 20.7 for x, y in found), found
