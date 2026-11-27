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


def test_paper_spawn_camping_is_fixed_by_a_screen_near_spawn_a_in_round_3(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [9], [9]]
    # Round 1 hides the spawns (rules 1, 2 and 5); its one card played unfair after approval.
    assert steps[1].approved == "Move spawn B 13.3 m right and 4.3 m down"
    assert [round(s * 100, 1) for s in steps[1].shares] == [44.2, 50.6, 46.8]
    assert steps[1].layout["walls"] == drawn["walls"]
    assert steps[2].approved == "Move X 0.8 m right and 0.1 m up" and in_band(steps[2])
    # Round 3: full cover along the screen the map text gives fixes rule 3 and stays fair.
    assert steps[3].approved == "Add a full cover 0.5 x 5.8 m at (22.5, 25.9), 4.4 m from spawn A"
    assert in_band(steps[3]) and steps[3].layout["walls"] == drawn["walls"]
    # Rule 9 failed before round 3, so the screen's new narrow passage beside it was allowed.
    assert steps[4].problem == "no_safe_change"
    assert done.status == RunStatus.DONE
    assert done.note.startswith("No more rounds: rule 9 still fails")
    assert sum(s.requests for s in steps) == 39
    assert done.cost_usd == pytest.approx(sum(s.cost_usd for s in steps))


def test_no_cover_on_a_gets_low_cover_mirrored_from_b_in_round_3(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [34.7, 18.3, 18.3, 6.1, 6.1]
    assert steps[1].approved == "Move spawn B 2.5 m right and 1 m down"
    assert steps[2].problem == "no_safe_change"
    # Three low covers on A's side, like the ones near B: 18.3 to 6.1 points.
    assert (
        steps[3].approved
        == steps[3].cards[0]
        == (
            "Add a low cover 2 x 2 m at (14, 5), 17.5 m from spawn A, "
            "add a low cover 2 x 2 m at (19, 11), 14.2 m from X, "
            "add a low cover 2 x 2 m at (14, 29), 12.7 m from spawn A"
        )
    )
    assert len(steps[3].cards) == 3 and steps[4].problem == "no_safe_change"
    assert not steps[-1].goal_met  # team A wins 56.1% as laid out
    assert done.note.startswith("No more rounds: rule 12 still fails")
    assert sum(s.requests for s in steps) == 31
    assert done.cost_usd == pytest.approx(sum(s.cost_usd for s in steps))


def test_x_near_b_is_fair_after_moving_spawn_b_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [24.7, 19.7, 1.8]
    assert steps[1].approved == "Move spawn B 2 m up"
    assert steps[2].approved == "Move X 11 m left and 2 m up"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 17
    assert done.cost_usd == pytest.approx(0.011521, abs=1e-6)
