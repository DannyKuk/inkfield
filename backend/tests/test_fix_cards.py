"""Card labels are made by code from the actions and say where a new cover or wall goes."""

import json
from pathlib import Path

from app.fixes.actions import parse_actions
from app.fixes.cards import label
from app.layout import Layout

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)  # spawn A (18.1, 25.9), spawn B (46.7, 18.7), X (44.3, 29.6)


def labelled(round_no: int, *actions: dict) -> str:
    return label(PAPER, parse_actions(round_no, list(actions)))


def test_a_new_cover_says_its_centre_and_the_nearest_marker():
    cover = {"action": "add_cover", "centre": [48, 29.6], "size": [2, 2], "height": "low"}
    assert labelled(3, cover) == "Add a low cover 2 x 2 m at (48, 29.6), 3.7 m from X"


def test_two_new_covers_of_one_size_get_different_labels():
    first = {"action": "add_cover", "centre": [30, 22], "size": [2, 2], "height": "full"}
    second = {**first, "centre": [24, 24]}
    assert labelled(3, first) != labelled(3, second)
    assert labelled(3, second).endswith("at (24, 24), 6.2 m from spawn A")


def test_a_cover_given_as_points_is_placed_by_its_bounding_box():
    points = [[20, 30], [24, 30], [24, 32], [20, 32]]
    cover = {"action": "add_cover", "points": points, "height": "low"}
    assert labelled(3, cover) == "Add a low cover 4 x 2 m at (22, 31), 6.4 m from spawn A"


def test_a_new_wall_says_its_middle_and_the_nearest_marker():
    wall = {"action": "add_wall", "a": [40, 20], "b": [44, 20]}
    assert labelled(4, wall) == "Add a 4 m wall at (42, 20), 4.9 m from spawn B"


def test_new_shapes_of_one_kind_and_size_share_one_clause():
    low = {"action": "add_cover", "centre": [30, 22], "size": [2, 2], "height": "low"}
    actions = [
        low,
        {**low, "size": [3, 2]},
        {**low, "centre": [24, 24]},
    ]
    assert labelled(3, *actions) == (
        "Add 2 low covers 2 x 2 m: at (30, 22), 12.5 m from spawn A; "
        "at (24, 24), 6.2 m from spawn A, "
        "add a low cover 3 x 2 m at (30, 22), 12.5 m from spawn A"
    )


def test_a_low_and_a_full_cover_of_one_size_stay_apart():
    low = {"action": "add_cover", "centre": [30, 22], "size": [2, 2], "height": "low"}
    full = {**low, "centre": [24, 24], "height": "full"}
    assert labelled(3, low, full) == (
        "Add a low cover 2 x 2 m at (30, 22), 12.5 m from spawn A, "
        "add a full cover 2 x 2 m at (24, 24), 6.2 m from spawn A"
    )


def test_walls_of_one_length_share_one_clause():
    wall = {"action": "add_wall", "a": [40, 20], "b": [44, 20]}
    other = {"action": "add_wall", "a": [40, 24], "b": [44, 24]}
    assert labelled(4, wall, other) == (
        "Add 2 walls 4 m long: at (42, 20), 4.9 m from spawn B; at (42, 24), 6.1 m from X"
    )


def test_a_cover_move_never_puts_two_numbers_side_by_side():
    move = {"action": "move_cover", "index": 1, "by": [-3, 2]}
    assert labelled(3, move) == "Move the low cover right of spawn B left by 3 m and down by 2 m"


def test_other_actions_keep_their_labels():
    actions = [
        {"action": "resize_cover", "index": 1, "factor": 0.5},
        {"action": "set_cover_height", "index": 0, "height": "full"},
    ]
    assert labelled(3, *actions) == (
        "Shrink the low cover right of spawn B to 50%, make the low cover above spawn A full"
    )
