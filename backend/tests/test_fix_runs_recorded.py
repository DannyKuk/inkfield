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
]


def run(name: str, tmp_path: Path, **kw) -> FixRun:
    return fix_run(load_map(name), replay_settings(data_dir=tmp_path / "data"), **kw)


PAPER_COST, NO_COVER_COST, X_NEAR_B_COST = 0.023370, 0.024298, 0.010205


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
    assert labels and not [
        label for label in labels if re.search(r"\(\d+(\.\d+)?, \d", label)
    ]  # no coordinates


def test_paper_moves_spawn_b_then_x_and_adds_a_cover_but_rule_3_still_fails(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [3], [3]]
    # Round 1: moving spawn B fixes rules 1, 2 and 5, and tips the play to team B.
    assert steps[1].approved == steps[1].cards[0] == "Move spawn B 13.3 m right and 5.3 m down"
    assert len(steps[1].cards) == 3 and not steps[1].fair
    assert [round(s * 100, 1) for s in steps[1].shares] == [30.7, 70.1, 30.3]
    # Round 2: three X moves are offered; the first makes the play fair, rules 3 and 9 still fail.
    assert steps[2].approved == steps[2].cards[0]
    assert (
        steps[2].approved == "Move X 0.5 m left and 2.8 m down"
        " (1.6 m away from the wall 2.3 m left of X, to keep 2 m clear)"
    )
    assert len(steps[2].cards) == 3 and steps[2].fair and not steps[2].goal_met
    assert [round(s * 100, 1) for s in steps[2].shares] == [47.6, 51.9, 47.8]
    # Round 3: a shrunk cover and a new low one fix rule 9; rule 3 still fails and the play is fair.
    assert steps[3].approved == steps[3].cards[0]
    assert steps[3].approved == (
        "Shrink the low cover above spawn B to 50%, add a low cover 4 x 0.5 m, 4.8 m from X"
    )
    assert [round(s * 100, 1) for s in steps[3].shares] == [48.1, 52.4, 47.9]
    assert in_band(steps[3]) and not steps[3].goal_met and steps[3].requests == 6
    # Round 4 finds no safe change: the numbers repeat.
    assert steps[4].problem == "no_safe_change" and steps[4].approved is None
    assert steps[4].shares == steps[3].shares and steps[4].requests == 7
    assert [s.borderline for s in steps] == [False] * 5
    assert not any(s.goal_met for s in steps)
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert done.status == RunStatus.DONE
    assert done.note == (
        "No more rounds: rule 3 still fails (An enemy from spawn B reaches a spot that sees "
        "spawn A in only 2.0 s (needs 5.0 s)). The scene is built from this map."
    )
    assert sum(s.requests for s in steps) == 32
    assert_says_what_it_does(done)
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(PAPER_COST, abs=1e-6)


def test_no_cover_on_a_meets_the_goal_in_round_4_with_covers_and_an_11_m_wall(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [38.8, 32.5, 32.5, 10.9, 2.1]
    # Round 1 moves spawn B and stays unfair; round 2 finds no safe change and repeats it.
    assert steps[1].approved == steps[1].cards[0] == "Move spawn B 2.8 m right and 1 m down"
    assert steps[2].problem == "no_safe_change" and steps[2].approved is None
    assert steps[2].shares == steps[1].shares
    # Round 3 adds a low cover, a full cover and a small low one: still unfair, team A wins 39.6%.
    assert (
        steps[3].approved
        == steps[3].cards[0]
        == (
            "Add a low cover 2 x 2 m, 6.1 m from X, add a full cover 2 x 2 m, 6 m from X, "
            "add a low cover 1.6 x 1.6 m, 12.7 m from spawn A"
        )
    )
    assert len(steps[3].cards) == 1 and not steps[3].fair
    assert [round(s * 100, 1) for s in steps[3].shares] == [40.1, 60.9, 39.6]
    # Round 4 adds an 11 m wall and takes two low covers away: fair, but within the borderline band.
    assert (
        steps[4].approved
        == steps[4].cards[0]
        == (
            "Add a 11 m wall, 6.7 m from X, remove the low cover 18.8 m above-left of spawn B, "
            "remove the low cover 14.3 m above-left of spawn B"
        )
    )
    assert [round(s * 100, 1) for s in steps[4].shares] == [50.1, 52.1, 49.0]
    assert in_band(steps[4]) and steps[4].goal_met and steps[4].borderline
    walls = steps[4].layout["walls"]
    assert walls[:-1] == load_map("no-cover-a")["walls"] and len(walls) == 7
    assert walls[-1] == {"a": [25.0, 10.0], "b": [25.0, 21.0]}
    assert [len(s.layout["covers"]) for s in steps] == [8, 8, 8, 11, 9]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 35
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(NO_COVER_COST, abs=1e-6)


def test_x_near_b_is_fair_after_moving_spawn_a_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [37.1, 21.0, 1.9]
    # Round 1's card moves spawn A and leaves the play unfair; round 2 moves X and fixes it.
    assert steps[1].approved == "Move spawn A 1 m right and 3 m down"
    assert steps[1].card_borderline == [False, False] and not steps[1].goal_met
    assert steps[2].approved == "Move X 9 m left and 6 m up"
    assert steps[2].card_borderline == [False, True, False]
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert sum(s.requests for s in steps) == 17
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)


def test_x_near_b_replays_unchanged_with_memory_on_and_an_empty_store(tmp_path):
    folder = tmp_path / "fix-memory"
    memory = FixMemory(folder, FakeEmbedder)
    done = run("x-near-b", tmp_path, memory=memory)
    assert sum(s.requests for s in done.steps) == 17  # every request is the recorded one
    assert done.cost_usd == pytest.approx(X_NEAR_B_COST, abs=1e-6)
    # Both rounds' fixes are stored; the lookup before round 2 changes no request.
    assert FixStore(folder, FakeEmbedder()).count() == 2
