"""GET /runs/{id}/events with the stub graph: event order, ids, reconnect (no model calls).

Reads block until the next event arrives, so nothing here sleeps to wait for the driver.
"""

import asyncio
import json
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.history import EventLog
from app.main import create_app
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"

Event = dict[str, Any]


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    with TestClient(create_app(settings)) as client:
        yield client


def start_run(client: TestClient) -> str:
    layout = json.loads((FIXTURES / "digital-sketch.layout.json").read_text())
    return client.post("/runs", json={"layout": layout}).json()["id"]


def read_events(
    client: TestClient,
    run_id: str,
    stop: Callable[[Event], bool] | None = None,
    last_event_id: int | None = None,
) -> list[Event]:
    """Events from the stream, until it ends or `stop` says the last one read is enough."""
    headers = {} if last_event_id is None else {"Last-Event-ID": str(last_event_id)}
    events: list[Event] = []
    current: Event = {}
    with client.stream("GET", f"/runs/{run_id}/events", headers=headers) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line == "":
                if current:
                    events.append(current)
                    if stop and stop(current):
                        break
                current = {}
            elif not line.startswith(":"):  # comments are keep-alives
                field, _, value = line.partition(": ")
                current[field] = int(value) if field == "id" else value
                if field == "data":
                    current["data"] = json.loads(value)
    return events


def at_question(event: Event) -> bool:
    return event["event"] == "question"


def answer(client: TestClient, run_id: str, question: Event) -> None:
    body = {"interrupt_id": question["data"]["interrupt_id"], "answer": "skip"}
    assert client.post(f"/runs/{run_id}/answer", json=body).status_code == 202


def test_first_stretch_runs_every_stage_in_order_up_to_the_question(client: TestClient) -> None:
    run_id = start_run(client)
    events = read_events(client, run_id, at_question)

    assert [e["id"] for e in events] == list(range(1, len(events) + 1))
    names = [e["event"] for e in events]
    assert names[-1] == "question"
    assert set(names) == {"stage_started", "progress", "stage_finished", "question"}

    stages = ["read", "check", "playtest", "propose_fixes"]
    by_stage = {s: [e["event"] for e in events if e["data"].get("stage") == s] for s in stages}
    for stage in stages:  # started, then progress, then finished
        assert by_stage[stage][0] == "stage_started"
        assert by_stage[stage][-1] == "stage_finished"
        assert set(by_stage[stage][1:-1]) == {"progress"}
    started = [e["data"]["stage"] for e in events if e["event"] == "stage_started"]
    assert started == [*stages, "approve"]  # approve has started and is open: no finish yet

    playtest = [e for e in events if e["event"] == "progress" and e["data"]["stage"] == "playtest"]
    progress = [e["data"]["progress"] for e in playtest]
    assert progress == sorted(progress) and progress[-1] == 1.0
    question = events[-1]["data"]
    assert question["round"] == 1 and question["interrupt_id"] and question["options"]


def test_events_arrive_while_the_run_is_still_working(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()

    def blocked(layout: dict[str, Any]) -> dict[str, Any]:
        assert gate.wait(timeout=10), "the stream did not deliver stage_started while check ran"
        return {"checks": []}

    monkeypatch.setattr("app.agent.stubs.check_layout", blocked)

    def release_once_check_has_started(event: Event) -> bool:
        if event["event"] == "stage_started" and event["data"]["stage"] == "check":
            gate.set()  # `check` is running now, and this event has already reached us
        return at_question(event)

    events = read_events(client, start_run(client), release_once_check_has_started)
    assert [e["data"]["stage"] for e in events if e["event"] == "stage_started"][:2] == [
        "read",
        "check",
    ]
    assert events[-1]["event"] == "question"


def test_reconnect_continues_after_the_last_event_id(client: TestClient) -> None:
    run_id = start_run(client)
    everything = read_events(client, run_id, at_question)
    cut = everything[4]["id"]

    again = read_events(client, run_id, at_question, last_event_id=cut)
    assert again == everything[cut:]  # no event twice, none lost


def test_reconnect_during_a_live_run_misses_nothing(client: TestClient) -> None:
    run_id = start_run(client)
    first = read_events(client, run_id, lambda e: e["id"] == 3)  # the tab closes after 3 events
    assert [e["id"] for e in first] == [1, 2, 3]

    rest = read_events(client, run_id, at_question, last_event_id=3)
    assert rest[0]["id"] == 4
    assert [e["id"] for e in first + rest] == list(range(1, len(first + rest) + 1))
    assert rest[-1]["event"] == "question"


def test_stream_follows_the_answers_and_ends_after_finished(client: TestClient) -> None:
    run_id = start_run(client)
    seen: list[Event] = []
    while True:
        batch = read_events(
            client, run_id, at_question, last_event_id=seen[-1]["id"] if seen else None
        )
        seen += batch
        if seen[-1]["event"] != "question":
            break
        answer(client, run_id, seen[-1])

    assert [e["id"] for e in seen] == list(range(1, len(seen) + 1))
    assert [e["event"] for e in seen if e["event"] in ("question", "finished")] == [
        "question",
        "question",
        "finished",
    ]
    assert seen[-1]["data"]["status"] == "done"
    assert [e["data"]["stage"] for e in seen if e["event"] == "stage_started"][-1] == "scene"

    # A finished run replays in full and the stream ends by itself.
    assert read_events(client, run_id) == seen
    assert read_events(client, run_id, last_event_id=seen[-1]["id"]) == []


def test_error_event_when_a_node_raises(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(layout: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("rules crashed")

    monkeypatch.setattr("app.agent.stubs.check_layout", broken)
    run_id = start_run(client)
    events = read_events(client, run_id)  # ends by itself after the error

    assert events[-1]["event"] == "error"
    assert events[-1]["data"]["stage"] == "check"
    assert "RuntimeError" in events[-1]["data"]["message"]
    assert [e["data"]["stage"] for e in events if e["event"] == "stage_finished"] == ["read"]


def test_unknown_run_and_bad_last_event_id(client: TestClient) -> None:
    missing = client.get("/runs/nope/events")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "run_not_found")

    run_id = start_run(client)
    bad = client.get(f"/runs/{run_id}/events", headers={"Last-Event-ID": "abc"})
    assert (bad.status_code, bad.json()["error"]["code"]) == (400, "bad_last_event_id")


def test_event_log_ids_are_per_run_and_survive_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    log = EventLog(path)
    assert [log.append("a", "progress", {"n": n}) for n in range(3)] == [1, 2, 3]
    assert log.append("b", "progress", {}) == 1

    reopened = EventLog(path)
    assert [e.id for e in reopened.after("a", 1)] == [2, 3]
    assert reopened.last("a").data == {"n": 2}
    assert reopened.last("missing") is None


def test_watcher_wakes_on_append_and_is_removed(tmp_path: Path) -> None:
    log = EventLog(tmp_path / "runs.sqlite")

    async def body() -> None:
        with log.watch("a") as woken:
            assert not woken.is_set()
            log.append("a", "progress", {})
            await asyncio.wait_for(woken.wait(), timeout=5)
        assert log._watchers == {}

    asyncio.run(body())
