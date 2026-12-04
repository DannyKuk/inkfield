"""The fix-round question, its progress events and the answers, as the stub sends them."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent import stubs
from app.agent.fix_contract import (
    ROUND_KINDS,
    FixOption,
    FixProgress,
    FixRoundAsk,
    fix_round_ask,
)
from app.agent.state import MAX_FIX_ROUNDS
from app.fixes.actions import ActionRefused, apply_actions, parse_actions
from app.fixes.validate import check_spots
from app.layout import Layout
from app.main import create_app
from app.settings import Settings
from tests.test_api_events import at_question, read_events, sample_layout
from tests.test_api_runs import assert_error, settle
from tests.test_pipeline import answer as answer_run
from tests.test_pipeline import start_run as start_pipeline
from tests.test_pipeline import with_runner

DOC = (Path(__file__).resolve().parents[2] / "docs" / "api.md").read_text()
FIXTURE = json.loads((stubs.FIXTURES / "pipeline" / "fix-options.json").read_text())
ASKED = [1, 2, 3, 4]  # the rounds a stub run asks, if nobody stops it


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def answer(client: TestClient, run: dict[str, Any], value: str) -> dict[str, Any]:
    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": value}
    response = client.post(f"/runs/{run['id']}/answer", json=body)
    assert response.status_code == 202, response.text
    return settle(client, run["id"])


def start(client: TestClient, layout: dict[str, Any] | None = None) -> dict[str, Any]:
    run_id = client.post("/runs", json={"layout": layout or sample_layout()}).json()["id"]
    return settle(client, run_id)


def flat_layout(width: float, depth: float) -> dict[str, Any]:
    """A bare map of that size: no walls, no cover, the three markers inside."""
    markers = {
        "spawn_a": [width * 0.1, depth * 0.5],
        "spawn_b": [width * 0.9, depth * 0.5],
        "objective": [width * 0.5, depth * 0.5],
    }
    layout = {"version": 1, "size_m": [width, depth], "walls": [], "covers": [], "markers": markers}
    return Layout.model_validate(layout).model_dump(mode="json")


def sent(option: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in option.items() if k not in ("before", "after")}


def test_the_stub_sends_the_fixture_for_every_round_and_sample() -> None:
    assert set(FIXTURE["rounds"]) == {str(n) for n in ASKED}
    digital = stubs.sample_layout("digital-sketch")  # the map the fixture's points are drawn on
    for name in stubs.SAMPLES:
        layout = stubs.sample_layout(name)
        for round_no in ASKED:
            fixture = FIXTURE["rounds"][str(round_no)]
            options = stubs.fix_options(round_no, layout)
            assert [o["id"] for o in options] == [o["id"] for o in fixture["options"]]
            for option, planned in zip(options, fixture["options"], strict=True):
                FixOption.model_validate(option)  # no field missing or extra
                assert option["before"] == layout and option["after"] != layout
                if layout == digital:
                    assert sent(option) == planned


def test_stub_options_fit_any_map_size() -> None:
    for width, depth in ((80.0, 25.0), (50.0, 33.0), (20.0, 20.0), (200.0, 120.0)):
        layout = flat_layout(width, depth)
        for round_no in ASKED:
            options = stubs.fix_options(round_no, layout)
            if (width, depth) != (200.0, 120.0):  # there the full cover is scaled past 6 m
                assert [o["id"] for o in options] == [
                    o["id"] for o in FIXTURE["rounds"][str(round_no)]["options"]
                ]
            for option in options:
                after = Layout.model_validate(option["after"])  # inside the map
                check_spots(Layout.model_validate(layout), after)


def drawn_at(layout: dict[str, Any], marker: str, spot: list[float]) -> list[float]:
    """The fixture's `to` that the stub moves `marker` to `spot` with on this map."""
    fx, fy = (size / frame for size, frame in zip(layout["size_m"], stubs.FRAME, strict=True))
    (x, y), (hx, hy) = layout["markers"][marker], stubs.HOME[marker]
    return [hx + (spot[0] - x) / fx, hy + (spot[1] - y) / fy]


# The walkthrough's round 1 on the paper sample: A past the outline, B on a wall.
WALKTHROUGH = {
    "a_outside": ("a", [10.0, 40.0], "spawn A at (10.0, 40.0) stands on ground called outside"),
    "b_on_wall": ("b", [50.0, 18.7], "spawn B stands on wall 9"),
}


def walkthrough_round(
    monkeypatch: pytest.MonkeyPatch, layout: dict[str, Any], *ids: str, keep: bool = False
) -> None:
    """Round 1 of the fixture offers the walkthrough's moves `ids` on `layout`, then its own
    options if `keep`."""
    template = FIXTURE["rounds"]["1"]["options"][0]
    options = []
    for id_ in ids:
        spawn, spot, _ = WALKTHROUGH[id_]
        move = {
            "action": "move_spawn",
            "spawn": spawn,
            "to": drawn_at(layout, f"spawn_{spawn}", spot),
        }
        options.append({**template, "id": id_, "actions": [move]})
    if keep:
        options += FIXTURE["rounds"]["1"]["options"]
    fixture = {"rounds": {**FIXTURE["rounds"], "1": {"options": options}}}
    real = stubs._fixture
    monkeypatch.setattr(stubs, "_fixture", lambda n: fixture if n == "fix-options" else real(n))


@pytest.mark.parametrize("id_", list(WALKTHROUGH))
def test_a_stub_option_the_spot_checks_refuse_is_left_out(
    monkeypatch: pytest.MonkeyPatch, id_: str
) -> None:
    paper = stubs.sample_layout("paper-sketch")
    walkthrough_round(monkeypatch, paper, id_, keep=True)
    spawn, spot, why = WALKTHROUGH[id_]
    options = stubs.fix_options(1, paper, paper)
    assert [o["id"] for o in options] == ["move_spawn_b", "move_spawn_a"]
    with pytest.raises(ActionRefused, match=re.escape(why)):  # what a real proposal is told
        before = Layout.model_validate(paper)
        move = [{"action": "move_spawn", "spawn": spawn, "to": spot}]
        check_spots(before, apply_actions(before, 1, parse_actions(1, move)), before)


def test_a_stub_round_with_every_option_refused_finds_no_safe_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paper = stubs.sample_layout("paper-sketch")
    walkthrough_round(monkeypatch, paper, *WALKTHROUGH)
    found = stubs.fix_round(1, paper, stubs.check_layout(paper), stubs.playtest(1), asked=paper)
    assert (found["problem"], found["options"]) == ("no_safe_change", [])
    ask = fix_round_ask(1, found)
    assert (ask["question"], ask["retry"]) == ("No safe change found in this round", None)


def test_a_run_asks_no_safe_change_when_the_stub_options_are_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    paper = stubs.sample_layout("paper-sketch")
    walkthrough_round(monkeypatch, paper, *WALKTHROUGH)
    ask = start(client, paper)["question"]
    assert (ask["round"], ask["problem"], ask["options"]) == (1, "no_safe_change", [])


def test_the_sample_options_pass_the_spot_checks_round_after_round() -> None:
    for name in stubs.SAMPLES:
        first = stubs.sample_layout(name)
        layouts = [first]
        for round_no in (1, 2, 3):
            expected = [o["id"] for o in FIXTURE["rounds"][str(round_no)]["options"]]
            reached = []
            for layout in layouts:
                options = stubs.fix_options(round_no, layout, first)
                assert [o["id"] for o in options] == expected, (name, round_no)
                reached += [o["after"] for o in options]
            layouts += reached


def test_a_fixture_option_has_exactly_the_documented_fields() -> None:
    options = [o for r in FIXTURE["rounds"].values() for o in r["options"]]
    assert {k for o in options for k in o} | {"before", "after"} == set(FixOption.model_fields)
    for model in (FixOption, FixRoundAsk, FixProgress):
        for field in model.model_fields:
            assert f"`{field}`" in DOC, f"{model.__name__}.{field} is not in docs/api.md"


def test_a_question_that_does_not_fit_the_contract_is_refused() -> None:
    layout = stubs.sample_layout("paper-sketch")
    found = stubs.fix_round(1, layout, stubs.check_layout(layout), stubs.playtest(1))
    fix_round_ask(1, found)
    fix_round_ask(1, {**found, "options": found["options"][:1]})  # one good card is a round
    for broken, match in [
        ({**found, "options": found["options"] * 2}, "cards come with no problem"),
        ({**found, "options": []}, "cards come with no problem"),
        ({**found, "problem": "failed"}, "cards come with no problem"),
        ({**found, "escalation": ""}, "at least 1"),
        ({**found, "options": [{**found["options"][0], "extra": 1}, found["options"][1]]}, "extra"),
    ]:
        with pytest.raises(ValueError, match=match):
            fix_round_ask(1, broken)
    with pytest.raises(ValueError, match="round 2 is objective"):
        FixRoundAsk(**{**fix_round_ask(1, found), "round": 2})


def test_progress_events_of_a_round_walk_through_the_phases() -> None:
    for round_no in ASKED:
        steps = stubs.fix_steps(round_no, 3)
        for step in steps:
            FixProgress.model_validate(step)
            assert (step["round"], step["rounds"]) == (round_no, MAX_FIX_ROUNDS)
            assert step["round_kind"] == ROUND_KINDS[round_no - 1]
        shown = list(dict.fromkeys(s["phase"] for s in steps))
        assert shown == ["ideas", "testing", "retest"]
        bar = [s["progress"] for s in steps]
        assert bar == sorted(bar) and bar[0] == 0.0 and bar[-1] == 1.0
        assert steps[0]["option"] is None and steps[0]["bot_rounds_done"] is None
        testing = [s for s in steps if s["phase"] == "testing"]
        assert {(s["option"], s["options"]) for s in testing} == {(1, 3), (2, 3), (3, 3)}
        # rounds count the whole phase, all options together
        assert {s["bot_rounds_total"] for s in testing} == {3 * stubs.BOT_ROUNDS}
        done = [s["bot_rounds_done"] for s in testing]
        assert done == sorted(done) and done[0] == 0
        assert testing[-1]["bot_rounds_done"] == testing[-1]["bot_rounds_total"]
    nothing = stubs.fix_steps(3, 0)  # no cards: only the ideas phase, from 0 to 1
    assert [(s["phase"], s["progress"]) for s in nothing] == [("ideas", 0.0), ("ideas", 1.0)]


def test_the_question_and_the_progress_arrive_over_the_api(client: TestClient) -> None:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    events = read_events(client, run_id, at_question)
    fix = [e["data"] for e in events if e["data"].get("stage") == "propose_fixes"]
    progress = [e for e in events if e["event"] == "progress"]
    steps = [p["data"] for p in progress if p["data"]["stage"] == "propose_fixes"]
    assert steps == stubs.fix_steps(1, 2)
    assert [e["event"] for e in events if e["data"].get("stage") == "propose_fixes"][0] == (
        "stage_started"
    )
    assert len(fix) == len(steps) + 2  # started and finished

    ask = {k: v for k, v in events[-1]["data"].items() if k != "interrupt_id"}
    assert FixRoundAsk.model_validate(ask).model_dump(mode="json") == ask
    run = settle(client, run_id)
    assert run["question"] == events[-1]["data"]
    assert (ask["kind"], ask["round"], ask["rounds"], ask["round_kind"]) == (
        "fix_round",
        1,
        4,
        "spawns",
    )
    assert ask["escalation"].startswith("The map misses the goal: rules 3 and 12 still fail.")
    assert "rule 3 still fails (" in ask["escalation_details"]  # the numbers, on demand
    assert "(" not in ask["escalation"]
    assert ask["failing"] == [3, 12]  # 12 is the bots' fairness goal
    assert ask["problem"] is None
    assert (ask["skip"], ask["stop"], ask["retry"]) == ("skip", "stop", None)
    assert run["layout"] == ask["options"][0]["before"]


def test_later_rounds_say_why_the_cheap_rounds_were_not_enough(client: TestClient) -> None:
    run = answer(client, start(client), "skip")
    assert run["question"]["round_kind"] == "objective"
    assert run["question"]["escalation"].startswith("Moving spawns wasn't enough: rule")
    assert "Round 2 may change the objective" in run["question"]["escalation"]


def test_an_option_changes_the_layout_to_its_after(client: TestClient) -> None:
    run = start(client)
    option = run["question"]["options"][1]
    run = answer(client, run, option["id"])
    assert run["layout"] == option["after"]
    assert [v["version"] for v in run["versions"]] == [1, 2]


def test_stop_builds_the_scene_from_the_map_as_it_is(client: TestClient) -> None:
    run = start(client)
    before = run["layout"]
    run = answer(client, run, "stop")
    assert (run["status"], run["stage"], run["question"]) == ("done", "scene", None)
    assert run["layout"] == before and len(run["versions"]) == 1
    assert [s["stage"] for s in run["stages"]].count("playtest") == 1  # no round 2
    assert client.get(f"/runs/{run['id']}/scene").status_code == 200


def test_stop_in_the_second_round_keeps_the_first_fix(client: TestClient) -> None:
    run = start(client)
    run = answer(client, run, run["question"]["options"][0]["id"])
    kept = run["layout"]
    run = answer(client, run, "stop")
    assert (run["status"], run["layout"]) == ("done", kept)


def test_only_the_offered_answers_are_taken(client: TestClient) -> None:
    run = start(client)
    url = f"/runs/{run['id']}/answer"
    for wrong in ("retry", "move_x", ""):  # no retry unless the round failed; X moves in round 2
        body = {"interrupt_id": run["question"]["interrupt_id"], "answer": wrong}
        error = assert_error(client.post(url, json=body), 422, "invalid_answer")
        assert "stop" in error["message"]
    assert settle(client, run["id"])["question"] == run["question"]


def test_a_met_goal_ends_the_rounds_early(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, rules = stubs.playtest, stubs.check_layout
    monkeypatch.setattr("app.agent.stubs.playtest", lambda n: real(5 if n >= 2 else n))
    passing = {**rules({}), "rules": [{**r, "passed": True} for r in rules({})["rules"]]}
    monkeypatch.setattr("app.agent.stubs.check_layout", lambda layout: passing)
    run = start(client)
    run = answer(client, run, run["question"]["options"][0]["id"])
    assert (run["status"], run["stage"], run["question"]) == ("done", "scene", None)
    assert len(run["versions"]) == 2  # round 2 was never asked
    assert [s["stage"] for s in run["stages"]].count("propose_fixes") == 1


def to_round_3(client: TestClient) -> dict[str, Any]:
    return answer(client, answer(client, start(client), "skip"), "skip")


def test_a_round_that_could_not_finish_offers_try_again_or_skip(client: TestClient) -> None:
    run = to_round_3(client)
    ask = run["question"]
    assert (ask["round"], ask["round_kind"]) == (3, "obstacles")
    assert (ask["problem"], ask["options"], ask["retry"]) == ("failed", [], "retry")
    assert ask["question"] == "Sample: this stub round fails on purpose"
    assert ask["escalation"] and ask["failing"] == [3, 12]
    assert len(run["versions"]) == 1  # nothing changed

    run = answer(client, run, "retry")
    assert run["status"] == "waiting"
    assert (run["question"]["round"], run["question"]["problem"]) == (3, None)  # not used up
    assert run["question"]["interrupt_id"] != ask["interrupt_id"]
    assert [o["id"] for o in run["question"]["options"]] == ["add_cover_full", "add_cover_low"]
    assert run["question"]["retry"] is None

    run = answer(client, run, run["question"]["options"][0]["id"])
    assert run["question"]["round"] == 4 and len(run["versions"]) == 2


def test_no_safe_change_has_no_cards_and_is_skipped(client: TestClient) -> None:
    run = answer(client, to_round_3(client), "skip")
    ask = run["question"]
    assert (ask["round"], ask["round_kind"]) == (4, "structure")
    assert (ask["problem"], ask["options"], ask["retry"]) == ("no_safe_change", [], None)
    assert ask["question"] == "No safe change found in this round"
    assert ask["tried_more"] == 2 and len(ask["tried"]) == 5
    assert set(ask["tried"][0]) == {"idea", "code", "reason"}
    assert (ask["skip"], ask["stop"]) == ("skip", "stop")
    body = {"interrupt_id": ask["interrupt_id"], "answer": "retry"}
    assert_error(client.post(f"/runs/{run['id']}/answer", json=body), 422, "invalid_answer")

    run = answer(client, run, "skip")
    assert (run["status"], run["stage"]) == ("done", "scene")  # the rounds are used up
    assert len(run["versions"]) == 1


def test_a_failed_round_can_be_skipped_too(client: TestClient) -> None:
    run = answer(client, to_round_3(client), "skip")
    assert run["question"]["round"] == 4


@pytest.mark.parametrize("size", [(80.0, 25.0), (50.0, 33.0), (20.0, 20.0)])
def test_a_small_map_runs_through_every_round(
    client: TestClient, size: tuple[float, float]
) -> None:
    run = start(client, flat_layout(*size))
    assert run["status"] == "waiting"
    run = answer(client, run, run["question"]["options"][0]["id"])
    run = answer(client, run, run["question"]["options"][0]["id"])
    assert run["status"] == "waiting" and len(run["versions"]) == 3
    run = answer(client, run, "retry")  # round 3 fails once
    run = answer(client, run, run["question"]["options"][0]["id"])
    assert len(run["versions"]) == 4


def test_approve_without_a_fix_round_asks_as_a_failed_round(settings: Settings) -> None:
    """The guard only: `approve` reached with no `fix_round` in the state, not an old pause."""
    run = start_pipeline(settings)

    async def old_checkpoint(runner: Any) -> Any:
        config = {"configurable": {"thread_id": run.id}}
        await runner.graph.aupdate_state(config, {"fix_round": None}, as_node="propose_fixes")
        return await runner.run(run.id, None)

    waiting = with_runner(settings, old_checkpoint)
    ask = waiting.question
    assert (ask["problem"], ask["retry"], ask["options"]) == ("failed", "retry", [])
    again = answer_run(settings, run.id, ask["interrupt_id"], "retry")
    assert again.question["problem"] is None and again.question["round"] == 1


def test_the_error_states_are_in_the_doc() -> None:
    for text in ("no_safe_change", "failed", "retry", "stop", "skip", "ideas", "retest"):
        assert f"`{text}`" in DOC
