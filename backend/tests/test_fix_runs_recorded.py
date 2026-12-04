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
from app.llm.recording import ReplayMiss
from app.memory.service import FixMemory
from app.memory.store import FixStore
from tests.fix_runs import FixRun, Step, fix_run, load_map
from tests.replay import replay_settings
from tests.test_fix_memory import FakeEmbedder, chroma_cannot_embed  # noqa: F401

pytestmark = [
    pytest.mark.real_stages,
    pytest.mark.real_fixes,
    # the bots now play X and the spawns spread, so Luna's map text changed: a paid re-record
    pytest.mark.xfail(raises=ReplayMiss, strict=True, reason="Luna's answers need re-recording"),
]


def run(name: str, tmp_path: Path, **kw) -> FixRun:
    return fix_run(load_map(name), replay_settings(data_dir=tmp_path / "data"), **kw)


PAPER_COST, NO_COVER_COST, X_NEAR_B_COST = 0.029728, 0.023658, 0.009879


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


def test_paper_moves_spawn_b_and_x_adds_a_cover_and_still_fails_rule_3(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [3], [3]]
    # Round 1: moving spawn B fixes rules 1, 2 and 5 but plays far from fair.
    assert steps[1].approved == "Move spawn B 7.3 m right and 4.3 m down"
    assert len(steps[1].cards) == 1
    assert [round(s * 100, 1) for s in steps[1].shares] == [9.4, 90.0, 9.7]
    # Round 2: moving X brings the play back near fair.
    assert steps[2].approved == "Move X 4.4 m down" and len(steps[2].cards) == 1
    assert [round(s * 100, 1) for s in steps[2].shares] == [54.7, 46.3, 54.2]
    # Round 3: a low cover fixes rule 9; rule 3 still fails, so the goal is not met.
    assert steps[3].approved == steps[3].cards[0]
    assert steps[3].approved == "Add a low cover 2.1 x 0.5 m, 9.3 m from spawn B"
    assert len(steps[3].cards) == 2 and steps[3].cards[1].startswith("Add a full cover 2 x 2 m, ")
    assert [round(s * 100, 1) for s in steps[3].shares] == [54.0, 45.6, 54.2]
    assert in_band(steps[3]) and not steps[3].goal_met
    # Round 4 finds no safe change, so the numbers repeat round 3's.
    assert steps[4].problem == "no_safe_change" and steps[4].approved is None
    assert [round(s * 100, 1) for s in steps[4].shares] == [54.0, 45.6, 54.2]
    # Fair, but round 2's 46.3% with sides swapped and the later rounds' 54% could flip.
    assert [s.borderline for s in steps] == [False, False, True, True, True]
    assert steps[3].card_borderline == [False, False]  # round 3's two cards
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert done.status == RunStatus.DONE
    assert done.note and done.note.startswith("No more rounds: rule 3 still fails")
    assert sum(s.requests for s in steps) == 42
    assert_says_what_it_does(done)
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(PAPER_COST, abs=1e-6)


def test_no_cover_on_a_is_fair_after_adding_covers_and_two_walls(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [40.6, 40.6, 40.6, 20.5, 1.9]
    assert steps[1].problem == steps[2].problem == "no_safe_change"
    assert steps[3].approved == steps[3].cards[0] and steps[3].approved.startswith(
        "Add 2 low covers 1.6 x 1.6 m: "
    )
    assert steps[4].approved == steps[4].cards[0] and steps[4].approved.startswith(
        "Add a 7.2 m wall, "
    )
    assert len(steps[4].cards) == 1
    assert steps[-1].goal_met and in_band(steps[-1])
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 26
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(NO_COVER_COST, abs=1e-6)


def test_x_near_b_is_fair_after_moving_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [33.9, 33.9, 1.7]
    assert steps[1].problem == "no_safe_change" and steps[1].approved is None
    assert steps[2].approved == "Move X 9 m left"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 15
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)


def test_x_near_b_replays_unchanged_with_memory_on_and_an_empty_store(tmp_path):
    folder = tmp_path / "fix-memory"
    memory = FixMemory(folder, FakeEmbedder)
    done = run("x-near-b", tmp_path, memory=memory)
    assert sum(s.requests for s in done.steps) == 15  # every request is the recorded one
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)
    # Round 2's fix is stored; the lookup before it changes no request.
    assert FixStore(folder, FakeEmbedder()).count() == 1
