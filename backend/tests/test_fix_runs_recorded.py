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


def test_paper_ends_with_rules_1_2_3_and_5_failing_as_a_far_play_is_no_gain(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9]] * 3 + [[1, 2, 3, 5]] * 2
    # Every spawn or X move that fixes rules 1, 2 and 5 plays 27 or more points from fair: it
    # counts two misses, so rounds 1 and 2 have no card and the spawns and X stay.
    assert steps[1].problem == steps[2].problem == "no_safe_change"
    assert steps[1].approved is steps[2].approved is None
    assert steps[1].layout["markers"] == steps[2].layout["markers"] == drawn["markers"]
    # Round 3: shrinking cover 1 fixes rule 9 and the play stays fair.
    assert steps[3].approved == "Shrink cover 1 to 50%" and len(steps[3].cards) == 2
    assert in_band(steps[3])
    assert [round(s * 100, 1) for s in steps[3].shares] == [51.3, 49.1, 51.1]
    # Round 4 finds nothing for rule 1 (it needs walls) and the scene is built as it is.
    assert steps[4].problem == "no_safe_change" and steps[4].approved is None
    assert not steps[4].goal_met
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert done.status == RunStatus.DONE
    assert done.note and done.note.startswith("No more rounds: rule 1 still fails")
    assert sum(s.requests for s in steps) == 40
    assert done.cost_usd == pytest.approx(0.035531, abs=1e-6)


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
