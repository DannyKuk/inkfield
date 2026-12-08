import copy
import json
import math
from pathlib import Path

import pytest

from app.fixes.actions import (
    MAX_ACTIONS,
    MAX_COVER_POINTS,
    ActionRefused,
    AddCover,
    MoveCover,
    MoveObjective,
    MoveSpawn,
    ResizeCover,
    SetCoverHeight,
    apply_actions,
    check_round,
    parse_actions,
)
from app.layout import Layout

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)


def parsed(round_no: int, *raw: dict):
    return parse_actions(round_no, list(raw))


def applied(round_no: int, *raw: dict) -> Layout:
    return apply_actions(PAPER, round_no, parsed(round_no, *raw))


def refusal(round_no: int, *raw: dict) -> str:
    with pytest.raises(ActionRefused) as err:
        applied(round_no, *raw)
    return str(err.value)


def test_each_action_has_its_typed_model():
    assert isinstance(
        parsed(1, {"action": "move_spawn", "spawn": "b", "to": [50, 20]})[0], MoveSpawn
    )
    assert isinstance(parsed(2, {"action": "move_objective", "to": [45, 30]})[0], MoveObjective)
    assert isinstance(
        parsed(3, {"action": "add_cover", "centre": [10, 10], "size": [2, 2], "height": "low"})[0],
        AddCover,
    )
    assert isinstance(parsed(3, {"action": "move_cover", "index": 0, "by": [1, 0]})[0], MoveCover)
    assert isinstance(
        parsed(3, {"action": "resize_cover", "index": 0, "factor": 0.8})[0], ResizeCover
    )
    assert isinstance(
        parsed(3, {"action": "set_cover_height", "index": 0, "height": "full"})[0], SetCoverHeight
    )


def test_move_spawn_moves_only_that_spawn():
    out = applied(1, {"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]})
    assert out.markers.spawn_b == (52.7, 18.7)
    assert out.markers.spawn_a == PAPER.markers.spawn_a
    assert out.markers.objective == PAPER.markers.objective
    out = applied(1, {"action": "move_spawn", "spawn": "a", "to": [20.0, 26.0]})
    assert out.markers.spawn_a == (20.0, 26.0)
    assert out.markers.spawn_b == PAPER.markers.spawn_b


def test_move_objective():
    out = applied(2, {"action": "move_objective", "to": [47.3, 29.6]})
    assert out.markers.objective == (47.3, 29.6)
    assert out.markers.spawn_a == PAPER.markers.spawn_a


def test_add_cover_from_centre_and_size():
    out = applied(3, {"action": "add_cover", "centre": [32, 22], "size": [1, 3], "height": "full"})
    assert len(out.covers) == len(PAPER.covers) + 1
    assert out.covers[-1].height == "full"
    assert out.covers[-1].points == [(31.5, 20.5), (32.5, 20.5), (32.5, 23.5), (31.5, 23.5)]


def test_add_cover_from_points():
    pts = [[10, 10], [12, 10], [12, 12], [10, 12]]
    out = applied(3, {"action": "add_cover", "points": pts, "height": "low"})
    assert out.covers[-1].points == [tuple(p) for p in pts]
    assert out.covers[-1].height == "low"


@pytest.mark.parametrize(
    "shape",
    [
        {"centre": [10, 10]},
        {"size": [2, 2]},
        {},
        {"points": [[1, 1], [3, 1], [3, 3]], "centre": [10, 10], "size": [2, 2]},
        {"centre": [10, 10], "size": [0.4, 2]},
        {"centre": [10, 10], "size": [2, 6.5]},
        {"points": [[1, 1], [3, 1]]},
    ],
)
def test_add_cover_shape_is_refused(shape):
    with pytest.raises(ActionRefused):
        parsed(3, {"action": "add_cover", "height": "low", **shape})


def _ring(n: int) -> list[list[float]]:
    return [
        [20 + 2 * math.cos(2 * math.pi * i / n), 20 + 2 * math.sin(2 * math.pi * i / n)]
        for i in range(n)
    ]


def test_add_cover_at_the_point_limit_is_kept_whole():
    out = applied(3, {"action": "add_cover", "points": _ring(MAX_COVER_POINTS), "height": "low"})
    assert len(out.covers[-1].points) == MAX_COVER_POINTS


def test_add_cover_over_the_point_limit_is_refused_with_a_short_reason():
    with pytest.raises(ActionRefused) as err:
        parsed(3, {"action": "add_cover", "points": _ring(MAX_COVER_POINTS + 1), "height": "low"})
    assert len(str(err.value)) < 300
    assert "at most" in str(err.value)


def test_move_cover_shifts_every_point():
    out = applied(3, {"action": "move_cover", "index": 1, "by": [-0.6, 0]})
    old = PAPER.covers[1].points
    flat = [v for point in out.covers[1].points for v in point]
    assert flat == pytest.approx([v for x, y in old for v in (x - 0.6, y)])
    assert out.covers[0] == PAPER.covers[0]


def test_resize_cover_scales_around_its_centre():
    out = applied(3, {"action": "resize_cover", "index": 1, "factor": 0.8})
    old, new = PAPER.covers[1].points, out.covers[1].points

    def box(points):
        xs, ys = zip(*points, strict=True)
        return min(xs), max(xs), min(ys), max(ys)

    (ox0, ox1, oy0, oy1), (nx0, nx1, ny0, ny1) = box(old), box(new)
    assert (nx1 - nx0) == pytest.approx(0.8 * (ox1 - ox0))
    assert (ny1 - ny0) == pytest.approx(0.8 * (oy1 - oy0))
    assert (nx0 + nx1) / 2 == pytest.approx((ox0 + ox1) / 2)
    assert (ny0 + ny1) / 2 == pytest.approx((oy0 + oy1) / 2)


@pytest.mark.parametrize("factor", [0.49, 1.51, 0, -1, True])
def test_resize_factor_outside_half_to_one_and_a_half_is_refused(factor):
    with pytest.raises(ActionRefused):
        parsed(3, {"action": "resize_cover", "index": 0, "factor": factor})


def test_set_cover_height():
    other = "full" if PAPER.covers[1].height == "low" else "low"
    out = applied(3, {"action": "set_cover_height", "index": 1, "height": other})
    assert out.covers[1].height == other
    assert out.covers[1].points == PAPER.covers[1].points


def test_actions_apply_in_order():
    out = applied(
        1,
        {"action": "move_spawn", "spawn": "b", "to": [50, 20]},
        {"action": "move_spawn", "spawn": "b", "to": [51, 21]},
    )
    assert out.markers.spawn_b == (51, 21)
    out = applied(
        3,
        {"action": "set_cover_height", "index": 0, "height": "full"},
        {"action": "set_cover_height", "index": 0, "height": "low"},
    )
    assert out.covers[0].height == "low"


def test_applying_leaves_the_input_unchanged_and_the_result_valid():
    before = copy.deepcopy(PAPER.model_dump())
    out = applied(
        3,
        {"action": "add_cover", "centre": [32, 22], "size": [1, 3], "height": "full"},
        {"action": "move_cover", "index": 0, "by": [0.5, 0.5]},
    )
    assert PAPER.model_dump() == before
    assert out is not PAPER
    Layout.model_validate(out.model_dump())


def test_theme_and_outside_carry_over():
    layout = PAPER.model_copy(update={"theme": None, "outside": [(1.0, 1.0)]})
    out = apply_actions(
        layout, 1, parsed(1, {"action": "move_spawn", "spawn": "b", "to": [50, 20]})
    )
    assert out.outside == [(1.0, 1.0)]
    assert out.walls == layout.walls


def test_a_result_off_the_map_is_refused_by_layout_validation():
    reason = refusal(1, {"action": "move_spawn", "spawn": "b", "to": [81, 18.7]})
    assert (
        reason
        == "action 0 (move_spawn): markers.spawn_b (81.0, 18.7) is outside the map (80.0 x 60.0 m)"
    )
    assert "Value error" not in reason
    reason = refusal(
        3,
        {"action": "set_cover_height", "index": 0, "height": "full"},
        {"action": "add_cover", "centre": [0.5, 9], "size": [3, 2], "height": "low"},
    )
    assert reason.startswith("action 1 (add_cover): covers[2].points[0] (-1.0, 8.0) is outside")


# The decision's example cases for rounds 1-3 (round 4's: test_fix_wall_actions.py). Bounds, move
# cap, clearance and keep-out are the next validation steps, so those pass the round check here.
@pytest.mark.parametrize(
    ("case", "round_no", "raw"),
    [
        (1, 1, {"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}),
        (2, 1, {"action": "move_spawn", "spawn": "b", "to": [64.7, 18.7]}),
        (3, 1, {"action": "move_spawn", "spawn": "b", "to": [54.7, 18.7]}),
        (4, 1, {"action": "move_spawn", "spawn": "b", "to": [46.7, 14.7]}),
        (7, 2, {"action": "move_objective", "to": [47.3, 29.6]}),
        (8, 2, {"action": "move_objective", "to": [39.0, 26.1]}),
        (9, 3, {"action": "move_cover", "index": 1, "by": [-0.6, 0]}),
        (10, 3, {"action": "resize_cover", "index": 1, "factor": 0.8}),
        (11, 3, {"action": "add_cover", "centre": [32, 22], "size": [1, 3], "height": "full"}),
        (12, 3, {"action": "add_cover", "centre": [44.3, 32.6], "size": [2, 2], "height": "low"}),
    ],
)
def test_example_cases_pass_the_round_check(case, round_no, raw):
    check_round(PAPER, round_no, parsed(round_no, raw))


def test_case_5_round_1_refuses_moving_x():
    reason = refusal(1, {"action": "move_objective", "to": [47.3, 29.6]})
    assert reason == "action 0: move_objective is for round 2; round 1 allows only move_spawn"


def test_case_6_move_b_outside_the_map_is_refused():
    assert "outside the map" in refusal(1, {"action": "move_spawn", "spawn": "b", "to": [81, 18.7]})


def test_case_14_round_3_refuses_removing_a_wall():
    reason = refusal(3, {"action": "remove_wall", "index": 9})
    assert reason.startswith("action 0: remove_wall is for round 4; round 3 allows only")


@pytest.mark.parametrize(
    ("round_no", "raw"),
    [
        (1, {"action": "move_cover", "index": 0, "by": [1, 0]}),
        (1, {"action": "add_cover", "centre": [10, 10], "size": [2, 2], "height": "low"}),
        (2, {"action": "move_spawn", "spawn": "a", "to": [20, 26]}),
        (3, {"action": "move_spawn", "spawn": "a", "to": [20, 26]}),
        (3, {"action": "move_objective", "to": [45, 30]}),
        (3, {"action": "add_wall", "a": [1, 1], "b": [2, 2]}),
    ],
)
def test_another_rounds_action_is_refused(round_no, raw):
    assert "allows only" in refusal(round_no, raw)


def test_every_action_in_a_proposal_must_be_of_the_round():
    reason = refusal(
        3,
        {"action": "move_cover", "index": 1, "by": [-0.6, 0]},
        {"action": "move_objective", "to": [45, 30]},
    )
    assert reason.startswith("action 1:")


@pytest.mark.parametrize("index", [2, 99, -1])
@pytest.mark.parametrize(
    "extra",
    [{"action": "move_cover", "by": [1, 0]}, {"action": "resize_cover", "factor": 1.2}]
    + [{"action": "set_cover_height", "height": "full"}],
)
def test_a_missing_cover_index_is_refused(index, extra):
    assert f"cover {index} does not exist" in refusal(3, {**extra, "index": index})


def test_an_index_is_checked_against_the_input_layout():
    # Cover 2 only exists after the first action adds it.
    reason = refusal(
        3,
        {"action": "add_cover", "centre": [32, 22], "size": [1, 3], "height": "full"},
        {"action": "move_cover", "index": 2, "by": [1, 0]},
    )
    assert "cover 2 does not exist" in reason


def test_a_proposal_is_one_to_three_actions():
    move = {"action": "move_cover", "index": 0, "by": [0.1, 0]}
    with pytest.raises(ActionRefused):
        parse_actions(3, [])
    with pytest.raises(ActionRefused):
        parse_actions(3, [move] * (MAX_ACTIONS + 1))
    with pytest.raises(ActionRefused):
        check_round(PAPER, 3, [])
    assert len(parse_actions(3, [move] * MAX_ACTIONS)) == MAX_ACTIONS


@pytest.mark.parametrize(
    ("raw", "field"),
    [
        ({"action": "move_spawn", "spawn": "c", "to": [1, 1]}, "spawn"),
        ({"action": "move_spawn", "spawn": "a"}, "to"),
        ({"action": "move_spawn", "spawn": "a", "to": [1, 1], "extra": 1}, "extra"),
        ({"action": "move_spawn", "spawn": "a", "to": [1, "x"]}, "to.1"),
        ({"action": "move_cover", "index": "0", "by": [1, 0]}, "index"),
    ],
)
def test_malformed_actions_name_the_bad_field(raw, field):
    with pytest.raises(ActionRefused) as err:
        parse_actions(1 if raw["action"] == "move_spawn" else 3, [raw])
    reason = str(err.value)
    assert reason.startswith(f"action 0: {field}: ")
    assert "Value error" not in reason


def test_a_whole_action_error_has_no_empty_field_part():
    with pytest.raises(ActionRefused) as err:
        parse_actions(
            3, [{"action": "add_cover", "centre": [10, 10], "size": [2, 7], "height": "low"}]
        )
    assert str(err.value) == "action 0: a new cover's sides must be 0.5 to 6.0 m"


@pytest.mark.parametrize("raw", [{"action": "fly"}, {"to": [1, 1]}, "move_spawn"])
def test_unreadable_actions_are_refused_with_a_reason(raw):
    with pytest.raises(ActionRefused) as err:
        parse_actions(1, [raw])
    assert str(err.value).startswith("action 0: ")


def test_round_without_actions_is_refused():
    with pytest.raises(ActionRefused, match="round 7 does not exist"):
        parse_actions(7, [{"action": "move_spawn", "spawn": "a", "to": [1, 1]}])


REMOVE = {"action": "remove_cover", "index": 1}
COVER_CHANGES = [
    {"action": "move_cover", "index": 1, "by": [1, 0]},
    {"action": "resize_cover", "index": 1, "factor": 0.8},
    {"action": "set_cover_height", "index": 1, "height": "full"},
]


# Extra rounds allow round 3's and round 4's actions together; a removed cover can't be changed.
@pytest.mark.parametrize("round_no", [5, 6])
@pytest.mark.parametrize("change", COVER_CHANGES, ids=lambda c: c["action"])
def test_an_extra_round_refuses_changing_a_cover_it_removes(round_no, change):
    with pytest.raises(ActionRefused) as err:
        apply_actions(PAPER, round_no, parsed(round_no, REMOVE, change))
    assert str(err.value) == "action 1: cover 1 is already removed by action 0"
    assert err.value.code == "changed_twice"
    with pytest.raises(ActionRefused) as err:
        apply_actions(PAPER, round_no, parsed(round_no, change, REMOVE))
    assert str(err.value) == "action 1: cover 1 is already changed by action 0"
    with pytest.raises(ActionRefused, match="already removed by action 1"):
        check_round(PAPER, round_no, parsed(round_no, REMOVE | {"index": 0}, REMOVE, change))


@pytest.mark.parametrize("round_no", [5, 6])
def test_an_extra_round_mixes_cover_and_wall_changes_on_different_shapes(round_no):
    after = apply_actions(
        PAPER,
        round_no,
        parsed(
            round_no,
            REMOVE,
            {"action": "move_cover", "index": 0, "by": [1, 0]},
            {"action": "remove_wall", "index": 9},
        ),
    )
    assert len(after.covers) == 1 and len(after.walls) == len(PAPER.walls) - 1
    assert after.covers[0].points[0][0] == PAPER.covers[0].points[0][0] + 1


def test_rounds_3_and_4_refuse_and_allow_as_before():
    assert applied(3, *COVER_CHANGES).covers[1].height == "full"
    with pytest.raises(ActionRefused) as err:
        apply_actions(PAPER, 4, parsed(4, REMOVE, REMOVE))
    assert str(err.value) == "action 1: cover 1 is already changed by action 0"
    with pytest.raises(ActionRefused, match="remove_cover is for round 4"):
        check_round(PAPER, 3, [*parsed(3, COVER_CHANGES[0]), *parsed(4, REMOVE)])
