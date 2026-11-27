"""The fix-round question, its progress events and the answers, as the stub sends them."""

import json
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
from app.main import create_app
from app.settings import Settings
from tests.test_api_events import at_question, read_events, sample_layout
from tests.test_api_runs import assert_error, settle

DOC = (Path(__file__).resolve().parents[2] / "docs" / "api.md").read_text()
FIXTURE = json.loads((stubs.FIXTURES / "pipeline" / "fix-options.json").read_text())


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


def start(client: TestClient) -> dict[str, Any]:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    return settle(client, run_id)


def problem_round(problem: str) -> Any:
    """A `fix_round` stub whose first try of round 1 has no cards and says why."""
    real = stubs.fix_round
    tries: list[int] = []

    def fix_round(round_no: int, layout: dict[str, Any]) -> dict[str, Any]:
        found = real(round_no, layout)
        tries.append(round_no)
        if round_no == 1 and tries.count(1) == 1:
            return {**found, "options": [], "problem": problem}
        return found

    return fix_round


def test_the_fixture_is_what_the_stub_sends_for_every_round_and_sample() -> None:
    assert set(FIXTURE["rounds"]) == {str(n) for n in range(1, MAX_FIX_ROUNDS + 1)}
    for name in stubs.SAMPLES:
        layout = stubs.sample_layout(name)
        for round_no in range(1, MAX_FIX_ROUNDS + 1):
            options = stubs.fix_options(round_no, layout)
            sent = [{k: v for k, v in o.items() if k not in ("before", "after")} for o in options]
            assert sent == FIXTURE["rounds"][str(round_no)]
            for option in options:
                FixOption.model_validate(option)  # no field missing or extra
                assert option["before"] == layout and option["after"] != layout


def test_a_fixture_option_has_exactly_the_documented_fields() -> None:
    fixture_keys = {k for options in FIXTURE["rounds"].values() for o in options for k in o}
    assert fixture_keys | {"before", "after"} == set(FixOption.model_fields)
    for model in (FixOption, FixRoundAsk, FixProgress):
        for field in model.model_fields:
            assert f"`{field}`" in DOC, f"{model.__name__}.{field} is not in docs/api.md"


def test_a_question_that_does_not_fit_the_contract_is_refused() -> None:
    options = stubs.fix_options(1, stubs.sample_layout("paper-sketch"))
    fix_round_ask(1, options)
    with pytest.raises(ValueError, match="cards come with no problem"):
        fix_round_ask(1, options[:1])
    with pytest.raises(ValueError, match="cards come with no problem"):
        fix_round_ask(1, options, "failed")
    broken = [{**options[0], "extra": 1}, options[1]]
    with pytest.raises(ValueError, match="extra"):
        fix_round_ask(1, broken)


def test_progress_events_of_a_round_walk_through_the_phases() -> None:
    for round_no in range(1, MAX_FIX_ROUNDS + 1):
        steps = stubs.fix_steps(round_no, 3)
        for step in steps:
            FixProgress.model_validate(step)
            assert (step["round"], step["rounds"]) == (round_no, 4)
            assert step["round_kind"] == ROUND_KINDS[round_no - 1]
        assert [s["phase"] for s in steps][0] == "ideas"
        assert [s["phase"] for s in steps][-1] == "retest"
        shown = list(dict.fromkeys(s["phase"] for s in steps))
        assert shown == ["ideas", "testing", "retest"]
        bar = [s["progress"] for s in steps]
        assert bar == sorted(bar) and bar[0] == 0.0 and bar[-1] == 1.0
        assert steps[0]["option"] is None and steps[0]["bot_rounds_done"] is None
        testing = [s for s in steps if s["phase"] == "testing"]
        assert {(s["option"], s["options"]) for s in testing} == {(1, 3), (2, 3), (3, 3)}
        assert all(s["bot_rounds_done"] <= s["bot_rounds_total"] for s in testing)
        assert testing[-1]["bot_rounds_done"] == testing[-1]["bot_rounds_total"]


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
    assert ask["escalation"] is None and ask["problem"] is None
    assert (ask["skip"], ask["stop"], ask["retry"]) == ("skip", "stop", None)
    assert run["layout"] == ask["options"][0]["before"]


def test_later_rounds_say_why_the_cheap_rounds_were_not_enough(client: TestClient) -> None:
    run = answer(client, start(client), "skip")
    assert run["question"]["round_kind"] == "objective"
    assert "rule 3" in run["question"]["escalation"]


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


def test_no_safe_change_has_no_cards_and_is_skipped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.agent.stubs.fix_round", problem_round("no_safe_change"))
    run = start(client)
    ask = run["question"]
    assert (ask["problem"], ask["options"], ask["retry"]) == ("no_safe_change", [], None)
    assert ask["question"] == "No safe change found in this round"
    assert (ask["round"], ask["skip"]) == (1, "skip")
    body = {"interrupt_id": ask["interrupt_id"], "answer": "retry"}
    assert_error(client.post(f"/runs/{run['id']}/answer", json=body), 422, "invalid_answer")

    run = answer(client, run, "skip")
    assert (run["question"]["round"], run["question"]["problem"]) == (2, None)
    assert len(run["versions"]) == 1


def test_a_round_that_could_not_finish_offers_try_again_or_skip(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.agent.stubs.fix_round", problem_round("failed"))
    run = start(client)
    ask = run["question"]
    assert (ask["problem"], ask["options"], ask["retry"]) == ("failed", [], "retry")
    assert ask["question"] == "This round couldn't finish"

    run = answer(client, run, "retry")
    assert run["status"] == "waiting"
    assert (run["question"]["round"], run["question"]["problem"]) == (1, None)  # not used up
    assert run["question"]["interrupt_id"] != ask["interrupt_id"]
    assert len(run["question"]["options"]) == 2


def test_skip_after_a_failed_round_moves_on(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.agent.stubs.fix_round", problem_round("failed"))
    run = answer(client, start(client), "skip")
    assert run["question"]["round"] == 2 and len(run["versions"]) == 1


def test_the_error_states_are_in_the_doc() -> None:
    for text in ("no_safe_change", "failed", "retry", "stop", "skip", "ideas", "retest"):
        assert f"`{text}`" in DOC
