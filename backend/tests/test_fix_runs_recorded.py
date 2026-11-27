"""Whole fix runs on Luna's recorded answers: the paper sample and two planted unfair maps.

Each round's best card is approved, then the map is checked and played again. No model call:
the bots are seeded, so every request is the recorded one.
"""

from pathlib import Path

import pytest

from tests.fix_runs import Step, fix_run, load_map
from tests.replay import replay_settings


def run(name: str, tmp_path: Path) -> list[Step]:
    return fix_run(load_map(name), f"record-{name}", replay_settings(data_dir=tmp_path))


def in_band(step: Step) -> bool:
    return all(0.45 <= s <= 0.55 for s in step.shares)


def test_paper_spawns_hide_and_the_play_stays_fair_before_any_wall_changes(tmp_path):
    steps = run("paper", tmp_path)
    drawn = load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [3], [3]]
    assert steps[1].approved == "Move spawn B 10.3 m right and 5.3 m down"
    assert steps[2].problem == "no_safe_change"  # X can't fix rules 3 or 9, and the play is fair
    assert steps[3].approved == "Shrink cover 1 to 50%"  # rule 9
    after_3 = steps[3]
    assert 2 not in after_3.failing and in_band(after_3)
    assert after_3.layout["walls"] == drawn["walls"]
    # Rule 3 (spawn camping) is left for round 4, which adds a wall and still misses it.
    assert steps[4].approved == "Add a 2.6 m wall" and steps[4].failing == [3]
    assert len(steps[4].layout["walls"]) == len(drawn["walls"]) + 1
    assert sum(s.requests for s in steps) == 35
    assert sum(s.cost_usd for s in steps) == pytest.approx(0.022569, abs=1e-6)
