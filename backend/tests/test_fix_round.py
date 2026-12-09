"""One fix round end to end on fixed fake model answers and fake bot numbers. No model call."""

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel

from app.agent.fix_contract import FixProgress, fix_round_ask
from app.bots import run
from app.fixes import rank as rank_module
from app.fixes.card_text import LATER, shown
from app.fixes.round import NOTHING_PLAYED, REUSED, FixRound, run_fix_round
from app.fixes.steps import asking_line
from app.layout import Layout
from app.llm.cost import CostCallback, RunLedger, ledger_for
from app.rules.base import check
from app.settings import Settings
from tests.test_fix_answer import answer, proposal, spawn_move
from tests.test_fix_propose import RULE_CHECK, SIGHT, TURN_COST, FakeLuna, asks, said

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
PAPER_CHECK = {"passed": False, "rules": [r.to_dict() for r in check(PAPER)]}
ROUNDS = 12  # bot rounds per side in these tests; the bots themselves are faked
RETEST_SEED = rank_module.SEED + rank_module._SEED_STEP + rank_module._RETEST_OFFSET  # round 1
RETEST_SHIFT = 0.01  # the fake re-test's dice: team A's share moves by this much

# Call 1: B 6 m right (valid), B 18 m right (validation: move cap), X moved (answer check: round 2).
CALL_1 = answer(
    proposal(spawn_move("b", 52.7, 18.7), reason="Moves B out of A's sight (rules 2 and 5)."),
    proposal(spawn_move("b", 64.7, 18.7)),
    proposal({"action": "move_objective", "to": {"x": 47.3, "y": 29.6}}),
)
CALL_2 = answer(
    proposal(spawn_move("b", 45.7, 17.7), ids=[12], reason="Brings B closer to X (rule 12)."),
    proposal(spawn_move("b", 47.2, 15.7), ids=[12]),
    proposal(spawn_move("b", 47.2, 19.7), ids=[12]),
)
THREE_GOOD = answer(
    proposal(spawn_move("b", 52.7, 18.7)),
    proposal(spawn_move("b", 52.7, 22.7)),
    proposal(spawn_move("a", 18.0, 28.0), ids=[12], reason="Moves A down (rule 12)."),
)


@pytest.fixture
def cfg(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", openrouter_api_key="sk-test-FAKE")


@pytest.fixture(scope="module")
def base():
    return run(PAPER, rounds=10, seed=0, workers=1)


def with_share(base, share: float):
    return replace(
        base,
        normal=replace(base.normal, a_win_rate=share),
        swapped=replace(base.swapped, a_win_rate=share),
        spawn_a_win_rate=share,
    )


@pytest.fixture
def current(base) -> dict[str, Any]:
    """The run's playtest report of the paper sample: team A wins 60%, so the gap is 10."""
    report = with_share(base, 0.6).to_dict()
    return {**report, "fair": False, "batches": [], "layout_version": 1}


@pytest.fixture
def bots(base, monkeypatch):
    """Replaces the bots: `score[0](layout)` gives (failing must rules, team A's share).

    On the re-test's seed the share moves by `RETEST_SHIFT`, unless `score[1]` scores it."""
    score: list[Any] = [lambda layout: (5, 0.6), None]
    plays: list[Layout] = []

    def play(layout_json, rounds, seed, failing=None):
        layout = Layout.model_validate_json(layout_json)
        plays.append(layout)
        failing, share = score[0](layout)
        if seed == RETEST_SEED:
            failing, share = score[1](layout) if score[1] else (failing, share + RETEST_SHIFT)
        return failing, with_share(base, round(share, 4))

    monkeypatch.setattr(rank_module, "_play", play)
    return score, plays


def by_spawn_b(layout: Layout) -> tuple[int, float]:
    """Call 1's spots (B right of 50 m) fix rules but stay unfair; B near 45.7 is fair."""
    x = layout.markers.spawn_b[0]
    if x >= 50:
        return 3, 0.7
    return (1, 0.5) if 44 <= x < 46 else (5, 0.6)


def fix_round(cfg, current, script, **kw) -> tuple[FixRound, FakeLuna, list[dict]]:
    fake = FakeLuna(script=script)
    events: list[dict] = []

    def llm_for(ledger: RunLedger) -> BaseChatModel:
        return fake.model_copy(update={"callbacks": [CostCallback(ledger)]})

    round_no = kw.pop("round_no", 1)
    kw = {"rounds_per_side": ROUNDS, "workers": 1} | kw
    out = run_fix_round(
        "run-1",
        round_no,
        PAPER.model_dump(mode="json"),
        PAPER_CHECK,
        current,
        on_event=events.append,
        settings=cfg,
        llm_for=llm_for,
        **kw,
    )
    fix_round_ask(1, out.found())  # the question's own check: 1-3 cards, or a problem and none
    return out, fake, events


def request(fake: FakeLuna, call: int) -> str:
    """The map and round text of a scripted reply's call (no tool turns in these scripts)."""
    return "\n".join(m.content for m in fake.seen[call][1][1:3])


def test_goal_met_after_call_1_makes_no_second_call(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (0, 0.5)
    out, fake, _ = fix_round(cfg, current, [said(THREE_GOOD)])
    assert len(fake.seen) == 1 and len(out.calls) == 1
    assert out.goal_met and out.problem is None and out.stopped is None
    assert len(out.options) == 3
    assert out.cost_usd == pytest.approx(TURN_COST)


def test_the_map_the_outside_questions_were_asked_on_reaches_the_rule_check_tool(
    cfg, current, bots, monkeypatch
):
    score, _ = bots
    score[0] = lambda layout: (0, 0.5)
    seen = []
    monkeypatch.setattr("app.fixes.tools.check_spots", lambda *args, **_: seen.append(args))
    asked = PAPER.model_copy(update={"outside": []})
    fix_round(cfg, current, [asks(RULE_CHECK), said(THREE_GOOD)], asked=asked)
    assert len(seen) == 1 and seen[0][2] is asked


def test_goal_met_on_the_first_play_but_not_the_retest_is_no_safe_change(cfg, current, bots):
    score, _ = bots
    score[:] = [lambda layout: (0, 0.5), lambda layout: (5, 0.6)]  # the re-test: no better
    out, fake, _ = fix_round(cfg, current, [said(THREE_GOOD)])
    assert len(fake.seen) == 1 and out.goal_met
    assert out.problem == "no_safe_change" and out.options == []


def test_goal_met_on_the_first_play_and_one_card_after_the_retest_is_shown_alone(
    cfg, current, bots
):
    score, _ = bots

    def only_one(layout):
        return (0, 0.5) if tuple(layout.markers.spawn_b) == (52.7, 18.7) else (5, 0.6)

    score[:] = [lambda layout: (0, 0.5), only_one]
    out, fake, _ = fix_round(cfg, current, [said(THREE_GOOD)])
    assert len(fake.seen) == 1 and out.goal_met and out.problem is None
    assert len(out.options) == 1


def test_call_2_sees_call_1s_results_and_refusals_and_both_are_ranked_together(cfg, current, bots):
    score, _ = bots
    score[0] = by_spawn_b
    out, fake, _ = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])
    assert len(fake.seen) == 2 and not out.goal_met
    assert "Earlier proposals" not in request(fake, 0)
    second = request(fake, 1)
    assert "Earlier proposals:" in second
    assert "move_spawn spawn=b to=(52.7, 18.7)" in second
    assert "spawn A's side wins 70%" in second and "not fair" in second
    assert "failing rules 1, 3, 4, 8, 9, 11" in second  # rules 2 and 5 hold there
    assert "a move is at most 16 m" in second  # validation's refusal
    assert "move_objective" in second  # the answer check's refusal
    assert len(out.refusals) == 2
    # Call 2's fair option (1 failing) leads; call 1's (3 failing, still fewer than 5) follows;
    # the other two of call 2 do not improve on the map (5 failing, as unfair).
    first, second_card = out.options
    assert first["reason"] == "Fixes rule 12 (Bots say fair)."  # code writes it from the chips
    assert first["fixes"] == [12]
    assert first["normal"]["a_win_rate"] == 0.51  # the re-test's share, not the first play's 0.5
    assert second_card["label"] == "Move spawn B 6 m right"
    assert second_card["fixes"] == [2, 5]
    assert out.cost_usd == pytest.approx(2 * TURN_COST)


def test_a_card_carries_the_contracts_fields(cfg, current, bots):
    score, _ = bots
    score[0] = by_spawn_b
    out, _, _ = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])
    card = out.options[1]
    assert card["id"] == "option_2"
    assert card["cost"] == 2.5
    assert card["actions"] == [{"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}]
    assert card["before"] == PAPER.model_dump(mode="json")
    assert card["after"]["markers"]["spawn_b"] == [52.7, 18.7]
    assert card["normal"]["a_win_rate"] == card["swapped"]["a_win_rate"] == 0.71  # re-test's
    assert card["reason"] == (
        "Fixes rules 2 (Spawns can't see each other) and 5 (X not visible from a spawn)."
    )
    assert out.outcome.failing_ids == [1, 2, 3, 5, 9, 12]
    assert out.found()["failing"] == [1, 2, 3, 5, 9, 12]
    assert out.found()["escalation"].startswith(
        "The map misses the goal: rules 1, 2, 3, 5, 9 and 12 still fail."
    )
    assert "rule 1 still fails (" in out.found()["escalation_details"]


def test_no_safe_change_after_two_calls(cfg, current, bots):
    out, fake, _ = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])  # nothing improves
    assert len(fake.seen) == 2
    assert out.problem == "no_safe_change" and out.options == []
    assert out.found()["escalation"]
    ask = fix_round_ask(1, out.found())
    assert ask["question"] == "No safe change found in this round" and ask["retry"] is None


def test_a_lone_improving_option_is_shown_alone(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (3, 0.6) if layout.markers.spawn_b[0] >= 50 else (5, 0.6)
    out, _, _ = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])
    assert out.problem is None
    assert [c["label"] for c in out.options] == ["Move spawn B 6 m right"]


def test_two_spots_for_spawn_b_that_play_the_same_make_one_card(cfg, current, bots):
    score, _ = bots
    proposed = {(52.7, 18.7), (52.6, 19.7), (18.0, 28.0)}  # both B spots: same cost and rules

    def improves_as_proposed(layout: Layout) -> tuple[int, float]:
        markers = {layout.markers.spawn_a, layout.markers.spawn_b}
        return (3, 0.6) if markers & proposed else (5, 0.6)

    score[0] = improves_as_proposed
    script = answer(
        proposal(spawn_move("b", 52.7, 18.7)),
        proposal(spawn_move("b", 52.6, 19.7)),
        proposal(spawn_move("a", 18.0, 28.0)),
    )
    out, _, _ = fix_round(cfg, current, [said(script)])
    assert [c["label"] for c in out.options] == [
        "Move spawn A 0.1 m left and 2.1 m down",
        "Move spawn B 5.9 m right and 1 m down",  # cheaper than 6 m right by 0.004: it ranks first
    ]


def test_a_card_that_only_adds_a_spawn_a_move_to_a_cheaper_card_is_dropped(cfg, current, bots):
    score, _ = bots
    spots = {(52.7, 18.7)}  # as proposed; the variants don't improve

    score[0] = lambda layout: (3, 0.6) if layout.markers.spawn_b in spots else (5, 0.6)
    script = answer(
        proposal(spawn_move("b", 52.7, 18.7)),
        proposal(spawn_move("b", 52.7, 18.7), spawn_move("a", 18.0, 28.0)),
    )
    out, _, _ = fix_round(cfg, current, [said(script)])
    assert [c["label"] for c in out.options] == ["Move spawn B 6 m right"]


def test_a_budget_stop_before_call_2_keeps_call_1s_cards(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (3, 0.6)
    out, fake, _ = fix_round(cfg, current, [said(THREE_GOOD)], budget_usd=TURN_COST)
    assert len(fake.seen) == 1 and len(out.calls) == 2
    assert out.stopped and "budget is used up" in out.stopped
    assert out.problem is None and len(out.options) == 3


def test_a_spent_budget_after_call_1_played_is_no_safe_change(cfg, current, bots):
    _, plays = bots
    out, fake, _ = fix_round(cfg, current, [said(THREE_GOOD)], budget_usd=TURN_COST)
    assert len(fake.seen) == 1 and plays
    assert out.stopped and "budget is used up" in out.stopped
    assert out.problem == "no_safe_change" and out.options == []
    assert fix_round_ask(1, out.found())["retry"] is None


def test_a_spent_budget_before_anything_was_played_is_a_round_that_couldnt_finish(
    cfg, current, bots
):
    _, plays = bots
    refused = answer(proposal(spawn_move("b", 64.7, 18.7)))
    out, fake, _ = fix_round(cfg, current, [said(refused)], budget_usd=TURN_COST)
    assert len(fake.seen) == 1 and plays == []
    assert out.stopped and "budget is used up" in out.stopped
    assert out.problem == "failed"
    assert fix_round_ask(1, out.found())["retry"] == "retry"


def test_a_failed_second_request_with_no_cards_is_a_round_that_couldnt_finish(cfg, current, bots):
    _, plays = bots
    out, _, _ = fix_round(cfg, current, [said(THREE_GOOD), ValueError("boom")])
    assert plays and out.stopped == "the model call failed (ValueError)"
    assert out.problem == "failed" and out.options == []


def test_two_unreadable_answers_are_a_round_that_couldnt_finish(cfg, current, bots):
    out, fake, _ = fix_round(cfg, current, [said("not json"), said("not json")])
    assert len(fake.seen) == 2 and out.stopped is None
    assert out.problem == "failed" and out.options == [] and out.refusals == []


def test_everything_refused_on_its_merits_is_no_safe_change(cfg, current, bots):
    _, plays = bots
    # The move cap, and B on wall 11 with no valid spot within the 3 m a snap may move it.
    refused = answer(proposal(spawn_move("b", 64.7, 18.7)), proposal(spawn_move("b", 39, 26.1)))
    out, _, _ = fix_round(cfg, current, [said(refused), said("not json")])
    assert plays == [] and len(out.refusals) == 2
    assert out.problem == "no_safe_change"


def test_a_failed_first_call_plays_nothing(cfg, current, bots):
    _, plays = bots
    out, _, events = fix_round(cfg, current, [ValueError("boom")])
    assert out.problem == "failed" and out.stopped == "the model call failed (ValueError)"
    assert plays == [] and len(out.calls) == 1
    assert [(e["phase"], e["progress"]) for e in events] == [
        ("ideas", 0.0),
        ("ideas", 0.0),
        ("ideas", 1.0),
    ]
    assert [e["line"] for e in events] == [None, asking_line(False), NOTHING_PLAYED]


def test_progress_runs_ideas_testing_ideas_testing_retest_and_rises(cfg, current, bots):
    score, _ = bots
    score[0] = by_spawn_b
    _, _, events = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])
    for event in events:
        FixProgress.model_validate(event)
    names = [e["phase"] for e in events]
    phases = [p for i, p in enumerate(names) if i == 0 or names[i - 1] != p]
    assert phases == ["ideas", "testing", "ideas", "testing", "retest"]
    progress = [e["progress"] for e in events]
    assert progress == sorted(progress) and progress[0] == 0.0 and progress[-1] == 1.0
    ideas = [e for e in events if e["phase"] == "ideas"]
    assert all(e["option"] is None and e["bot_rounds_total"] is None for e in ideas)
    retest = [e for e in events if e["phase"] == "retest"]
    retest_rounds = 3 * 2 * ROUNDS * rank_module.RETEST_FACTOR
    assert retest[-1]["bot_rounds_done"] == retest[-1]["bot_rounds_total"] == retest_rounds
    assert retest[-1]["options"] == 3


def test_goal_met_skips_call_2s_ideas(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (0, 0.5)
    _, _, events = fix_round(cfg, current, [said(THREE_GOOD)])
    ideas = [e for e in events if e["phase"] == "ideas"]
    assert all(e["progress"] <= 0.2 for e in ideas)  # call 2's span starts at 0.4
    assert events[-1]["phase"] == "retest" and events[-1]["progress"] == 1.0


def test_a_retry_after_a_spent_budget_runs_on_its_own_budget(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (0, 0.5)  # the retry's options meet the goal: one call is enough
    budget = 2 * TURN_COST
    first, fake, _ = fix_round(cfg, current, [said("not json")] * 2, budget_usd=budget)
    assert len(fake.seen) == 2 and first.problem == "failed" and first.stopped is None
    assert first.cost_usd == pytest.approx(budget)  # the whole budget is spent
    retry, fake, _ = fix_round(cfg, current, [said(THREE_GOOD)], budget_usd=budget, try_no=1)
    assert len(fake.seen) == 1 and retry.stopped is None  # not refused for the first try's spend
    assert retry.problem is None and len(retry.options) == 3
    ledger = ledger_for("run-1", cfg)
    assert [c.tag for c in ledger.store.calls("run-1")] == ["fix round 1"] * 2 + [
        "fix round 1 try 1"
    ]
    assert ledger.store.total("run-1") == pytest.approx(3 * TURN_COST)  # the run's cap sees all


def test_a_retry_that_spends_its_budget_after_playing_is_no_safe_change(cfg, current, bots):
    out, _, _ = fix_round(cfg, current, [said(THREE_GOOD)], budget_usd=TURN_COST, try_no=1)
    assert out.stopped and out.problem == "no_safe_change"


def lines_of(events: list[dict]) -> list[str]:
    return [e["line"] for e in events if e["line"]]


def test_the_round_says_what_it_is_doing_in_order(cfg, current, bots):
    score, _ = bots
    score[0] = by_spawn_b
    _, _, events = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])
    lines = lines_of(events)
    assert lines[0] == asking_line(False)
    assert "Idea: move spawn B 6 m right" in lines
    assert asking_line(True) in lines
    assert lines.index("Bots are playing 3 options one after another") < lines.index(
        asking_line(True)
    )
    assert lines[-1] == "Re-test done: 3 options played again"
    assert any(line.startswith("Playing the best 3 options again") for line in lines)
    for event in events:
        FixProgress.model_validate(event)


def test_tool_calls_show_as_lines_and_move_the_bar_inside_the_ideas_span(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (0, 0.5)
    script = [asks(RULE_CHECK, SIGHT), said(THREE_GOOD)]
    _, fake, events = fix_round(cfg, current, script)
    checks = [e for e in events if e["line"] and e["line"].startswith("Checking")]
    assert [e["line"] for e in checks] == [
        "Checking: move spawn B 6 m right",
        "Checking: can near spawn A see near spawn B?",
    ]
    assert 0 < checks[0]["progress"] < checks[1]["progress"] <= 0.2
    assert len(fake.seen) == 2  # the lines add no request


def test_a_kept_answer_is_not_asked_again_and_says_so(cfg, current, bots):
    from app.fixes.memo import CallMemo

    score, _ = bots
    score[0] = lambda layout: (0, 0.5)
    memo = CallMemo(cfg.data_dir / "memo.db", "run-1", 1, 0)
    fix_round(cfg, current, [said(THREE_GOOD)], memo=memo)
    _, fake, events = fix_round(cfg, current, [], memo=memo)
    assert fake.seen == [] and REUSED in lines_of(events)


def test_a_stop_met_while_the_agent_works_still_keeps_its_answer(cfg, current, bots):
    from app.fixes.memo import CallMemo

    memo = CallMemo(cfg.data_dir / "memo.db", "run-1", 1, 0)
    score, _ = bots
    score[0] = lambda layout: (0, 0.5)
    fake = FakeLuna(script=[asks(RULE_CHECK), said(THREE_GOOD)])

    class Stopped(Exception):
        pass

    def stop_on_a_check(event: dict) -> None:
        if event["line"] and event["line"].startswith("Checking"):
            raise Stopped

    def llm_for(ledger: RunLedger) -> BaseChatModel:
        return fake.model_copy(update={"callbacks": [CostCallback(ledger)]})

    with pytest.raises(Stopped):
        run_fix_round(
            "run-1",
            1,
            PAPER.model_dump(mode="json"),
            PAPER_CHECK,
            current,
            on_event=stop_on_a_check,
            settings=cfg,
            llm_for=llm_for,
            memo=memo,
            rounds_per_side=ROUNDS,
            workers=1,
        )
    assert len(fake.seen) == 2 and memo.get(0) is not None  # both requests were paid and kept


def test_a_card_shows_the_chip_sentence_never_the_agents_reason(cfg, current, bots):
    score, _ = bots
    score[0] = by_spawn_b
    reason = "Quokkas juggle lanterns; this alone cannot fix rule 12, it only helps rule 7."
    odd = answer(
        proposal(spawn_move("b", 52.7, 18.7), ids=[2, 5], reason=reason),
        proposal(spawn_move("b", 45.7, 17.7), ids=[12], reason=reason),
        proposal(spawn_move("b", 52.7, 22.7), ids=[2], reason=reason),
    )
    out, _, _ = fix_round(cfg, current, [said(odd)])
    assert len(out.options) >= 2 and any(o["fixes"] for o in out.options)
    for option in out.options:
        assert option["reason"].startswith(shown(option["fixes"]))
        if option["fixes"]:
            assert option["reason"] == shown(option["fixes"])
        assert not {"quokkas", "alone", "only"} & set(
            re.findall(r"[a-z]+", option["reason"].lower())
        )


REMOVE_COVERS = answer(
    proposal({"action": "remove_cover", "index": 0}),
    proposal({"action": "remove_cover", "index": 1}),
)


@pytest.mark.parametrize(
    ("round_no", "ideas", "later"), [(1, THREE_GOOD, True), (4, REMOVE_COVERS, False)]
)
def test_a_card_that_fixes_no_rule_says_what_it_improves_and_whether_rounds_remain(
    cfg, current, bots, round_no, ideas, later
):
    score, _ = bots
    score[:] = [lambda layout: (5, 0.56), lambda layout: (5, 0.56)]  # fairer, no rule fixed
    out, _, _ = fix_round(cfg, current, [said(ideas)], round_no=round_no)
    cards = [o for o in out.options if not o["fixes"]]
    assert cards
    for option in cards:
        assert (
            "Closer to fair (rule 12): over both arrangements A wins 60.0% → 56.0%"
            in (option["reason"])
        )
        assert option["reason"].endswith(LATER) == later


def tried_codes(out: FixRound) -> list[str]:
    return [t["code"] for t in out.tried]


def test_a_round_with_no_card_keeps_what_it_tried_and_why_in_plain_words(cfg, current, bots):
    out, _, _ = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])  # nothing improves
    assert out.problem == "no_safe_change"
    assert {"too_far", "no_better", "wrong_kind"} <= set(tried_codes(out))
    far = next(t for t in out.tried if t["code"] == "too_far")
    assert far["reason"] == "Refused: spawn B would move 18 m, over the 16 m limit."
    assert far["idea"].startswith("Move spawn B")
    for t in out.tried:  # plain words: no rule ids, no cover or wall indices
        assert not re.search(r"\brules? \d|\b(cover|wall) \d", t["idea"] + t["reason"])
    ask = fix_round_ask(1, out.found())
    assert ask["tried"] == out.tried and ask["tried_more"] == out.tried_more == 0


def test_an_idea_that_beat_the_map_once_but_not_the_retest_says_so(cfg, current, bots):
    score, _ = bots
    score[:] = [lambda layout: (0, 0.5), lambda layout: (5, 0.6)]  # the re-test: no better
    out, _, _ = fix_round(cfg, current, [said(THREE_GOOD)])
    assert out.problem == "no_safe_change"
    assert set(tried_codes(out)) == {"retest_no_better"}


def test_an_idea_tested_with_more_failing_rules_than_now_is_worse(cfg, current, bots):
    score, _ = bots
    score[:] = [lambda layout: (9, 0.6), None]
    out, _, _ = fix_round(cfg, current, [said(THREE_GOOD), said(THREE_GOOD)])
    # call 2 asked for the same changes again: each idea is listed once, with its first reason
    assert tried_codes(out) == ["worse"] * 3
    assert len({t["idea"] for t in out.tried}) == 3 and out.tried_more == 0


def test_an_idea_asked_again_that_made_a_card_is_not_listed_as_a_repeat(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (3, 0.6)
    out, _, _ = fix_round(cfg, current, [said(THREE_GOOD), said(THREE_GOOD)])
    assert len(out.options) == 3 and out.tried == []


def test_a_repeat_of_a_change_the_bots_played_in_this_round_by_other_actions_is_listed_once(
    cfg, current, bots
):
    out, _, _ = fix_round(cfg, current, [said(CALL_2), said(CALL_2)])
    assert tried_codes(out) == ["no_better"] * 3


def test_ideas_that_improved_but_were_not_re_tested_say_so(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (3, 0.6)  # six ideas improve on the map; the best three are re-tested
    out, _, _ = fix_round(cfg, current, [said(THREE_GOOD), said(CALL_2)])
    assert "outranked" in tried_codes(out)
    outranked = next(t for t in out.tried if t["code"] == "outranked")
    assert outranked["reason"] == (
        "Not re-tested: other ideas did better or made nearly the same change."
    )


def test_an_idea_that_improved_but_only_adds_to_a_cheaper_card_is_left_out(cfg, current, bots):
    score, _ = bots
    score[0] = lambda layout: (3, 0.6) if layout.markers.spawn_b == (52.7, 18.7) else (5, 0.6)
    script = answer(
        proposal(spawn_move("b", 52.7, 18.7)),
        proposal(spawn_move("b", 52.7, 18.7), spawn_move("a", 18.0, 28.0)),
    )
    out, _, _ = fix_round(cfg, current, [said(script)])
    assert [c["label"] for c in out.options] == ["Move spawn B 6 m right"]
    left = [t for t in out.tried if t["code"] == "left_out"]
    assert [t["reason"] for t in left] == ["Left out: another option makes nearly the same change."]


def test_a_snapped_idea_is_listed_as_the_bots_played_it_with_the_move_in_its_label(
    cfg, current, bots
):
    _, plays = bots
    spot = answer(proposal(spawn_move("b", 57.5, 29.5)), proposal(spawn_move("b", 52.7, 18.7)))
    out, _, _ = fix_round(cfg, current, [said(spot), said(spot)])  # nothing improves
    snapped = [t for t in out.tried if "away from the wall" in t["idea"]]
    assert plays and len(snapped) == 1 and snapped[0]["code"] == "no_better"
    assert snapped[0]["idea"].startswith("Move spawn B 10.8 m right and 11.4 m down (0.6 m away")
    assert "keep_out" not in tried_codes(out)  # it was refused for keep-out, then moved and played
    assert snapped[0]["reason"].startswith("Tested with the bots: no better than now")


def test_ideas_dropped_by_the_answer_check_are_kept_with_their_reason(cfg, current, bots):
    wrong = answer(
        proposal(spawn_move("b", 52.7, 18.7), ids=[99]),
        proposal(spawn_move("b", 52.7, 22.7), ids=[]),
        proposal(spawn_move("a", 18.0, 28.0), ids=[7777]),
    )
    out, _, _ = fix_round(cfg, current, [said(wrong), said(wrong)])
    assert out.problem == "no_safe_change"
    assert tried_codes(out) == ["no_rule"] * 3
    assert out.tried[0]["reason"] == "Refused: it names no rule the change aims at."


def test_a_round_with_cards_lists_only_the_ideas_that_made_none(cfg, current, bots):
    score, _ = bots
    score[:] = [by_spawn_b, None]
    out, _, _ = fix_round(cfg, current, [said(CALL_1), said(CALL_2)])
    assert out.options and "too_far" in tried_codes(out)
    assert not {o["label"] for o in out.options} & {t["idea"] for t in out.tried}
