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


def test_paper_meets_the_goal_in_round_4_by_removing_cover_1(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 5, 9], [3, 9], [9], []]
    # Round 1 moves spawn A out of B's sight (rules 1 and 2), at a price: B's side now wins.
    assert steps[1].approved == "Move spawn A 5.1 m left and 8.1 m down"
    assert len(steps[1].cards) == 3
    assert [round(s * 100, 1) for s in steps[1].shares] == [23.1, 77.4, 22.9]
    # Round 2 hides X from the spawns (rule 5); fewer failing rules rank before fairness.
    assert steps[2].approved == "Move X 11.3 m left and 5.4 m down"
    assert [round(s * 100, 1) for s in steps[2].shares] == [81.2, 17.5, 81.9]
    # Round 3: two full covers screen the spawns (rule 3) and the play is fair again.
    assert steps[3].approved == (
        "Add a full cover 0.9 x 0.6 m at (15.6, 29.8), 4.9 m from spawn A, "
        "add a full cover 1.5 x 4.8 m at (41.8, 19.6), 5 m from spawn B, "
        "add a low cover 2 x 1 m at (40, 34), 7.1 m from X"
    )
    assert len(steps[3].cards) == 3 and in_band(steps[3])
    # Round 4: removing cover 1 opens the narrow passage (rule 9).
    assert steps[4].approved == "Remove cover 1" and len(steps[4].cards) == 2
    assert drawn["covers"][1] not in steps[4].layout["covers"]
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert [round(s * 100, 1) for s in steps[4].shares] == [50.9, 49.0, 50.9]
    assert steps[4].goal_met
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 34
    assert done.cost_usd == pytest.approx(0.024328, abs=1e-6)


def test_no_cover_on_a_is_fair_after_removing_three_of_bs_covers_in_round_4(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [36.4, 30.6, 30.6, 30.6, 4.2]
    assert steps[1].approved == "Move spawn B 2 m right and 1 m down" and len(steps[1].cards) == 1
    assert steps[2].problem == steps[3].problem == "no_safe_change"
    # Covers 4 to 6 stand on B's side (x 45 m): taking them away evens the cover out.
    assert (
        steps[4].approved == steps[4].cards[0] == "Remove cover 4, remove cover 5, remove cover 6"
    )
    assert len(steps[4].cards) == 3
    assert steps[-1].goal_met and in_band(steps[-1])
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 29
    assert done.cost_usd == pytest.approx(0.022916, abs=1e-6)


def test_x_near_b_is_fair_after_moving_spawn_b_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [22.8, 6.6, 4.3]
    assert steps[1].approved == "Move spawn B 2 m up"
    assert steps[2].approved == "Move X 10 m left"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 10
    assert done.cost_usd == pytest.approx(0.008126, abs=1e-6)
