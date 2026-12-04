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
    # the flank mix moved the playtest numbers in every recorded run's first request
    pytest.mark.xfail(reason="recorded runs need a paid re-record", run=False),
]


def run(name: str, tmp_path: Path, **kw) -> FixRun:
    return fix_run(load_map(name), replay_settings(data_dir=tmp_path / "data"), **kw)


PAPER_COST, NO_COVER_COST, X_NEAR_B_COST = 0.031780, 0.030986, 0.009787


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


def test_paper_moves_both_spawns_adds_a_cover_and_still_fails_rules_2_and_3(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    failing = [[1, 2, 3, 5, 9], [2, 3, 5, 9], [2, 3, 5, 9], [2, 3], [2, 3]]
    assert [s.failing for s in steps] == failing
    # Round 1: moving both spawns fixes rule 1 and keeps the play near fair.
    assert steps[1].approved == (
        "Move spawn A 5.1 m left and 11.9 m up, move spawn B 10.3 m right and 11.3 m down"
    )
    assert len(steps[1].cards) == 1
    assert [round(s * 100, 1) for s in steps[1].shares] == [52.6, 48.2, 52.2]
    # Round 2 finds no safe change for X.
    assert steps[2].problem == "no_safe_change" and steps[2].approved is None
    # Round 3: a full cover by X and a smaller low cover fix rules 5 and 9; 2 and 3 still fail.
    assert steps[3].approved == steps[3].cards[0]
    assert steps[3].approved == (
        "Add a full cover 0.5 x 2 m, 4.7 m from X, shrink the low cover above spawn B to 50%"
    )
    assert len(steps[3].cards) == 3
    assert [round(s * 100, 1) for s in steps[3].shares] == [49.0, 51.0, 49.0]
    assert in_band(steps[3]) and not steps[3].goal_met
    # Round 4 finds no safe change, so the numbers repeat round 3's.
    assert steps[4].problem == "no_safe_change" and steps[4].approved is None
    assert [round(s * 100, 1) for s in steps[4].shares] == [49.0, 51.0, 49.0]
    # Fair, but after round 3 another bot test could read the other way.
    assert [s.borderline for s in steps] == [False, False, False, True, True]
    assert steps[3].card_borderline == [True, False, False]  # round 3's three cards
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert done.status == RunStatus.DONE
    assert done.note and done.note.startswith("No more rounds: rule 2 still fails")
    assert "rule 3 still fails" in done.note
    assert sum(s.requests for s in steps) == 43
    assert_says_what_it_does(done)
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(PAPER_COST, abs=1e-6)


def test_no_cover_on_a_stays_unfair_after_a_spawn_move_and_three_covers(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [39.2, 37.7, 37.7, 16.0, 16.0]
    # Round 1 moves spawn B a little: still far from fair. Round 2 finds no safe change.
    assert steps[1].approved == "Move spawn B 2 m right and 1 m down" and len(steps[1].cards) == 2
    assert steps[2].problem == "no_safe_change" and steps[2].approved is None
    # Round 3 adds covers and tips the play the other way: team A now wins 65.6%.
    assert steps[3].approved == steps[3].cards[0] and steps[3].approved.startswith(
        "Add a low cover 1.6 x 1.6 m, 5 m from X, add 2 low covers 6 x 6 m: "
    )
    assert len(steps[3].cards) == 3
    assert [round(s * 100, 1) for s in steps[3].shares] == [65.2, 34.0, 65.6]
    assert steps[4].problem == "no_safe_change" and steps[4].approved is None  # numbers repeat
    assert not any(s.goal_met for s in steps)
    assert done.status == RunStatus.DONE
    assert done.note and done.note.startswith("No more rounds: rule 12 still fails")
    assert "leans A, 65.6% over both arrangements" in done.note
    assert sum(s.requests for s in steps) == 38
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(NO_COVER_COST, abs=1e-6)


def test_x_near_b_is_fair_after_moving_spawn_a_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [33.1, 11.1, 3.3]
    # Round 1's card nudges spawn A and leaves the play unfair; round 2 moves X and fixes it.
    assert steps[1].approved == "Move spawn A 1 m right and 1 m down"
    assert steps[1].card_borderline == [False, False] and not steps[1].goal_met
    assert steps[2].approved == "Move X 10 m left and 1 m up"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 13
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)


def test_x_near_b_replays_unchanged_with_memory_on_and_an_empty_store(tmp_path):
    folder = tmp_path / "fix-memory"
    memory = FixMemory(folder, FakeEmbedder)
    done = run("x-near-b", tmp_path, memory=memory)
    assert sum(s.requests for s in done.steps) == 13  # every request is the recorded one
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)
    # Both rounds' fixes are stored; the lookup before round 2 changes no request.
    assert FixStore(folder, FakeEmbedder()).count() == 2
