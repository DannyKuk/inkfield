"""Whole fix runs through the graph on Luna's recorded answers: the paper sample and two planted
unfair maps. Each round's best card is approved and a round without one is skipped, as a user
would. No model call: the bots are seeded, so every request is the recorded one, and their games
are read from `fixtures/bot_games.json` (see `tests/bot_games.py`).
"""

from pathlib import Path

import pytest

from app.agent.runs import RunStatus
from app.llm.recording import ReplayMiss
from app.memory.service import FixMemory
from app.memory.store import FixStore
from tests.fix_runs import FixRun, Step, fix_run, load_map
from tests.replay import replay_settings
from tests.test_fix_memory import FakeEmbedder, chroma_cannot_embed  # noqa: F401

pytestmark = [
    pytest.mark.real_stages,
    pytest.mark.real_fixes,
]


def run(name: str, tmp_path: Path, **kw) -> FixRun:
    return fix_run(load_map(name), replay_settings(data_dir=tmp_path / "data"), **kw)


PAPER_COST, NO_COVER_COST, X_NEAR_B_COST = 0.028980, 0.021881, 0.012497


def in_band(step: Step) -> bool:
    return all(0.45 <= s <= 0.55 for s in step.shares)


def test_paper_moves_spawn_b_and_x_and_screens_spawn_a_leaving_only_rule_3(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [3], [3]]
    # Round 1: moving spawn B fixes rules 1, 2 and 5 but plays far from fair.
    assert steps[1].approved == "Move spawn B 6.8 m right and 5.8 m down"
    assert [round(s * 100, 1) for s in steps[1].shares] == [10.5, 88.9, 10.8]
    # Round 2: moving X brings the play back near fair.
    assert steps[2].approved == "Move X 0.3 m left and 4.4 m down"
    # Round 3: two thin full covers screen spawn A and cover 1 shrinks, which fixes rule 9.
    assert steps[3].approved.startswith("Add a full cover 0.5 x 4 m at (23.1, 23.5)")
    assert steps[3].approved.endswith("shrink cover 1 to 70%") and len(steps[3].cards) == 3
    assert in_band(steps[3])
    assert [round(s * 100, 1) for s in steps[3].shares] == [50.2, 51.1, 49.6]
    # Round 4 finds nothing safe and the scene is built as it is.
    assert steps[4].problem == "no_safe_change" and steps[4].approved is None
    assert not steps[4].goal_met
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert done.status == RunStatus.DONE
    assert done.note and done.note.startswith("No more rounds: rule 3 still fails")
    assert sum(s.requests for s in steps) == 40
    assert done.cost_usd == pytest.approx(PAPER_COST, abs=1e-6)


def test_no_cover_on_a_is_fair_after_adding_covers_and_two_walls(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [40.6, 40.6, 40.6, 20.5, 1.5]
    assert steps[1].problem == steps[2].problem == "no_safe_change"
    assert steps[3].approved == steps[3].cards[0] and steps[3].approved.startswith(
        "Add 2 low covers 1.6 x 1.6 m: at (14, 11)"
    )
    assert steps[4].approved == steps[4].cards[0] and steps[4].approved.startswith(
        "Add a 9 m wall at (17.8, 23)"
    )
    assert len(steps[4].cards) == 2
    assert steps[-1].goal_met and in_band(steps[-1])
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 25
    assert done.cost_usd == pytest.approx(NO_COVER_COST, abs=1e-6)


# A rule_check reply now names the limit a spot breaks: re-record the run.
@pytest.mark.xfail(raises=ReplayMiss, strict=True, reason="needs the X near B run re-recorded")
def test_x_near_b_is_fair_after_moving_spawn_a_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [33.9, 10.2, 2.3]
    assert steps[1].approved == "Move spawn A 1.5 m right and 1 m down"
    assert steps[2].approved == "Move X 10.5 m left and 0.5 m up"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 21
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)


def test_x_near_b_replays_unchanged_with_memory_on_and_an_empty_store(tmp_path):
    folder = tmp_path / "fix-memory"
    memory = FixMemory(folder, FakeEmbedder)
    done = run("x-near-b", tmp_path, memory=memory)
    assert sum(s.requests for s in done.steps) == 21  # every request is the recorded one
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)
    # Round 1's fix is stored mid-run; the lookup before round 2 changes no request.
    assert FixStore(folder, FakeEmbedder()).count() == 2
