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


PAPER_COST, NO_COVER_COST, X_NEAR_B_COST = 0.010449, 0.012488, 0.007917
WHITEBOARD_EXTRA_COST = 0.020741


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


def test_paper_moves_both_spawns_then_x_and_code_adds_a_cover_that_meets_the_goal(tmp_path):
    done = run("paper", tmp_path)
    steps, drawn = done.steps, load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [9], [9], []]
    # Round 1: moving both spawns fixes rules 1, 2, 3 and 5, and tips the play to team B.
    assert len(steps[1].cards) == 1 and steps[1].approved == steps[1].cards[0]
    assert steps[1].approved == (
        "Move spawn A 5.1 m left and 11.1 m down, move spawn B 10.8 m right and 5.3 m down"
    )
    assert not steps[1].fair and [round(s * 100, 1) for s in steps[1].shares] == [30.3, 70.1, 30.1]
    # Round 2: two X moves are offered; the first makes the play fair, rule 9 still fails.
    assert steps[2].approved == steps[2].cards[0] == "Move X 4.3 m left and 5.4 m down"
    assert len(steps[2].cards) == 2 and steps[2].fair and not steps[2].goal_met
    assert [round(s * 100, 1) for s in steps[2].shares] == [50.1, 51.5, 49.3]
    # Round 3: no model request; code's own card, a small low cover in the narrow passage, fixes
    # rule 9 and the run meets the goal.
    assert steps[3].approved == steps[3].cards[0]
    assert steps[3].approved == "Add a low cover 2.1 x 0.5 m, 7.7 m from spawn B"
    assert [round(s * 100, 1) for s in steps[3].shares] == [48.0, 50.9, 48.5]
    assert in_band(steps[3]) and steps[3].goal_met and steps[3].requests == 0
    assert [s.borderline for s in steps] == [False] * 4
    assert [len(s.layout["covers"]) for s in steps] == [2, 2, 2, 3]
    assert all(s.layout["walls"] == drawn["walls"] for s in steps)
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert [s.requests for s in steps] == [0, 12, 4, 0]
    assert_says_what_it_does(done)
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(PAPER_COST, abs=1e-6)


def test_no_cover_on_a_meets_the_goal_in_round_3_with_three_low_covers(tmp_path):
    done = run("no-cover-a", tmp_path)
    steps = done.steps
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [38.8, 38.8, 38.8, 2.3]
    # Rounds 1 and 2 find no safe change and repeat the numbers.
    for step in steps[1:3]:
        assert step.problem == "no_safe_change" and step.approved is None
        assert step.shares == steps[0].shares
    # Round 3 adds three low covers: fair, not on the borderline.
    assert (
        steps[3].approved
        == steps[3].cards[0]
        == (
            "Add a low cover 1.3 x 1.3 m, 12.7 m from spawn A, "
            "add 2 low covers 1.6 x 1.6 m: 12.7 m from spawn A; 14.2 m from X"
        )
    )
    assert len(steps[3].cards) == 1 and steps[3].fair
    assert [round(s * 100, 1) for s in steps[3].shares] == [47.7, 51.7, 48.0]
    assert in_band(steps[3]) and steps[3].goal_met and not steps[3].borderline
    assert [s.layout["walls"] for s in steps] == [load_map("no-cover-a")["walls"]] * 4
    assert [len(s.layout["covers"]) for s in steps] == [8, 8, 8, 11]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    assert [s.requests for s in steps] == [0, 6, 9, 2]
    assert_cards_say_their_chips(done)
    assert done.cost_usd == pytest.approx(NO_COVER_COST, abs=1e-6)


def test_x_near_b_is_fair_after_moving_spawn_a_and_x(tmp_path):
    done = run("x-near-b", tmp_path)
    steps = done.steps
    assert [round(s.gap, 1) for s in steps] == [37.1, 25.4, 4.4]
    # Round 1's card moves spawn A and leaves the play unfair; round 2 moves X and fixes it.
    assert steps[1].approved == (
        "Move spawn A 1.8 m right and 1 m down (1.2 m away from the wall right of spawn A, "
        "to keep 2 m clear)"
    )
    assert steps[1].card_borderline == [False, False] and not steps[1].goal_met
    assert steps[2].approved == "Move X 10 m left"
    assert steps[2].card_borderline == [False]
    assert steps[-1].goal_met and in_band(steps[-1]) and steps[-1].borderline  # no round 3 or 4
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


def test_whiteboard_meets_the_goal_in_round_2_and_both_extra_rounds_for_rule_8_find_no_card(
    tmp_path,
):
    done = run("whiteboard", tmp_path, extra=True)
    steps = done.steps
    assert [s.round for s in steps] == [0, 1, 2, 5, 6]  # 5 and 6: the extra rounds, answered Yes
    assert all(s.failing == [] for s in steps)
    assert [s.fair for s in steps] == [False, False, True, True, True]
    assert [round(s.gap, 1) for s in steps] == [19.0, 19.0, 4.4, 4.4, 4.4]
    # Round 1 finds nothing; round 2 moves X and meets the goal.
    assert steps[1].problem == "no_safe_change" and steps[1].approved is None
    assert steps[2].approved == steps[2].cards[0] == "Move X 2.1 m right and 1.8 m up"
    assert steps[2].goal_met and steps[2].problem is None and len(steps[2].cards) == 1
    assert [round(s * 100, 1) for s in steps[2].shares] == [54.4, 46.4, 54.0]
    # Both extra rounds find no safe change, so the map stays as round 2 left it.
    for step in steps[3:]:
        assert step.problem == "no_safe_change" and step.approved is None and not step.cards
        assert step.shares == steps[2].shares
        assert step.layout == steps[2].layout
    assert steps[2].layout != steps[0].layout
    assert steps[2].layout["walls"] == load_map("whiteboard")["walls"]
    assert [s.requests for s in steps] == [0, 6, 2, 9, 10]
    assert (done.status, done.note) == (RunStatus.DONE, None)
    # What the agent tried: a cover or wall refused, or one that missed rule 8.
    for step in steps[3:]:
        assert step.tried and all(reason for *_, reason in step.tried)
        assert {code for _, code, _ in step.tried} <= {"breaks_rule", "misses_aim"}
    assert {code for _, code, _ in steps[3].tried} == {"breaks_rule", "misses_aim"}
    # Round 5's walls through the low cover right of X are cut at it, keeping the longer piece: the
    # 11.9 m wall 5.6 m from X is a 6.7 m one the bots play and that misses the aim.
    assert [t[1] for t in steps[3].tried if t[0].startswith("Add a 6.7 m wall, 5.6 m from X")] == [
        "misses_aim"
    ]
    assert steps[3].tried[-1][0].startswith("Add a 3.9 m wall, 6.3 m from X, add a 2.8 m wall")
    assert {code for _, code, _ in steps[4].tried} == {"breaks_rule"}
    assert done.cost_usd == pytest.approx(WHITEBOARD_EXTRA_COST, abs=1e-6)
