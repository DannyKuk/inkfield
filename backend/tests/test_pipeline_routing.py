"""The graph's round routing: when rounds start, skip, stop, round 4, failed and no safe change.

The stub round and canned check and playtest reports; nothing calls a model.
"""

from pathlib import Path
from typing import Any

import pytest

from app.agent import stubs
from app.agent.fix_contract import RETRY, SKIP, STOP
from app.agent.runs import InvalidAnswer, RunStatus
from app.settings import Settings
from tests.test_pipeline import Calls, answer, start_run, state_of, with_runner

FAIR = stubs.playtest(5)  # the sample playtest once the rounds are used up: fair
UNFAIR = stubs.playtest(1)
MISSES_A_MUST_RULE = stubs.check_layout({})  # rule 3 fails


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def passing() -> dict[str, Any]:
    rules = [{**r, "passed": True} for r in MISSES_A_MUST_RULE["rules"]]
    return {**MISSES_A_MUST_RULE, "passed": True, "rules": rules}


def canned(
    monkeypatch: pytest.MonkeyPatch, check: dict[str, Any], playtest: dict[str, Any]
) -> None:
    monkeypatch.setattr("app.agent.stubs.check_layout", lambda layout: check)
    monkeypatch.setattr("app.agent.stubs.playtest", lambda round_no: playtest)


def ask(run: Any) -> dict[str, Any]:
    assert run.status is RunStatus.WAITING
    return run.question


def reply(settings: Settings, run: Any, value: str, calls: Calls | None = None) -> Any:
    return answer(settings, run.id, run.question["interrupt_id"], value, calls)


def skip_to(settings: Settings, round_no: int, calls: Calls | None = None) -> Any:
    run = start_run(settings, calls)
    while ask(run)["round"] < round_no:
        run = reply(settings, run, SKIP, calls)
    return run


def scene_of(settings: Settings, run_id: str) -> dict[str, Any]:
    return state_of(settings, run_id)["scene"]


def test_a_fair_playtest_with_a_failing_must_rule_starts_the_rounds(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, MISSES_A_MUST_RULE, FAIR)
    calls = Calls()
    run = start_run(settings, calls)
    assert (run.status, run.stage) == (RunStatus.WAITING, "approve")
    assert calls.order == ["read", "check", "playtest", "propose_fixes", "approve"]
    assert run.question["failing"] == [3]  # the rule, no fairness part


def test_a_failing_suggest_rule_does_not_start_a_round(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    check = passing()
    check["rules"][3] = {**check["rules"][3], "kind": "suggest", "passed": False}
    canned(monkeypatch, check, FAIR)
    run = start_run(settings)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert scene_of(settings, run.id)["note"] is None


def test_the_rounds_start_when_the_bots_find_it_unfair_and_the_rules_pass(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), UNFAIR)
    run = start_run(settings)
    assert ask(run)["failing"] == [12]


def test_a_met_goal_goes_straight_to_the_scene(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    calls = Calls()
    run = start_run(settings, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.order == ["read", "check", "playtest", "scene"]
    assert scene_of(settings, run.id)["note"] is None  # nothing left to say


def test_a_fix_that_meets_the_goal_ends_the_rounds(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, Any]] = []

    def check(layout: dict[str, Any]) -> dict[str, Any]:
        seen.append(layout)  # the first map misses a rule; the fixed one passes
        return MISSES_A_MUST_RULE if len(seen) == 1 else passing()

    monkeypatch.setattr("app.agent.stubs.check_layout", check)
    monkeypatch.setattr("app.agent.stubs.playtest", lambda n: UNFAIR if n == 1 else FAIR)
    calls = Calls()
    run = start_run(settings, calls)
    run = reply(settings, run, "move_spawn_b", calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.nodes["propose_fixes"] == 1  # round 2 was never asked
    assert scene_of(settings, run.id)["layout_version"] == 2
    assert scene_of(settings, run.id)["note"] is None


def test_skip_moves_to_the_next_kind_without_playing_again(settings: Settings) -> None:
    calls = Calls()
    run = start_run(settings, calls)
    kinds = [(ask(run)["round"], ask(run)["round_kind"])]
    for _ in range(3):
        run = reply(settings, run, SKIP, calls)
        kinds.append((ask(run)["round"], ask(run)["round_kind"]))
    assert kinds == [(1, "spawns"), (2, "objective"), (3, "obstacles"), (4, "structure")]
    assert calls.nodes["check"] == calls.nodes["playtest"] == 1  # the map did not change
    assert calls.nodes["propose_fixes"] == 4
    assert state_of(settings, run.id)["layout_versions"][-1]["version"] == 1


def test_skip_after_round_4_builds_the_scene_with_a_note(settings: Settings) -> None:
    calls = Calls()
    run = skip_to(settings, 4, calls)
    assert ask(run)["problem"] == "no_safe_change"
    run = reply(settings, run, SKIP, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.nodes["scene"] == 1 and calls.nodes["propose_fixes"] == 4
    scene = scene_of(settings, run.id)
    assert scene["layout_version"] == 1
    assert scene["note"].startswith("No more rounds: rule 3 still fails")
    assert scene["note"].endswith("The scene is built from this map.")


def test_a_fix_in_round_4_is_checked_then_the_scene_is_built_with_a_note(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = stubs._fixture

    def fixture(name: str) -> Any:
        data = real(name)
        if name == "fix-options":  # a card in round 4, which has none in the sample
            data["rounds"]["4"] = data["rounds"]["1"]
        return data

    monkeypatch.setattr("app.agent.stubs._fixture", fixture)
    calls = Calls()
    run = skip_to(settings, 3, calls)
    run = reply(settings, run, RETRY, calls)  # round 3 failed once
    run = reply(settings, run, SKIP, calls)
    assert ask(run)["round"] == 4 and ask(run)["options"]
    run = reply(settings, run, ask(run)["options"][0]["id"], calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.nodes["playtest"] == 2  # the fix was played again, then no round 5
    scene = scene_of(settings, run.id)
    assert scene["layout_version"] == 2
    assert scene["note"].startswith("No more rounds:")


def test_stop_builds_the_scene_from_the_current_map_with_a_note(settings: Settings) -> None:
    calls = Calls()
    run = start_run(settings, calls)
    run = reply(settings, run, "move_spawn_b", calls)  # round 1 applied
    run = reply(settings, run, STOP, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.nodes["scene"] == 1 and calls.nodes["propose_fixes"] == 2
    scene = scene_of(settings, run.id)
    assert scene["layout_version"] == 2  # the map as it is now, with the fix
    assert scene["note"].startswith("No more rounds: rule 3 still fails")
    assert [v["version"] for v in state_of(settings, run.id)["layout_versions"]] == [1, 2]


def test_stop_in_round_1_builds_the_map_as_read(settings: Settings) -> None:
    run = reply(settings, start_run(settings), STOP)
    assert run.status is RunStatus.DONE
    scene = scene_of(settings, run.id)
    assert scene["layout_version"] == 1 and scene["note"]


def test_a_round_that_could_not_finish_offers_retry_and_skip(settings: Settings) -> None:
    run = skip_to(settings, 3)
    found = ask(run)
    assert (found["problem"], found["options"], found["retry"]) == ("failed", [], RETRY)
    assert found["question"] == "This round couldn't finish"
    with pytest.raises(InvalidAnswer):
        reply(settings, run, "move_spawn_b")  # no card to approve
    assert ask(with_runner(settings, lambda r: r.view(run.id)))["round"] == 3  # still waiting


def test_retry_asks_the_same_round_again(settings: Settings) -> None:
    calls = Calls()
    run = skip_to(settings, 3, calls)
    before = calls.nodes["propose_fixes"]
    run = reply(settings, run, RETRY, calls)  # the stub's round 3 fails once
    assert calls.nodes["propose_fixes"] == before + 1
    found = ask(run)
    assert (found["round"], found["problem"], found["retry"]) == (3, None, None)
    assert len(found["options"]) >= 2
    state = state_of(settings, run.id)
    assert state["round"] == 3 and len(state["layout_versions"]) == 1  # nothing was applied


def test_skip_after_a_failed_round_moves_to_round_4(settings: Settings) -> None:
    run = reply(settings, skip_to(settings, 3), SKIP)
    found = ask(run)
    assert (found["round"], found["round_kind"]) == (4, "structure")


def test_no_safe_change_offers_skip_and_stop_only(settings: Settings) -> None:
    run = skip_to(settings, 4)
    found = ask(run)
    assert (found["problem"], found["options"], found["retry"]) == ("no_safe_change", [], None)
    assert found["question"] == "No safe change found in this round"
    assert (found["skip"], found["stop"]) == (SKIP, STOP)
    for wrong in (RETRY, "move_spawn_b"):
        with pytest.raises(InvalidAnswer):
            reply(settings, run, wrong)
    assert ask(with_runner(settings, lambda r: r.view(run.id)))["round"] == 4
    assert reply(settings, run, SKIP).status is RunStatus.DONE


def test_retry_cannot_be_chosen_again_after_it_worked(settings: Settings) -> None:
    run = reply(settings, skip_to(settings, 3), RETRY)
    with pytest.raises(InvalidAnswer):
        reply(settings, run, RETRY)
