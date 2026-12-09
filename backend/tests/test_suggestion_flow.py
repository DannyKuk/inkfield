"""The graph's extra rounds for rule 8 once the goal is met: asked, Yes, No, twice at most.

The stub round and canned check and playtest reports; nothing calls a model."""

from pathlib import Path
from typing import Any

import pytest

from app.agent.fix_contract import SKIP
from app.agent.runs import InvalidAnswer, RunStatus
from app.fixes.suggestion import TRY
from app.settings import Settings
from tests.test_pipeline import Calls, start_run, state_of
from tests.test_pipeline_routing import (
    FAIR,
    UNFAIR,
    ask,
    canned,
    edit_and_go_on,
    moved_x,
    passing,
    reply,
)

LONG = "The walk from spawn A to X has a clear line of sight 47.0 m long; keep it under 40 m."


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def sight_fails() -> dict[str, Any]:
    """Every must rule passes; rule 8 (a suggestion) fails on its long line."""
    check = passing()
    i = next(i for i, r in enumerate(check["rules"]) if r["id"] == 8)
    check["rules"][i] = {**check["rules"][i], "passed": False, "explanation": LONG}
    return check


def start(settings: Settings, calls: Calls | None = None) -> Any:
    return start_run(settings, calls, "digital-sketch")  # no open gap: no Openings question


def test_a_met_goal_with_rule_8_failing_asks_before_the_openings(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, sight_fails(), FAIR)
    calls = Calls()
    run = start(settings, calls)
    found = ask(run)
    assert (run.stage, found["kind"], found["extra"]) == ("ask_suggestions", "suggestions", 1)
    assert calls.order == ["read", "check", "playtest", "ask_suggestions"]
    assert [o["rule"] for o in found["open"]] == [8] and found["open"][0]["checks"] == [LONG]
    with pytest.raises(InvalidAnswer):
        reply(settings, run, "stop")


def test_no_builds_the_scene_as_before_and_asks_no_more(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, sight_fails(), FAIR)
    calls = Calls()
    run = reply(settings, start(settings, calls), SKIP, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.order[-3:] == ["ask_suggestions", "openings", "scene"]
    state = state_of(settings, run.id)
    assert state["scene"]["note"] is None  # the goal is met
    assert state["suggestions"] == [{"pass": 0, "extra": 1, "answer": SKIP}]


def test_yes_runs_an_extra_round_of_cover_and_walls(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, sight_fails(), FAIR)
    calls = Calls()
    run = reply(settings, start(settings, calls), TRY, calls)
    found = ask(run)
    assert (found["kind"], found["round"], found["round_kind"]) == ("fix_round", 5, "suggestions")
    assert found["failing"] == [8] and found["escalation"].startswith("The goal is met.")
    assert found["options"] and all(
        o["actions"][0]["action"] == "add_cover" for o in found["options"]
    )
    assert calls.order[-2:] == ["propose_fixes", "approve"]


def test_skipped_extra_rounds_ask_once_more_then_build_the_scene(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, sight_fails(), FAIR)
    calls = Calls()
    run = reply(settings, start(settings, calls), TRY, calls)
    run = reply(settings, run, SKIP, calls)  # extra round 1: skipped
    second = ask(run)
    assert (second["kind"], second["extra"]) == ("suggestions", 2)
    assert second["hint"].endswith("This is the last extra round.")
    run = reply(settings, reply(settings, run, TRY, calls), SKIP, calls)  # extra round 2: skipped
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.nodes["propose_fixes"] == 2  # the question node runs again on each answer
    assert calls.order[-2:] == ["openings", "scene"]
    state = state_of(settings, run.id)
    assert [a["round"] for a in state["approved"]] == [5, 6]
    assert [a["answer"] for a in state["suggestions"]] == [TRY, TRY]
    assert state["round"] == 1  # the normal rounds were never used


def test_an_approved_extra_card_is_played_and_the_question_may_come_again(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, sight_fails(), FAIR)
    calls = Calls()
    run = reply(settings, start(settings, calls), TRY, calls)
    card = ask(run)["options"][0]["id"]
    run = reply(settings, run, card, calls)
    assert calls.order[-5:] == ["approve", "apply", "check", "playtest", "ask_suggestions"]
    assert ask(run)["extra"] == 2  # the canned check still fails rule 8
    state = state_of(settings, run.id)
    assert state["round"] == 1 and state["layout_versions"][-1]["round"] == 5


def test_a_lost_goal_after_an_extra_card_goes_on_with_the_next_normal_round(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    plays: list[int] = []

    def playtest(round_no: int) -> dict[str, Any]:
        plays.append(round_no)
        return FAIR if len(plays) == 1 else UNFAIR  # the extra card's fresh playtest is unfair

    canned(monkeypatch, sight_fails(), FAIR)
    monkeypatch.setattr("app.agent.stubs.playtest", playtest)
    run = reply(settings, start(settings), TRY)
    run = reply(settings, run, ask(run)["options"][0]["id"])
    found = ask(run)
    assert (found["kind"], found["round"], found["failing"]) == ("fix_round", 1, [12])


def test_rule_8_passing_asks_nothing(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    canned(monkeypatch, passing(), FAIR)
    calls = Calls()
    run = start(settings, calls)
    assert (run.status, calls.order) == (
        RunStatus.DONE,
        ["read", "check", "playtest", "openings", "scene"],
    )


def test_a_saved_edit_starts_a_pass_that_asks_again(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, sight_fails(), FAIR)
    run = reply(settings, start(settings), SKIP)  # pass 0: No
    assert run.status is RunStatus.DONE
    edited = moved_x(state_of(settings, run.id)["layout_versions"][0]["layout"])
    run = edit_and_go_on(settings, run.id, edited, 1)
    assert (ask(run)["kind"], ask(run)["extra"]) == ("suggestions", 1)
