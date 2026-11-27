"""Whole fix runs through the graph on Luna's recorded answers: the paper sample and two planted
unfair maps. Each round's best card is approved and a round without one is skipped, as a user
would. No model call: the bots are seeded, so every request is the recorded one, and their games
are read from `fixtures/bot_games.json` (see `tests/bot_games.py`).
"""

from pathlib import Path

import pytest

from app.agent.runs import RunStatus
from tests.fix_runs import FixRun, Step, fix_run, load_map
from tests.replay import replay_settings

pytestmark = [
    pytest.mark.real_stages,
    pytest.mark.real_fixes,
]


def run(name: str, tmp_path: Path, **kw) -> FixRun:
    return fix_run(load_map(name), replay_settings(data_dir=tmp_path / "data"), **kw)


def in_band(step: Step) -> bool:
    return all(0.45 <= s <= 0.55 for s in step.shares)


def test_paper_spawns_hide_and_the_play_is_fair_without_wall_changes_until_round_3(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [3], [3]]
    assert steps[1].approved == "Move spawn B 10.3 m right and 5.3 m down"
    after_1 = steps[1]  # rules 1, 2 and 5 fixed, fair, walls as drawn
    assert 2 not in after_1.failing and in_band(after_1)
    assert after_1.layout["walls"] == drawn["walls"]
    assert steps[2].problem == "no_safe_change"  # X can't fix rules 3 or 9: skipped
    # Round 3 fixes rule 9 and costs fairness: team A wins 44.1% as laid out.
    assert steps[3].approved == (
        "Add a low cover 2 x 2 m at (51, 30), 6.7 m from X, shrink cover 1 to 50%"
    )
    assert [round(s * 100, 1) for s in steps[3].shares] == [44.1, 52.1, 46.0]
    assert steps[3].layout["walls"] == drawn["walls"]
    # Round 4 adds a wall: fair again, but rule 3 (spawn camping) still fails.
    assert steps[4].approved == "Add a 4.8 m wall at (54.9, 32.8), 9 m from spawn B"
    assert in_band(steps[4])
    assert len(steps[4].layout["walls"]) == len(drawn["walls"]) + 1
    assert done.status == RunStatus.DONE
    assert done.note.startswith("No more rounds: rule 3 still fails")
    assert sum(s.requests for s in steps) == 35
    assert done.cost_usd == pytest.approx(sum(s.cost_usd for s in steps))


def test_no_cover_on_a_gets_much_fairer_but_only_in_rounds_3_and_4(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [34.7, 34.7, 34.7, 27.3, 10.1]
    # Spawn moves of 1-2 m and X moves change nothing: the low cover near B decides.
    assert [s.problem for s in steps[1:3]] == ["no_safe_change"] * 2
    assert steps[3].cards == ["Add a full cover 2.4 x 2.4 m at (23, 21), 7.1 m from X"]
    assert steps[3].cards == [steps[3].approved]
    assert steps[4].cards == ["Add a 11.4 m wall at (19, 10.2), 14.7 m from X"]
    assert steps[4].cards == [steps[4].approved]
    assert steps[-1].gap < steps[0].gap - 20 and not steps[-1].goal_met
    assert done.note.startswith("No more rounds: rule 12 still fails")
    assert sum(s.requests for s in steps) == 30
    assert done.cost_usd == pytest.approx(sum(s.cost_usd for s in steps))


def test_x_near_b_is_fair_after_moving_spawn_b_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [24.7, 18.1, 3.5]
    assert steps[1].approved == "Move spawn B 1 m left and 3 m up"
    assert steps[2].approved == "Move X 10.5 m left and 3 m up"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 19
    assert done.cost_usd == pytest.approx(0.011286, abs=1e-6)
