"""A refused spawn, X or new cover or wall snapped to the nearest spot validation accepts."""

import json
from math import dist
from pathlib import Path

import pytest

from app.fixes.actions import ActionRefused, apply_actions, parse_actions
from app.fixes.cards import card
from app.fixes.rank import BotRound
from app.fixes.snap import Snapped, snap
from app.fixes.validate import SpotRefused, validated
from app.layout import Layout
from app.rules.base import check

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate(json.loads((FIXTURES / "paper-sketch.layout.json").read_text()))
X_NEAR_B = Layout.model_validate(
    json.loads((FIXTURES / "planted-x-near-b.layout.json").read_text())
)
# The recorded paper run's round 4 map: cover 1 shrunk to 50% in round 3.
PAPER_4 = apply_actions(
    PAPER, 3, parse_actions(3, [{"action": "resize_cover", "index": 1, "factor": 0.5}])
)
# The recorded X near B run's round 2 map: spawn A moved 1.5 m right and 1 m down in round 1.
X_NEAR_B_2 = X_NEAR_B.model_copy(
    update={"markers": X_NEAR_B.markers.model_copy(update={"spawn_a": (6.5, 21.0)})}
)
_CHECKS: dict[str, list] = {}


def results(layout: Layout) -> list:
    key = layout.model_dump_json()
    if key not in _CHECKS:
        _CHECKS[key] = check(layout)
    return _CHECKS[key]


def attempt(layout: Layout, round_no: int, *raw: dict) -> Snapped | str:
    """The proposal validated; refused, its snap or the reason there is none."""
    actions = parse_actions(round_no, list(raw))
    with pytest.raises(ActionRefused) as err:
        validated(layout, round_no, actions, results(layout))
    return snap(layout, round_no, actions, err.value, results(layout))


def spawn(letter, to):
    return {"action": "move_spawn", "spawn": letter, "to": to}


def move_x(to):
    return {"action": "move_objective", "to": to}


def snapped(got) -> Snapped:
    assert isinstance(got, Snapped), got
    return got


# The recorded refusals of the paper and X near B runs (rows of the decision's table).
# | Row | Map, round | Proposal | Refused for | Expected |
# | 2 | paper, 1 | B (57.5, 29.5) | 1.45 m from wall 8 | B (57.5, 30.1), 0.6 m |
# | 4 | paper, 1 | B (58, 20) | on cover 1 | B (58, 22.7), 2.7 m |
# | 5 | paper, 1 | A (13, 40) + B (58, 20) | on cover 1 | B snapped as row 4, A as asked |
# | 7 | paper, 2 | X (36, 32) | 0.33 m from wall 14 | X (36, 33.7), 1.7 m |
# | 8 | paper, 3 | full cover 3 x 3 at (46, 26) | 2.11 m from X | 2.02 m (1.93 m breaks rule 9) |
# | 10 | paper, 4 | wall (45.4, 22.5)-(45.8, 25.1) | 3.82 m from B | 0.2 m down |
# | 1 | paper, 1 | A (17, 41.5) | 1.2 m from wall 19 | none: 3.31 m |
# | 3 | paper, 1 | rows 1 and 2 together | 1.2 m from wall 19 | none: A needs 3.31 m |
# | 6 | paper, 2 | X (32, 29) | rule 5 worse | none: not a spot refusal |
# | 12 | X near B, 2 | X (30, 34) | moves 24 m | none: move cap |


def test_row_2_spawn_b_by_wall_8_snaps_0_6_m():
    got = snapped(attempt(PAPER, 1, spawn("b", [57.5, 29.5])))
    assert got.actions[0].to == pytest.approx((57.5, 30.1))
    assert got.note == "0.6 m away from wall 8, to keep 2 m clear"


def test_row_4_spawn_b_on_cover_1_snaps_off_it():
    got = snapped(attempt(PAPER, 1, spawn("b", [58.0, 20.0])))
    assert got.actions[0].to == pytest.approx((58.0, 22.7))
    assert got.note == "2.7 m off cover 1, to keep 2 m clear"
    assert got.layout.markers.spawn_b == pytest.approx((58.0, 22.7))
    failing = sorted(r.id for r in got.rules if r.kind == "must" and not r.passed)
    assert failing == [3, 9]


def test_row_5_only_the_refused_action_moves():
    got = snapped(attempt(PAPER, 1, spawn("a", [13.0, 40.0]), spawn("b", [58.0, 20.0])))
    assert got.actions[0].to == (13.0, 40.0)
    assert got.actions[1].to == pytest.approx((58.0, 22.7))


def test_row_7_x_by_wall_14_snaps_1_7_m():
    got = snapped(attempt(PAPER, 2, move_x([36.0, 32.0])))
    assert got.actions[0].to == pytest.approx((36.0, 33.7))
    assert got.note == "1.7 m away from wall 14, to keep 2 m clear"


def test_row_8_the_nearest_spot_passes_every_step_not_just_keep_out():
    cover = {"action": "add_cover", "centre": [46.0, 26.0], "size": [3.0, 3.0], "height": "full"}
    got = snapped(attempt(PAPER, 3, cover))
    moved = dist(got.actions[0].centre, (46.0, 26.0))
    assert moved == pytest.approx(2.02, abs=0.01)  # 1.93 m clears X but makes rule 9 worse
    assert got.actions[0].size == (3.0, 3.0)
    assert got.note == "2 m away from X, to keep 4 m clear"


def test_row_10_a_new_wall_moves_whole_0_2_m():
    wall = {"action": "add_wall", "a": [45.4, 22.5], "b": [45.8, 25.1]}
    got = snapped(attempt(PAPER_4, 4, wall))
    assert got.actions[0].a == pytest.approx((45.4, 22.7))
    assert got.actions[0].b == pytest.approx((45.8, 25.3))
    assert got.note == "0.2 m away from spawn B, to keep 4 m clear"


def test_row_1_a_spot_more_than_3_m_away_is_not_snapped():
    assert attempt(PAPER, 1, spawn("a", [17.0, 41.5])) == "no valid spot within 3 m"


def test_row_3_two_bad_spawns_snap_only_if_both_can():
    got = attempt(PAPER, 1, spawn("a", [17.0, 41.5]), spawn("b", [57.5, 29.5]))
    assert got == "no valid spot within 3 m"


def test_row_6_a_rule_made_worse_is_not_snapped():
    assert attempt(PAPER, 2, move_x([32.0, 29.0])) == "not a spot refusal"


def test_rows_12_to_14_the_move_cap_is_not_snapped():
    for x in (29.5, 30.0, 30.5):
        assert attempt(X_NEAR_B_2, 2, move_x([x, 34.0])) == "not a spot refusal"


# Constructed on the paper map.
# | Proposal | Nearest valid | Expected |
# | A (19, 31), 0.57 m from a wall | (19, 28), 3 m, behind the wall | none: walk 10.1 m |
# | B (57, 17), 1.5 m from a wall | (54.7, 15.4), 2.8 m | none: fixes rules 1 and 2 no more |
# | A on ground called outside (9.75, 46.75) | 6.5 m, no walk | none: not a spot refusal |


def test_a_spot_behind_a_wall_is_not_snapped():
    got = attempt(PAPER, 1, spawn("a", [19.0, 31.0]))
    assert isinstance(got, str) and got.startswith("the nearest valid spot is behind a wall")


def test_a_spot_that_changes_the_failing_rules_is_not_snapped():
    got = attempt(PAPER, 1, spawn("b", [57.0, 17.0]))
    assert got == "the nearest valid spot changes the failing must rules: [3, 9] → [1, 2, 3, 9]"


def test_ground_called_outside_is_not_snapped():
    assert attempt(PAPER, 1, spawn("a", list(PAPER.outside[0]))) == "not a spot refusal"


def test_spot_refusals_say_what_and_where():
    on = parse_actions(1, [spawn("b", [58.0, 20.0])])
    with pytest.raises(SpotRefused) as err:
        validated(PAPER, 1, on, results(PAPER))
    assert (err.value.kind, err.value.marker, err.value.name) == ("on", "spawn_b", "cover 1")
    assert str(err.value) == "spawn B stands on cover 1"  # the text Luna and the logs see


def test_a_valid_proposal_is_played_as_asked_and_a_snapped_one_says_so():
    valid, on_cover = (parse_actions(1, [spawn("b", p)]) for p in ([52.7, 18.7], [58.0, 20.0]))
    current = {
        "normal": {"a_win_rate": 0.5},
        "swapped": {"a_win_rate": 0.5},
        "spawn_a_win_rate": 0.5,
    }
    with BotRound(PAPER, 1, current, results(PAPER), rounds_per_side=4, workers=1) as bots:
        assert bots.test([valid, on_cover]) == [None, None]
        first = {o.proposal: o for o in bots.options if o.version == 0}
    assert first[0].actions == valid and first[0].snapped is None
    assert first[1].actions[0].to == pytest.approx((58.0, 22.7))
    assert first[1].snapped == "2.7 m off cover 1, to keep 2 m clear"
    shown = card(1, first[1], PAPER, [1, 2, 3, 5, 9], "Aims at rule 1")
    assert shown["label"].endswith("(2.7 m off cover 1, to keep 2 m clear)")
    assert card(1, first[0], PAPER, [1, 2, 3, 5, 9], "x")["label"] == "Move spawn B 6 m right"
