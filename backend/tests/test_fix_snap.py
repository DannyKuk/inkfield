"""A refused spawn, X or new cover or wall snapped to the nearest spot validation accepts."""

import json
import os
import pickle
import time
from math import dist
from pathlib import Path

import pytest

import app.fixes.rank as rank_module
import app.fixes.snap as snap_module
from app.fixes.actions import ActionRefused, apply_actions, parse_actions
from app.fixes.cards import card
from app.fixes.rank import BotRound
from app.fixes.snap import OUT_OF_BUDGET, Snapped, snap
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
COVER_BY_X = {"action": "add_cover", "centre": [46.0, 26.0], "size": [3.0, 3.0], "height": "full"}
WALL_BY_B = {"action": "add_wall", "a": [45.4, 22.5], "b": [45.8, 25.1]}
CURRENT = {"normal": {"a_win_rate": 0.5}, "swapped": {"a_win_rate": 0.5}, "spawn_a_win_rate": 0.5}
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


# Refusals from the recorded paper and X near B runs.
# | Map, round | Proposal | Refused for | Expected |
# | paper, 1 | B (57.5, 29.5) | 1.45 m from wall 8 | B (57.5, 30.1), 0.6 m |
# | paper, 1 | B (58, 20) | on cover 1 | B (58, 22.7), 2.7 m |
# | paper, 1 | A (13, 40) + B (58, 20) | on cover 1 | B as above, A as asked |
# | paper, 2 | X (36, 32) | 0.33 m from wall 14 | X (36, 33.7), 1.7 m |
# | paper, 3 | full cover 3 x 3 at (46, 26) | 2.11 m from X | 2.02 m (1.93 m breaks rule 9) |
# | paper, 4 | wall (45.4, 22.5)-(45.8, 25.1) | 3.82 m from B | 0.2 m down |
# | paper, 1 | A (17, 41.5), alone or with B (57.5, 29.5) | 1.2 m from wall 19 | none: 3.31 m |
# | paper, 1 | A (10.1, 12.9) + B (57.5, 29.5) | 1.4 m from wall 7 | A (10.7, 12.9), then B |
# | paper, 2 | X (32, 29) | rule 5 worse | none: not a spot refusal |
# | X near B, 2 | X (29.5 to 30.5, 34) | moves 24 m | none: move cap |
# Constructed on the paper map.
# | A (19, 31), 0.57 m from a wall | (19, 28), 3 m, behind the wall | none: walk 10.1 m |
# | B (57, 17), 1.5 m from a wall | (54.7, 15.4), 2.8 m | none: rules 1 and 2 fail again |
# | A on ground called outside (9.75, 46.75) | | none: not a spot refusal |


def test_a_spawn_too_near_a_wall_moves_to_2_m_from_it():
    got = snapped(attempt(PAPER, 1, spawn("b", [57.5, 29.5])))
    assert got.actions[0].to == pytest.approx((57.5, 30.1))
    assert got.note == "0.6 m away from wall 8, to keep 2 m clear"


def test_a_spawn_on_a_cover_moves_off_it_and_keeps_its_failing_rules():
    got = snapped(attempt(PAPER, 1, spawn("b", [58.0, 20.0])))
    assert got.actions[0].to == pytest.approx((58.0, 22.7))
    assert got.note == "2.7 m off cover 1, to keep 2 m clear"
    assert got.layout.markers.spawn_b == pytest.approx((58.0, 22.7))
    assert got.asked_failing == [3, 9]
    assert sorted(r.id for r in got.rules if r.kind == "must" and not r.passed) == [3, 9]


def test_only_the_refused_action_moves():
    got = snapped(attempt(PAPER, 1, spawn("a", [13.0, 40.0]), spawn("b", [58.0, 20.0])))
    assert got.actions[0].to == (13.0, 40.0)
    assert got.actions[1].to == pytest.approx((58.0, 22.7))


def test_x_too_near_a_wall_moves_to_2_m_from_it():
    got = snapped(attempt(PAPER, 2, move_x([36.0, 32.0])))
    assert got.actions[0].to == pytest.approx((36.0, 33.7))
    assert got.note == "1.7 m away from wall 14, to keep 2 m clear"


def test_the_nearest_spot_passes_every_step_not_just_keep_out():
    got = snapped(attempt(PAPER, 3, COVER_BY_X))
    moved = dist(got.actions[0].centre, (46.0, 26.0))
    assert moved == pytest.approx(2.02, abs=0.01)  # 1.93 m clears X but makes rule 9 worse
    assert got.actions[0].size == (3.0, 3.0)
    assert got.note == "2 m away from X, to keep 4 m clear"


def test_a_new_wall_moves_whole():
    got = snapped(attempt(PAPER_4, 4, WALL_BY_B))
    assert got.actions[0].a == pytest.approx((45.4, 22.7))
    assert got.actions[0].b == pytest.approx((45.8, 25.3))
    assert got.note == "0.2 m away from spawn B, to keep 4 m clear"


def test_a_spot_more_than_3_m_away_is_not_snapped():
    assert attempt(PAPER, 1, spawn("a", [17.0, 41.5])) == "no valid spot within 3 m"


def test_two_refused_spawns_both_snap_one_after_the_other():
    got = snapped(attempt(PAPER, 1, spawn("a", [10.1, 12.9]), spawn("b", [57.5, 29.5])))
    assert [a.to for a in got.actions] == [pytest.approx((10.7, 12.9)), pytest.approx((57.5, 30.1))]
    assert got.note == (
        "0.6 m away from wall 7, to keep 2 m clear; 0.6 m away from wall 8, to keep 2 m clear"
    )


def test_two_refused_spawns_snap_only_if_both_can():
    got = attempt(PAPER, 1, spawn("a", [17.0, 41.5]), spawn("b", [57.5, 29.5]))
    assert got == "no valid spot within 3 m"


def test_a_rule_made_worse_is_not_snapped():
    assert attempt(PAPER, 2, move_x([32.0, 29.0])) == "not a spot refusal"


def test_the_move_cap_is_not_snapped():
    for x in (29.5, 30.0, 30.5):
        assert attempt(X_NEAR_B_2, 2, move_x([x, 34.0])) == "not a spot refusal"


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
    with BotRound(PAPER, 1, CURRENT, results(PAPER), rounds_per_side=4, workers=1) as bots:
        assert bots.test([valid, on_cover]) == [None, None]
        first = {o.proposal: o for o in bots.options if o.version == 0}
    assert first[0].actions == valid and first[0].snapped is None
    assert first[1].actions[0].to == pytest.approx((58.0, 22.7))
    assert first[1].snapped == "2.7 m off cover 1, to keep 2 m clear"
    shown = card(1, first[1], PAPER, [1, 2, 3, 5, 9], "Aims at rule 1")
    assert shown["label"].endswith("(2.7 m off cover 1, to keep 2 m clear)")
    assert card(1, first[0], PAPER, [1, 2, 3, 5, 9], "x")["label"] == "Move spawn B 6 m right"


def refused_by(layout: Layout, round_no: int, *raw: dict):
    actions = parse_actions(round_no, list(raw))
    with pytest.raises(ActionRefused) as err:
        validated(layout, round_no, actions, results(layout))
    return actions, err.value


def test_a_spot_refusal_survives_a_pool_worker():
    _, err = refused_by(PAPER_4, 4, WALL_BY_B)
    back = pickle.loads(pickle.dumps(err))
    assert (type(back), str(back), back.kind, back.need) == (SpotRefused, str(err), "keep_out", 4)
    assert (back.marker, back.name, back.shape) == (err.marker, err.name, err.shape)


@pytest.mark.parametrize("case", ["spawn on a cover", "cover near X", "wall near B"])
def test_variants_of_a_snap_pass_its_guards_and_the_note_is_the_whole_shift(case):
    layout, round_no, raw = {
        "spawn on a cover": (PAPER, 1, spawn("b", [58.0, 20.0])),
        "cover near X": (PAPER, 3, COVER_BY_X),
        "wall near B": (PAPER_4, 4, WALL_BY_B),
    }[case]
    actions, err = refused_by(layout, round_no, raw)
    with BotRound(layout, round_no, CURRENT, results(layout), workers=1) as bots:
        got, vary = bots._snaps({0: (actions, err)})[0]
    assert isinstance(got, Snapped)
    for acts, _, rules in vary:
        assert got.shift(0, acts) <= 3 + 1e-6
        assert sorted(r.id for r in rules if r.kind == "must" and not r.passed) == got.asked_failing
    notes = [got.note_for(acts) for acts, _, _ in vary]
    if case == "spawn on a cover":  # 1 m further down would be 3.7 m from the spot asked
        assert all(a[0].to != pytest.approx((58.0, 23.7)) for a, _, _ in vary)
        assert notes and all(n.endswith("m off cover 1, to keep 2 m clear") for n in notes)
        for (acts, _, _), note in zip(vary, notes, strict=True):
            assert note.startswith(f"{round(dist((58.0, 20.0), acts[0].to), 1):g} m")
    if case == "wall near B":  # a longer or shorter wall is the variant's own change
        assert notes and set(notes) == {"0.2 m away from spawn B, to keep 4 m clear"}


def test_the_search_stops_at_its_caps_and_its_time(monkeypatch):
    actions, err = refused_by(PAPER, 3, COVER_BY_X)  # its snap takes 4 spots and 4 rule runs
    assert isinstance(snap(PAPER, 3, actions, err, results(PAPER)), Snapped)
    assert snap(PAPER, 3, actions, err, results(PAPER), until=0.0) == OUT_OF_BUDGET
    monkeypatch.setattr(snap_module, "RULE_RUNS", 3)
    assert snap(PAPER, 3, actions, err, results(PAPER)) == OUT_OF_BUDGET
    monkeypatch.setattr(snap_module, "RULE_RUNS", 20)
    monkeypatch.setattr(snap_module, "SPOT_CHECKS", 3)
    assert snap(PAPER, 3, actions, err, results(PAPER)) == OUT_OF_BUDGET


def test_snaps_that_end_past_the_budget_play_without_variants(monkeypatch):
    actions, err = refused_by(PAPER, 1, spawn("b", [58.0, 20.0]))
    with BotRound(PAPER, 1, CURRENT, results(PAPER), workers=1) as bots:
        assert bots._snaps({0: (actions, err)})[0][1]  # in time: variants too
    real = snap_module.snap

    def slow(*args):  # finds its snap, and ends past the round's budget
        got = real(*args[:-1])
        time.sleep(0.2)
        return got

    monkeypatch.setattr(rank_module, "snap", slow)
    monkeypatch.setattr(rank_module, "SNAP_BUDGET_S", 0.1)
    with BotRound(PAPER, 1, CURRENT, results(PAPER), workers=1) as bots:
        got, vary = bots._snaps({0: (actions, err)})[0]
    assert isinstance(got, Snapped) and vary == []


def test_a_round_past_its_snap_budget_refuses_as_before(monkeypatch):
    monkeypatch.setattr(rank_module, "SNAP_BUDGET_S", -1.0)
    on_cover = parse_actions(1, [spawn("b", [58.0, 20.0])])
    with BotRound(PAPER, 1, CURRENT, results(PAPER), rounds_per_side=4, workers=1) as bots:
        assert bots.test([on_cover]) == ["spawn B stands on cover 1"]


def test_on_a_large_map_snaps_and_refused_variants_go_through_the_pool(monkeypatch):
    """A snapped proposal, and a valid one whose variant 1 m up is refused for clearance."""
    by_wall, clear = (parse_actions(1, [spawn("b", p)]) for p in ([57.5, 29.5], [57.5, 30.1]))
    seen = []
    for workers in (2, 1):
        monkeypatch.setattr(rank_module, "_LARGE_MAP_CELLS", 0 if workers > 1 else 10**9)
        with BotRound(
            PAPER, 1, CURRENT, results(PAPER), rounds_per_side=4, workers=workers
        ) as bots:
            assert bots._large == (workers > 1)
            refusals = bots.test([by_wall, clear])
            played = [(o.proposal, o.version, o.actions, o.snapped) for o in bots.options]
        seen.append((refusals, played))
    assert seen[0] == seen[1]
    assert seen[0][0] == [None, None]
    assert (
        0,
        0,
        parse_actions(1, [spawn("b", [57.5, 30.1])]),
        "0.6 m away from wall 8, to keep 2 m clear",
    ) in seen[0][1]


@pytest.mark.skipif(os.environ.get("CI") == "true", reason="timing depends on the machine")
@pytest.mark.budget
@pytest.mark.serial
def test_a_search_with_no_snap_at_the_caps_stops_at_the_budget():
    """Spawn B 0.66 m from a wall on a map at every cap; no spot nearby passes the rules."""
    from tests.test_check_bounds import at_the_caps

    layout = Layout.model_validate(at_the_caps())
    actions, err = refused_by(layout, 1, spawn("b", [244.0, 247.0]))
    start = time.time()
    got = snap(layout, 1, actions, err, results(layout), until=start + snap_module.SNAP_BUDGET_S)
    assert got == OUT_OF_BUDGET
    assert time.time() - start < snap_module.SNAP_BUDGET_S + 1  # one rules check here is 0.3 s
