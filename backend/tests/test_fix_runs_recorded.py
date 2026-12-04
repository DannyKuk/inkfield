"""Whole fix runs through the graph on Luna's recorded answers: the paper sample and two planted
unfair maps. Each round's best card is approved and a round without one is skipped, as a user
would. No model call: the bots are seeded, so every request is the recorded one, and their games
are read from `fixtures/bot_games.json` (see `tests/bot_games.py`).
"""

import re
from pathlib import Path

import pytest

from app.agent.runs import RunStatus
from app.fixes.card_text import shown
from app.memory.service import FixMemory
from app.memory.store import FixStore
from tests.fix_runs import FixRun, Step, fix_run, load_map
from tests.replay import replay_settings
from tests.test_fix_memory import FakeEmbedder, chroma_cannot_embed  # noqa: F401

pytestmark = [
    pytest.mark.real_stages,
    pytest.mark.real_fixes,
    # support's lane moved the playtest numbers in every recorded run's first request
    pytest.mark.xfail(reason="recorded runs need a paid re-record", run=False),
]


def run(name: str, tmp_path: Path, **kw) -> FixRun:
    return fix_run(load_map(name), replay_settings(data_dir=tmp_path / "data"), **kw)


PAPER_COST, NO_COVER_COST, X_NEAR_B_COST = 0.009841, 0.026899, 0.008201


def in_band(step: Step) -> bool:
    return all(0.45 <= s <= 0.55 for s in step.shares)


def assert_says_what_it_does(done: FixRun) -> None:
    """The replayed rounds sent plain-words lines: the agent's request, its ideas, the bots."""
    lines = done.lines
    assert lines and all(isinstance(line, str) and line for line in lines)
    assert any(line.startswith("Asking the agent for ideas") for line in lines)
    assert any(line.startswith("Idea: ") for line in lines)
    assert any(line.startswith("Bots ") for line in lines)
    assert any(line.startswith("Re-test") for line in lines)


def assert_cards_say_their_chips(done: FixRun) -> None:
    """Every replayed card shows the chip sentence, not the recorded agent's reason."""
    cards = [c for s in done.steps for c in s.card_texts]
    assert cards and all(text.startswith(shown(fixes)) for fixes, _, text in cards)
    assert any(text for *_, text in cards)
    assert all(("Breaks" in text) == bool(lost) for _, lost, text in cards)
    labels = [label for s in done.steps for label in s.cards]
    assert labels and not [label for label in labels if re.search(r"\(\d", label)]  # no coordinates


def test_paper_moves_both_spawns_then_x_and_adds_a_low_cover_and_meets_the_goal(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    failing = [[1, 2, 3, 5, 9], [9], [9], []]
    assert [s.failing for s in steps] == failing
    # Round 1: moving both spawns fixes rules 1, 2, 3 and 5, and tips the play to team B.
    assert steps[1].approved == (
        "Move spawn A 5.1 m left and 11.1 m down, move spawn B 8.3 m right and 6.3 m down"
    )
    assert len(steps[1].cards) == 1 and not steps[1].fair
    assert [round(s * 100, 1) for s in steps[1].shares] == [34.6, 65.1, 34.7]
    # Round 2: three X moves are offered; the first brings the play back to fair, rule 9 fails.
    assert steps[2].approved == steps[2].cards[0] == "Move X 5.3 m left and 7.4 m down"
    assert len(steps[2].cards) == 3 and steps[2].fair and not steps[2].goal_met
    assert [round(s * 100, 1) for s in steps[2].shares] == [50.0, 50.5, 49.7]
    # Round 3: a small low cover fixes rule 9 (no model request) and the goal is met.
    assert (
        steps[3].approved == steps[3].cards[0] == "Add a low cover 2.1 x 0.5 m, 10 m from spawn B"
    )
    assert [round(s * 100, 1) for s in steps[3].shares] == [49.3, 52.4, 48.4]
    assert in_band(steps[3]) and steps[3].goal_met and steps[3].requests == 0
    assert [s.borderline for s in steps] == [False] * 4
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 14
    assert_says_what_it_does(done)
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(PAPER_COST, abs=1e-6)


def test_no_cover_on_a_stays_unfair_after_three_covers_and_an_11_m_wall(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [39.3, 39.3, 39.3, 17.1, 11.5]
    # Rounds 1 and 2 find no safe change; the numbers repeat.
    assert all(s.problem == "no_safe_change" and s.approved is None for s in steps[1:3])
    # Round 3 adds a full cover and two low ones: still unfair, team A wins 33.6%.
    assert steps[3].approved == steps[3].cards[0]
    assert steps[3].approved.startswith("Add a full cover 2 x 6 m, 5.1 m from X, add a low cover")
    assert len(steps[3].cards) == 3 and not steps[3].fair
    assert [round(s * 100, 1) for s in steps[3].shares] == [34.3, 67.1, 33.6]
    # Round 4 adds an 11.3 m wall (no lone wall under 2 m) and the play still leans to team B.
    assert steps[4].approved == steps[4].cards[0] == "Add a 11.3 m wall, 10 m from X"
    assert [round(s * 100, 1) for s in steps[4].shares] == [38.7, 61.5, 38.6]
    assert not steps[4].fair and not steps[4].goal_met and not steps[4].borderline
    assert not any(s.goal_met for s in steps)
    walls = steps[4].layout["walls"]
    assert walls[:-1] == load_map("no-cover-a")["walls"] and len(walls) == 7
    assert walls[-1] == {"a": [36.0, 25.0], "b": [44.0, 17.0]}
    assert done.status == RunStatus.DONE
    assert done.note == (
        "No more rounds: rule 12 still fails (the bots find it unfair: leans B, 61.4% over both "
        "arrangements, fair is 45-55%). The scene is built from this map."
    )
    assert sum(s.requests for s in steps) == 34
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(NO_COVER_COST, abs=1e-6)


def test_x_near_b_is_fair_after_moving_spawn_a_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [34.7, 14.3, 2.0]
    # Round 1's card moves spawn A and leaves the play unfair; round 2 moves X and fixes it.
    assert steps[1].approved == "Move spawn A 2 m right and 1 m down"
    assert steps[1].card_borderline == [False] and not steps[1].goal_met
    assert steps[2].approved == "Move X 10 m left"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 12
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)


def test_x_near_b_replays_unchanged_with_memory_on_and_an_empty_store(tmp_path):
    folder = tmp_path / "fix-memory"
    memory = FixMemory(folder, FakeEmbedder)
    done = run("x-near-b", tmp_path, memory=memory)
    assert sum(s.requests for s in done.steps) == 12  # every request is the recorded one
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)
    # Both rounds' fixes are stored; the lookup before round 2 changes no request.
    assert FixStore(folder, FakeEmbedder()).count() == 2
