"""The extra rounds for rule 8 once the goal is met: the keep rule, the question, the round.

Fake model answers and fake bots; nothing calls a model."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel

from app.agent.fix_contract import fix_round_ask, suggestions_ask
from app.bots import run
from app.fixes import rank as rank_module
from app.fixes import suggestion
from app.fixes.round import run_fix_round
from app.fixes.suggestion import Aim, Sight, keeps, verdict
from app.layout import Layout
from app.llm.cost import CostCallback, RunLedger
from app.rules.base import RuleResult, check
from app.settings import Settings
from tests.test_fix_answer import answer, proposal
from tests.test_fix_propose import FakeLuna, said

WALK = Sight(47.6, 13.0)  # the walkthrough's final map: the long line and the duel view


# --- The keep rule: the doc's cases 6 to 10 ---------------------------------------------------

FAIR = {"failing_musts": 0, "fair": True, "borderline": False}


@pytest.mark.parametrize(
    ("case", "before", "after", "play", "expected"),
    [
        ("6: fixed", WALK, Sight(39.6, 0.0), FAIR, "fixed"),
        ("7: line 5.2 m shorter, view under half", WALK, Sight(42.4, 3.0), FAIR, "better"),
        ("8: duel only, view halved", Sight(38.0, 12.0), Sight(39.0, 6.0), FAIR, "better"),
        ("8: duel only, fixed", Sight(38.0, 12.0), Sight(39.0, 2.0), FAIR, "fixed"),
        ("8: line better, duel unchanged", WALK, Sight(42.0, 13.0), FAIR, "better"),
        ("8: duel better, line a little shorter", WALK, Sight(46.0, 3.0), FAIR, "better"),
        ("8: line fixed, duel a little smaller", WALK, Sight(39.0, 7.0), FAIR, "better"),
        ("9: line 3.6 m shorter", WALK, Sight(44.0, 13.0), FAIR, None),
        ("9: line better but duel worse", WALK, Sight(42.0, 14.0), FAIR, None),
        ("9: duel better but line longer", WALK, Sight(48.0, 3.0), FAIR, None),
        ("9: line fixed but duel worse", WALK, Sight(39.0, 14.0), FAIR, None),
        ("9: view 8 m is over 7 m", Sight(38.0, 16.0), Sight(38.0, 8.0), FAIR, None),
        ("9: view not under half", WALK, Sight(44.0, 7.0), FAIR, None),
        ("9: a passing line fails after", Sight(38.0, 12.0), Sight(41.0, 2.0), FAIR, None),
        ("9: a passing duel fails after", Sight(47.6, 1.0), Sight(39.0, 3.0), FAIR, None),
        ("10: not fair (74.0%)", WALK, Sight(39.6, 0.0), {**FAIR, "fair": False}, None),
        ("10: fair but borderline", WALK, Sight(39.6, 0.0), {**FAIR, "borderline": True}, None),
        ("10: a must lost", WALK, Sight(39.6, 0.0), {**FAIR, "failing_musts": 1}, None),
        ("10: rule 11 fails after", WALK, Sight(39.6, 0.0), {**FAIR, "broken": [11]}, None),
        ("unmeasured after", WALK, Sight(None, 0.0), FAIR, None),
    ],
)
def test_keep_rule(case: str, before: Sight, after: Sight, play: dict, expected: str | None):
    assert keeps(before, after, **play) == expected, case


def test_the_limits_count_as_passing():
    assert verdict(WALK, Sight(40.0, 2.0)) == "fixed"
    assert verdict(WALK, Sight(42.6, 6.5)) == "better"  # exactly 5 m shorter, exactly half


# --- The question ------------------------------------------------------------------------------

LONG = "The walk from spawn A to X has a clear line of sight 47.6 m long; keep it under 40 m."
DUEL = (
    "Both teams' ways to X see each other across X from 22 m or more (A for 14 m of its walk, "
    "B for 13 m, longest line 39.5 m). Fights start there, far from X. Hide one way."
)


def rule(rule_id: int, passed: bool, **kw: Any) -> dict[str, Any]:
    base = {"name": f"Rule {rule_id}", "kind": "suggest", "value": None, "threshold": None}
    base |= {"unit": "", "explanation": f"Rule {rule_id} says so. More words.", "location": []}
    return {**base, "id": rule_id, "passed": passed, **kw}


def rule8(explanation: str, value: float) -> dict[str, Any]:
    name = "No extreme sightlines"
    return rule(8, False, name=name, value=value, threshold=40.0, explanation=explanation)


def test_the_question_lists_each_failing_check_of_rule_8_first_then_the_other_suggestions():
    rules = [rule(3, True, kind="must"), rule(11, False), rule8(f"{LONG} {DUEL}", 47.6)]
    ask = suggestions_ask(rules, extra=1)
    assert ask["kind"] == "suggestions" and ask["question"] == "Try another fix round?"
    assert (ask["round"], ask["extra"], ask["extras"]) == (5, 1, 2)
    assert ask["body"].endswith("but some suggested rules are still open:")
    assert [(o["rule"], o["aimed"]) for o in ask["open"]] == [(8, True), (8, True), (11, False)]
    assert ask["open"][0]["text"] == LONG
    assert ask["open"][1]["text"].startswith("Both teams' ways to X see each other")
    assert ask["open"][1]["text"].endswith("longest line 39.5 m).")
    assert ask["open"][2]["text"] == "Rule 11 says so."
    assert (ask["options"], ask["skip"], ask["stop"], ask["retry"]) == (
        [{"id": "try", "label": "Try another round"}],
        "skip",
        None,
        None,
    )
    assert "about 100 s" in ask["hint"] and "at most $0.02" in ask["hint"]
    assert "last extra round" not in ask["hint"]


def test_the_second_question_says_it_is_the_last_and_one_rule_reads_singular():
    ask = suggestions_ask([rule8(DUEL, 38.0)], extra=2)
    assert ask["body"].endswith("but a suggested rule is still open:")
    assert [o["text"][:14] for o in ask["open"]] == ["Both teams' wa"]  # the duel alone
    assert ask["hint"].endswith("This is the last extra round.") and ask["round"] == 6


def test_the_escalation_names_the_aim():
    line, details = suggestion.escalation(rule8(f"{LONG} {DUEL}", 47.6))
    assert line.startswith(
        "The goal is met. This round aims at suggestion 8 (No extreme sightlines): the walk from"
    )
    assert details == f"{LONG} {DUEL}"


# --- The round -------------------------------------------------------------------------------

WHITEBOARD = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "whiteboard-sketch.layout.json").read_text())
)
WB_RULES = check(WHITEBOARD)  # every must passes; rules 8 and 11 fail
WB_CHECK = {"passed": True, "rules": [r.to_dict() for r in WB_RULES]}
X, Y = WHITEBOARD.markers.objective
ROUNDS = 12
EXTRA = 5
RETEST_SEED = rank_module.SEED + EXTRA * rank_module._SEED_STEP + rank_module._RETEST_OFFSET


def screen(dx: float, dy: float, w: float, d: float) -> dict[str, Any]:
    centre = {"x": X + dx, "y": Y + dy}
    size = {"width": w, "depth": d}
    return {"action": "add_cover", "centre": centre, "size": size, "height": "full"}


# Three screens validation lets through on this map; the fake rule 8 numbers below decide.
SCREENS = answer(
    proposal(screen(11, -6, 6, 2), ids=[8], reason="Screens the far line (rule 8)."),
    proposal(screen(5.25, -6, 2, 6), ids=[8], reason="Screens the line (rule 8)."),
    proposal(screen(5.25, -3.8, 2, 6), ids=[8], reason="Screens the duel (rule 8)."),
)


def screen_at(layout: Layout) -> tuple[float, float] | None:
    """The new screen's centre from X, None on the map as it is."""
    if len(layout.covers) == len(WHITEBOARD.covers):
        return None
    xs, ys = zip(*layout.covers[-1].points, strict=True)
    return (min(xs) + max(xs)) / 2 - X, (min(ys) + max(ys)) / 2 - Y


def fake_sight(layout: Layout, rules: list[RuleResult]) -> Sight:
    """By the new screen's place: 3 m above X fixes rule 8, 6 m above makes it clearly better,
    11 m right of X changes little."""
    if (at := screen_at(layout)) is None:
        return Sight(46.1, 11.0)
    cx, cy = at
    if cx > 8:
        return Sight(45.5, 10.0)
    return Sight(39.0, 1.0) if cy > -4.5 else Sight(41.0, 5.0)


@pytest.fixture
def cfg(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", openrouter_api_key="sk-test-FAKE")


@pytest.fixture(scope="module")
def base():
    return run(WHITEBOARD, rounds=10, seed=0, workers=1)


def with_share(base, share: float):
    return replace(
        base,
        normal=replace(base.normal, a_win_rate=share),
        swapped=replace(base.swapped, a_win_rate=share),
        spawn_a_win_rate=share,
    )


@pytest.fixture
def bots(base, monkeypatch):
    """Every option plays fair (about 50%, 1 point more on the re-test) unless `fair[0]` says
    otherwise; the screen's place moves the share a little, so no two cards look the same."""
    fair = [lambda layout: 0.5 + abs((screen_at(layout) or (0, 0))[1]) / 1000]

    def play(layout_json, rounds, seed, failing=None):
        layout = Layout.model_validate_json(layout_json)
        share = fair[0](layout) + (0.01 if seed == RETEST_SEED else 0.0)
        return 0, with_share(base, share)

    monkeypatch.setattr(rank_module, "_play", play)
    monkeypatch.setattr(suggestion, "sight_of", fake_sight)
    return fair


def extra_round(cfg, base, script) -> tuple[Any, FakeLuna]:
    fake = FakeLuna(script=script)

    def llm_for(ledger: RunLedger) -> BaseChatModel:
        return fake.model_copy(update={"callbacks": [CostCallback(ledger)]})

    current = {**with_share(base, 0.5).to_dict(), "fair": True, "batches": [], "layout_version": 1}
    out = run_fix_round(
        "run-1",
        EXTRA,
        WHITEBOARD.model_dump(mode="json"),
        WB_CHECK,
        current,
        settings=cfg,
        llm_for=llm_for,
        rounds_per_side=ROUNDS,
        workers=1,
    )
    fix_round_ask(EXTRA, out.found())  # the question's own check
    return out, fake


def test_an_extra_round_keeps_the_cards_that_fix_or_clearly_improve_rule_8(cfg, base, bots):
    out, fake = extra_round(cfg, base, [said(SCREENS)])
    assert len(fake.seen) == 1  # an option met the keep rule on its first play: no call 2
    found = out.found()
    assert found["failing"] == [8] and found["escalation"].startswith("The goal is met.")
    reasons = [o["reason"] for o in found["options"]]
    assert len(reasons) == 2  # the screen 11 m right of X is not kept
    assert reasons[0] == (
        "Fixes suggestion 8 (No extreme sightlines): longest sight line 46.1 m → 39 m, "
        "limit 40 m; far duel across X: 11 m → 1 m of walk in view, limit 2 m."
    )
    assert reasons[1].startswith("Improves rule 8 (No extreme sightlines, suggestion): ")
    assert "46.1 m → 41 m" in reasons[1] and "11 m → 5 m" in reasons[1]
    asked = "\n".join(m.content for m in fake.seen[0][1][1:3])
    assert "Round 5 is an extra round" in asked
    assert "8. No extreme sightlines: The walk from spawn" in asked
    assert "- add_cover" in asked and "- add_wall" in asked and "- move_spawn" not in asked


def test_an_extra_round_with_no_fair_card_says_the_map_stays(cfg, base, bots):
    bots[0] = lambda layout: 0.5 if len(layout.covers) == len(WHITEBOARD.covers) else 0.74
    out, fake = extra_round(cfg, base, [said(SCREENS), said(SCREENS)])
    assert len(fake.seen) == 2  # nothing met the keep rule: call 2 was asked
    found = out.found()
    assert found["options"] == [] and found["problem"] == "no_safe_change"
    assert found["question"] == suggestion.NO_CARD
    assert found["tried"] and {t["code"] for t in found["tried"]} == {"misses_aim"}
    assert found["tried"][0]["reason"].startswith("Tested with the bots: it didn't fix rule 8")


def test_rule_8_numbers_on_the_whiteboard_map():
    assert suggestion.sight_of(WHITEBOARD, WB_RULES) == Sight(46.1, 11.0)


def test_a_borderline_play_is_refused_on_the_retest_only(monkeypatch):
    monkeypatch.setattr(suggestion, "sight_of", lambda layout, rules: Sight(39.0, 1.0))
    aim = Aim(WHITEBOARD, WB_RULES)
    base = with_share(run(WHITEBOARD, rounds=4, seed=0, workers=1), 0.5)
    edge = replace(base.normal, a_win_ci95=(0.44, 0.56))  # the likely range holds 45%
    play = replace(base, rounds=4000, normal=edge, swapped=edge)
    assert aim.judge(WHITEBOARD, WB_RULES, 0, play, retest=False) == "fixed"
    assert aim.judge(WHITEBOARD, WB_RULES, 0, play, retest=True) is None


def test_aim_refuses_a_card_that_breaks_a_passing_suggestion(monkeypatch):
    monkeypatch.setattr(suggestion, "sight_of", lambda layout, rules: Sight(39.0, 1.0))
    aim = Aim(WHITEBOARD, WB_RULES)
    play = with_share(run(WHITEBOARD, rounds=4, seed=0, workers=1), 0.5)
    assert aim.judge(WHITEBOARD, WB_RULES, 0, play, retest=True) == "fixed"
    broken = [replace(r, passed=False) if r.id == 7 else r for r in WB_RULES]  # rule 7 passed
    assert aim.judge(WHITEBOARD, broken, 0, play, retest=True) is None
