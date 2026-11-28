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


def test_paper_meets_the_goal_in_round_4_by_replacing_wall_16(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [3], []]
    # Round 1 hides the spawns (rules 1, 2 and 5) and stays fair, walls as drawn.
    assert steps[1].approved == "Move spawn B 6.3 m right and 5.3 m down"
    assert len(steps[1].cards) == 3
    assert [round(s * 100, 1) for s in steps[1].shares] == [48.9, 50.6, 49.1]
    assert steps[1].layout["walls"] == drawn["walls"]
    assert steps[2].problem == "no_safe_change"  # X can't fix rules 3 or 9: skipped
    # Round 3: a smaller cover 1 fixes rule 9 and stays fair. The two-cover screen near spawn A is
    # refused: rule 9 would go from 1 to 2 narrow passages while it still fails.
    assert steps[3].approved == "Shrink cover 1 to 70%" and len(steps[3].cards) == 1
    assert in_band(steps[3]) and steps[3].layout["walls"] == drawn["walls"]
    # Round 4: a wall near spawn A in place of wall 16 fixes rule 3 (spawn camping).
    assert steps[4].approved == "Add a 6.2 m wall at (23.1, 25.5), 5 m from spawn A, remove wall 16"
    assert drawn["walls"][16] not in steps[4].layout["walls"]
    assert len(steps[4].layout["walls"]) == len(drawn["walls"])
    assert [round(s * 100, 1) for s in steps[4].shares] == [50.8, 48.7, 51.1]
    assert steps[4].goal_met
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 32
    assert done.cost_usd == pytest.approx(0.025130, abs=1e-6)


def test_no_cover_on_a_is_fair_after_two_low_covers_on_a_side_in_round_3(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [33.7, 18.4, 18.4, 3.0]
    assert steps[1].approved == "Move spawn B 2.5 m right and 1 m down"
    assert steps[2].problem == "no_safe_change"
    # Two low covers on A's side, like the ones near B: 18.4 to 3.0 points, fair.
    assert (
        steps[3].approved
        == steps[3].cards[0]
        == (
            "Add a low cover 1.3 x 1.3 m at (14, 29), 12.7 m from spawn A, "
            "add a low cover 1.6 x 1.6 m at (14, 35), 17.5 m from spawn A"
        )
    )
    assert len(steps[3].cards) == 1
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 4
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 18
    assert done.cost_usd == pytest.approx(0.014481, abs=1e-6)


def test_x_near_b_is_fair_after_moving_spawn_b_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [24.9, 12.5, 1.0]
    assert steps[1].approved == "Move spawn B 2 m left"
    assert steps[2].approved == "Move X 11.8 m left and 1.8 m up"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 15
    assert done.cost_usd == pytest.approx(0.011312, abs=1e-6)
