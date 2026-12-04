"""The graph's round routing: when rounds start, skip, stop, round 4, failed and no safe change.

The stub round and canned check and playtest reports; nothing calls a model.
"""

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.agent import stubs
from app.agent.fix_contract import RETRY, SKIP, STOP
from app.agent.runs import InvalidAnswer, RunStatus
from app.fixes.fences import ALL_ID
from app.layout import Layout
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import map_area, open_gaps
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


def past_openings(settings: Settings, run: Any, calls: Calls | None = None) -> Any:
    """Keeps the openings open: after the rounds the paper sample's gap gets a fence card."""
    while run.status is RunStatus.WAITING and run.question["kind"] == "openings":
        run = reply(settings, run, SKIP, calls)
    return run


def single(question: dict[str, Any]) -> dict[str, Any]:
    """The first one-fence card, past the card that fences every opening at once."""
    return next(o for o in question["options"] if o["id"] != ALL_ID)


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
    run = past_openings(settings, start_run(settings))
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert scene_of(settings, run.id)["note"] is None


def test_the_rounds_start_when_the_bots_find_it_unfair_and_the_rules_pass(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), UNFAIR)
    run = start_run(settings)
    assert ask(run)["failing"] == [12]


def test_a_met_goal_goes_through_the_openings_step_to_the_scene(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    calls = Calls()
    run = start_run(settings, calls, "digital-sketch")
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.order == ["read", "check", "playtest", "openings", "scene"]  # no open gap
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
    run = past_openings(settings, reply(settings, run, "move_spawn_b", calls), calls)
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
    run = past_openings(settings, reply(settings, run, SKIP, calls), calls)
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
            wall = {"action": "add_wall", "a": [36.0, 26.0], "b": [40.0, 26.0]}
            option = {**data["rounds"]["1"]["options"][0], "id": "add_wall", "actions": [wall]}
            data["rounds"]["4"] = {"options": [option]}
        return data

    monkeypatch.setattr("app.agent.stubs._fixture", fixture)
    calls = Calls()
    run = skip_to(settings, 3, calls)
    run = reply(settings, run, RETRY, calls)  # round 3 failed once
    run = reply(settings, run, SKIP, calls)
    assert ask(run)["round"] == 4 and ask(run)["options"]
    run = reply(settings, run, ask(run)["options"][0]["id"], calls)
    run = past_openings(settings, run, calls)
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
    assert found["question"] == "Sample: this stub round fails on purpose"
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
    assert past_openings(settings, reply(settings, run, SKIP)).status is RunStatus.DONE


def test_retry_cannot_be_chosen_again_after_it_worked(settings: Settings) -> None:
    run = reply(settings, skip_to(settings, 3), RETRY)
    with pytest.raises(InvalidAnswer):
        reply(settings, run, RETRY)


def test_an_approved_fence_makes_a_new_version_and_the_rules_and_bots_run_again(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    calls = Calls()
    run = start_run(settings, calls)  # the goal is met: no fix round, the paper sample's gap
    found = ask(run)
    assert (found["kind"], found["stop"], found["retry"]) == ("openings", None, None)
    every, card, border = found["options"]  # both at once, the gap, the open top-left edge
    assert (every["id"], every["label"], every["cost"]) == ("fence_all", "Fence all openings", 6.0)
    assert card["label"].startswith("Add a low fence across the 2.9 m opening")
    assert border["label"].startswith("Add a 15.1 m low fence along the open edge")
    run = reply(settings, run, card["id"], calls)
    assert [o["label"] for o in ask(run)["options"]] == [border["label"]]  # the edge is left
    run = reply(settings, run, SKIP, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.order == [
        *("read", "check", "playtest", "openings", "approve_fence"),
        "approve_fence",  # it asks again on resume, and takes the answer
        *("apply_fence", "check", "playtest", "openings", "approve_fence"),
        *("approve_fence", "scene"),
    ]
    state = state_of(settings, run.id)
    first, fenced = state["layout_versions"]
    assert fenced == {
        "version": 2,
        "stage": "apply_fence",
        "note": card["label"],
        "layout": card["after"],
        "option": "fence_1",
        "cost": 3.0,
        "tested": _tested(card),
    }
    assert fenced["layout"]["covers"] == [*first["layout"]["covers"], card["after"]["covers"][-1]]
    assert [state[s]["layout_version"] for s in ("check", "playtest", "scene")] == [2, 2, 2]


def _tested(card: dict) -> dict:
    """The approved card's shares, as its version keeps them."""
    return {
        "normal": card["normal"]["a_win_rate"],
        "swapped": card["swapped"]["a_win_rate"],
        "spawn_a_win_rate": card["spawn_a_win_rate"],
    }


def test_fencing_all_openings_makes_one_version_and_ends_the_step(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    calls = Calls()
    run = start_run(settings, calls)
    every = ask(run)["options"][0]
    assert every["id"] == ALL_ID and len(every["actions"]) == 2  # the gap and the open edge
    run = reply(settings, run, ALL_ID, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.order[-6:] == [
        *("approve_fence", "approve_fence", "apply_fence", "check", "playtest", "scene")
    ]
    state = state_of(settings, run.id)
    assert state["layout_versions"][1:] == [
        {
            "version": 2,
            "stage": "apply_fence",
            "note": "Fence all openings",
            "layout": every["after"],
            "option": ALL_ID,
            "cost": 6.0,
            "tested": _tested(every),
        }
    ]
    assert [state[s]["layout_version"] for s in ("check", "playtest", "scene")] == [2, 2, 2]


def test_keeping_the_opening_open_changes_nothing(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    calls = Calls()
    run = reply(settings, start_run(settings, calls), SKIP, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.order[-2:] == ["approve_fence", "scene"] and calls.nodes["check"] == 1
    assert [v["version"] for v in state_of(settings, run.id)["layout_versions"]] == [1]
    assert scene_of(settings, run.id)["layout_version"] == 1


def test_a_fence_answer_must_be_a_card_or_skip(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    run = start_run(settings)
    for wrong in (STOP, RETRY, "option_1"):
        with pytest.raises(InvalidAnswer):
            reply(settings, run, wrong)


def test_no_openings_step_after_stop(settings: Settings) -> None:
    calls = Calls()
    run = reply(settings, start_run(settings, calls), STOP, calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert "openings" not in calls.nodes


def test_the_scene_after_a_fence_is_dressed_for_the_fenced_version(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    dressed: list[tuple[int, int]] = []

    def dress_scene(run_id, layout, settings, layout_version):
        dressed.append((layout_version, len(layout["covers"])))

    monkeypatch.setattr("app.agent.scene_stage.dress_scene", dress_scene)
    run = start_run(settings)
    covers = len(run.question["options"][0]["before"]["covers"])
    run = reply(settings, reply(settings, run, single(run.question)["id"]), SKIP)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert dressed == [(2, covers + 1)]  # the memo's key is the fenced map's version


def moved_x(layout: dict[str, Any]) -> dict[str, Any]:
    """The map with X 0.3 m left: an edit that keeps the outline and the fence."""
    x, y = layout["markers"]["objective"]
    return {**layout, "markers": {**layout["markers"], "objective": [x - 0.3, y]}}


def edit_and_go_on(settings: Settings, run_id: str, layout: dict[str, Any], base: int, calls=None):
    async def body(runner):
        await runner.save_edit(run_id, layout, base)
        return await runner.run(run_id, None)

    return with_runner(settings, body, calls)


def test_an_openings_step_after_an_edit_offers_the_fence_of_the_new_pass(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    run = reply(settings, start_run(settings), SKIP)  # pass 0: the opening kept open
    assert run.status is RunStatus.DONE
    edited = moved_x(state_of(settings, run.id)["layout_versions"][0]["layout"])
    calls = Calls()
    run = edit_and_go_on(settings, run.id, edited, 1, calls)
    assert calls.order == ["check", "playtest", "openings", "approve_fence"]
    found = ask(run)
    assert found["kind"] == "openings" and found["options"][0]["before"] == edited
    run = reply(settings, reply(settings, run, single(found)["id"]), SKIP)
    stages = [v["stage"] for v in state_of(settings, run.id)["layout_versions"]]
    assert (run.status, stages) == (RunStatus.DONE, ["read", "edit", "apply_fence"])
    assert scene_of(settings, run.id)["layout_version"] == 3


def test_an_edit_after_fencing_all_openings_starts_a_pass_that_offers_them_again(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    run = reply(settings, start_run(settings), ALL_ID)  # version 2: both fences, then the scene
    assert run.status is RunStatus.DONE
    kept = moved_x(state_of(settings, run.id)["layout_versions"][-1]["layout"])
    calls = Calls()
    run = edit_and_go_on(settings, run.id, kept, 2, calls)  # the fences stay: nothing to offer
    assert (run.status, calls.order) == (RunStatus.DONE, ["check", "playtest", "openings", "scene"])
    unfenced = moved_x(state_of(settings, run.id)["layout_versions"][0]["layout"])
    calls = Calls()
    run = edit_and_go_on(settings, run.id, unfenced, 3, calls)  # the fences taken out
    assert calls.order == ["check", "playtest", "openings", "approve_fence"]
    assert [o["id"] for o in ask(run)["options"]] == [ALL_ID, "fence_1", "fence_2"]
    assert ask(run)["options"][0]["before"]["markers"] == unfenced["markers"]


def test_an_edit_after_an_approved_fence_keeps_it_and_offers_nothing_more(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    run = start_run(settings)
    run = reply(settings, run, single(run.question)["id"])  # version 2: the gap's fence
    run = reply(settings, run, single(run.question)["id"])  # version 3: the edge's
    assert run.status is RunStatus.DONE
    edited = moved_x(state_of(settings, run.id)["layout_versions"][-1]["layout"])
    calls = Calls()
    run = edit_and_go_on(settings, run.id, edited, 3, calls)
    assert (run.status, calls.order) == (RunStatus.DONE, ["check", "playtest", "openings", "scene"])
    assert scene_of(settings, run.id)["layout_version"] == 4


def test_an_edit_that_takes_the_approved_fence_out_keeps_the_ground_behind_off_the_map(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    canned(monkeypatch, passing(), FAIR)
    run = start_run(settings)
    card = single(run.question)
    run = reply(settings, run, card["id"])  # version 2: the gap's fence
    run = reply(settings, run, single(run.question)["id"])  # version 3: the edge's
    first, _, fenced = [v["layout"] for v in state_of(settings, run.id)["layout_versions"]]
    gap_fence = card["after"]["covers"][-1]
    unfenced = {**fenced, "covers": [c for c in fenced["covers"] if c != gap_fence]}
    assert len(unfenced["covers"]) == len(fenced["covers"]) - 1  # the edge's fence stays
    run = edit_and_go_on(settings, run.id, unfenced, 3)
    assert [o["label"] for o in run.question["options"]] == [card["label"]]  # offered again
    edited = Layout.model_validate(state_of(settings, run.id)["layout_versions"][-1]["layout"])
    assert edited.outside == Layout.model_validate(first).outside
    grid, max_gap = Grid.from_layout(edited), load_config()["map_area"]["max_gap_m"]
    on_map = map_area(edited, grid)
    assert (on_map == map_area(Layout.model_validate(first), grid)).all()
    closing = (card["actions"][0]["a"], card["actions"][0]["b"])  # where the barrier stands
    assert any(np.allclose(gap, closing) for gap in open_gaps(edited, grid, ~on_map, max_gap))


def test_an_edit_runs_the_rounds_of_its_own_pass_before_the_openings_step(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def check(layout: dict[str, Any]) -> dict[str, Any]:  # the edited map misses rule 3
        return MISSES_A_MUST_RULE if layout["markers"]["objective"][0] == 44.0 else passing()

    monkeypatch.setattr("app.agent.stubs.check_layout", check)
    monkeypatch.setattr("app.agent.stubs.playtest", lambda n: FAIR)
    run = reply(settings, start_run(settings), SKIP)  # pass 0: goal met, opening kept open
    assert run.status is RunStatus.DONE
    edited = moved_x(state_of(settings, run.id)["layout_versions"][0]["layout"])
    assert edited["markers"]["objective"][0] == 44.0
    run = edit_and_go_on(settings, run.id, edited, 1)
    assert (ask(run)["kind"], ask(run)["round"]) == ("fix_round", 1)  # not the old pass's step
