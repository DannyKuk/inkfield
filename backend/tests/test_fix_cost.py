import json
from pathlib import Path

import pytest

from app.fixes.actions import parse_actions
from app.fixes.cost import change_cost
from app.layout import Layout

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)


def cost(round_no: int, *raw: dict) -> float:
    return change_cost(PAPER, parse_actions(round_no, list(raw)))


def test_case_1_move_b_six_metres_right():
    bx, by = PAPER.markers.spawn_b
    assert cost(1, {"action": "move_spawn", "spawn": "b", "to": [bx + 6, by]}) == pytest.approx(2.5)


def test_case_7_move_x_three_metres_right():
    x, y = PAPER.markers.objective
    assert cost(2, {"action": "move_objective", "to": [x + 3, y]}) == pytest.approx(2.75)


def test_case_9_move_cover_by_distance_of_by():
    assert cost(3, {"action": "move_cover", "index": 1, "by": [-0.6, 0]}) == pytest.approx(3.15)


def test_case_10_resize_is_flat():
    assert cost(3, {"action": "resize_cover", "index": 1, "factor": 0.8}) == 3


def test_case_11_full_cover_costs_4_and_low_3():
    centre = {"centre": [32, 22], "size": [1, 3]}
    assert cost(3, {"action": "add_cover", "height": "full", **centre}) == 4
    assert cost(3, {"action": "add_cover", "height": "low", **centre}) == 3


def test_set_cover_height_is_flat():
    assert cost(3, {"action": "set_cover_height", "index": 1, "height": "low"}) == 3


def test_distance_is_straight_line():
    bx, by = PAPER.markers.spawn_b
    got = cost(1, {"action": "move_spawn", "spawn": "b", "to": [bx + 3, by + 4]})
    assert got == pytest.approx(1 + 5 / 4)


def test_a_proposal_is_the_sum_of_its_actions():
    got = cost(
        3,
        {"action": "resize_cover", "index": 1, "factor": 0.8},
        {"action": "move_cover", "index": 0, "by": [0, 8]},
    )
    assert got == pytest.approx(3 + 3 + 2)


def test_round_4_actions_by_kind_name():
    flat = {"add_wall": 5, "shorten_wall": 5, "open_gap": 5, "remove_cover": 5, "remove_wall": 6}
    for kind, expected in flat.items():
        assert change_cost(PAPER, [{"action": kind}]) == expected


@pytest.mark.parametrize(
    "act",
    [
        {"action": "teleport"},
        {"action": "add_cover_low"},
        {"action": "metres_per_point"},
        {"action": "add_cover"},
        {"action": "add_cover", "height": "tall"},
        {"action": "move_spawn"},
        {"action": "move_spawn", "spawn": "c", "to": [1, 1]},
        {"action": "move_spawn", "spawn": "a"},
        {"action": "move_objective", "to": [1]},
        {"action": "move_cover", "index": 0},
    ],
)
def test_unknown_kind_or_missing_field_is_refused(act):
    with pytest.raises(ValueError, match="no change cost"):
        change_cost(PAPER, [act])


def test_second_move_of_a_spawn_is_measured_from_the_first():
    bx, by = PAPER.markers.spawn_b
    first = {"action": "move_spawn", "spawn": "b", "to": [bx + 4, by]}
    second = {"action": "move_spawn", "spawn": "b", "to": [bx + 4, by + 8]}
    assert change_cost(PAPER, [first, second]) == pytest.approx(1 + 1 + 1 + 2)
