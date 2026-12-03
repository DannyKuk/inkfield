"""GET /runs/{id}/events with the stub graph: event order, ids, reconnect (no model calls).

Reads block until the next event arrives, so nothing here sleeps to wait for the driver.
"""

import asyncio
import json
import signal
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent import plain_errors, stubs
from app.agent.history import EventLog
from app.agent.runs import PipelineRunner
from app.api import events as events_route
from app.api.drivers import RunDrivers
from app.llm.recording import ReplayMiss
from app.main import create_app
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"

Event = dict[str, Any]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def sample_layout() -> dict[str, Any]:
    return json.loads((FIXTURES / "digital-sketch.layout.json").read_text())


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def start_run(client: TestClient) -> str:
    return client.post("/runs", json={"layout": sample_layout()}).json()["id"]


def read_events(
    client: TestClient,
    run_id: str,
    stop: Callable[[Event], bool] | None = None,
    last_event_id: int | None = None,
    on_open: Callable[[], None] | None = None,
) -> list[Event]:
    """Events from the stream, until it ends or `stop` says the last one read is enough."""
    headers = {} if last_event_id is None else {"Last-Event-ID": str(last_event_id)}
    events: list[Event] = []
    current: Event = {}
    with client.stream("GET", f"/runs/{run_id}/events", headers=headers) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        if on_open:
            on_open()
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

    stages = ["check", "playtest", "propose_fixes"]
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


def test_a_run_from_a_layout_is_not_read(client: TestClient) -> None:
    run_id = start_run(client)
    events = read_events(client, run_id, at_question)

    assert all(e["data"].get("stage") != "read" for e in events)
    assert events[0]["event"] == "stage_started" and events[0]["data"]["stage"] == "check"
    run = client.get(f"/runs/{run_id}").json()
    assert [(v["version"], v["stage"], v["note"]) for v in run["versions"]] == [
        (1, "drawn", "Drawn")
    ]
    assert "read" not in [s["stage"] for s in run["stages"]]


def test_events_arrive_while_the_run_is_still_working(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()

    def blocked(layout: dict[str, Any]) -> dict[str, Any]:
        assert gate.wait(timeout=10), "the stream did not deliver stage_started while check ran"
        return {"passed": True, "rules": []}

    monkeypatch.setattr("app.agent.stubs.check_layout", blocked)

    def release_once_check_has_started(event: Event) -> bool:
        if event["event"] == "stage_started" and event["data"]["stage"] == "check":
            gate.set()  # `check` is running now, and this event has already reached us
        return at_question(event)

    events = read_events(client, start_run(client), release_once_check_has_started)
    assert [e["data"]["stage"] for e in events if e["event"] == "stage_started"][:2] == [
        "check",
        "playtest",
    ]
    assert events[-1]["event"] == "question"


def test_reconnect_continues_after_the_last_event_id(client: TestClient) -> None:
    run_id = start_run(client)
    everything = read_events(client, run_id, at_question)
    cut = everything[4]["id"]

    again = read_events(client, run_id, at_question, last_event_id=cut)
    assert again == everything[cut:]  # no event twice, none lost


def test_reconnect_during_a_live_run_misses_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()

    def blocked(layout: dict[str, Any]) -> dict[str, Any]:
        assert gate.wait(timeout=10), "the reconnected stream did not open while check ran"
        return {"passed": True, "rules": []}

    monkeypatch.setattr("app.agent.stubs.check_layout", blocked)
    run_id = start_run(client)
    # The tab closes while `check` runs: its events so far are 1 to 4, the rest is still to come.
    first = read_events(client, run_id, lambda e: e["data"].get("stage") == "check")
    assert [e["event"] for e in first][-1] == "stage_started"

    rest = read_events(
        client, run_id, at_question, last_event_id=first[-1]["id"], on_open=gate.set
    )  # `check` only goes on once this stream is open, so what follows arrives live
    assert rest[0]["id"] == first[-1]["id"] + 1
    assert [e["id"] for e in first + rest] == list(range(1, len(first + rest) + 1))
    assert rest[-1]["event"] == "question"
    assert read_events(client, run_id, at_question) == first + rest


def test_one_connection_follows_a_question_and_its_answer_to_finished(
    client: TestClient,
) -> None:
    run_id = start_run(client)

    def answer_each_question(event: Event) -> bool:
        if at_question(event):
            answer(client, run_id, event)  # same connection stays open meanwhile
        return event["event"] == "finished"

    events = read_events(client, run_id, answer_each_question)
    assert [e["id"] for e in events] == list(range(1, len(events) + 1))
    assert [e["event"] for e in events if e["event"] in ("question", "finished")] == [
        "question",
        "question",
        "question",
        "question",
        "finished",
    ]
    assert events[-1]["data"]["status"] == "done"


def test_a_run_nobody_drives_ends_the_stream_with_a_final_event(client: TestClient) -> None:
    runner = client.app.state.runner
    run_id, _ = runner.create()  # never started: no driver, no events
    assert read_events(client, run_id) == [
        {"event": "finished", "data": {"status": "queued", "cost_usd": 0.0}}
    ]

    runner.history.append(run_id, "stage_finished", {"stage": "read"})  # a crash left this
    events = read_events(client, run_id)
    assert [e["event"] for e in events] == ["stage_finished", "finished"]
    assert "id" not in events[-1]  # not in the log: a client resuming does not skip anything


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
        "question",
        "question",
        "finished",
    ]
    assert seen[-1]["data"]["status"] == "done"
    assert [e["data"]["stage"] for e in seen if e["event"] == "stage_started"][-1] == "scene"

    # A finished run replays in full and the stream ends by itself.
    assert read_events(client, run_id) == seen
    after = read_events(client, run_id, last_event_id=seen[-1]["id"])
    assert [(e["event"], e["data"]["status"]) for e in after] == [("finished", "done")]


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
    assert events[-1]["data"]["message"] == plain_errors.OTHER
    assert "rules crashed" not in json.dumps(events)


def test_a_replay_miss_in_a_fix_round_shows_the_plain_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*args: Any, **kwargs: Any) -> None:
        raise ReplayMiss("ab12", "openai/gpt-6-luna", Path("/Users/someone/recorded"))

    failing = stubs.check_layout({})  # a must rule fails: the fix rounds start
    monkeypatch.setattr("app.agent.stubs.check_layout", lambda layout: failing)
    monkeypatch.setattr("app.agent.fix_stage.run_fix_round", missing)
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", fix_rounds="luna")
    with TestClient(create_app(settings)) as client:
        run_id = start_run(client)
        events = read_events(client, run_id)
        run = client.get(f"/runs/{run_id}").json()

    assert events[-1]["event"] == "error" and events[-1]["data"]["stage"] == "propose_fixes"
    assert events[-1]["data"]["message"] == plain_errors.NOT_RECORDED
    assert run["error"] == plain_errors.NOT_RECORDED
    for text in (json.dumps(events), json.dumps(run)):
        assert "/Users" not in text and "ReplayMiss" not in text and "MODEL_MODE" not in text


def test_a_replay_miss_shows_no_path_or_class_in_the_event_or_the_run(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(layout: dict[str, Any]) -> dict[str, Any]:
        raise ReplayMiss("ab12", "openai/gpt-6-luna", Path("/Users/someone/recorded"))

    monkeypatch.setattr("app.agent.stubs.check_layout", missing)
    run_id = start_run(client)
    events = read_events(client, run_id)
    run = client.get(f"/runs/{run_id}").json()

    assert events[-1]["data"]["message"] == plain_errors.NOT_RECORDED
    assert run["error"] == plain_errors.NOT_RECORDED
    for text in (json.dumps(events), json.dumps(run)):
        assert "/Users" not in text
        assert "ReplayMiss" not in text
        assert "MODEL_MODE" not in text
    assert [e["data"]["stage"] for e in events if e["event"] == "stage_finished"] == []


def test_unknown_run_and_bad_last_event_id(client: TestClient) -> None:
    missing = client.get("/runs/nope/events")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "run_not_found")

    run_id = start_run(client)
    bad = client.get(f"/runs/{run_id}/events", headers={"Last-Event-ID": "abc"})
    assert (bad.status_code, bad.json()["error"]["code"]) == (400, "bad_last_event_id")
    huge = client.get(f"/runs/{run_id}/events", headers={"Last-Event-ID": str(2**63)})
    assert (huge.status_code, huge.json()["error"]["code"]) == (400, "bad_last_event_id")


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


class FakeApp:
    """What the route reads from `request.app.state`, for driving it without HTTP."""

    def __init__(self, runner: PipelineRunner) -> None:
        self.state = SimpleNamespace(
            runner=runner, drivers=RunDrivers(runner), stopping=asyncio.Event()
        )


def open_stream(app: FakeApp, run_id: str) -> Any:
    request = SimpleNamespace(app=app)
    return events_route.run_events(run_id, request, 0)  # type: ignore[arg-type]


def test_watcher_is_removed_when_the_client_disconnects(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            app = FakeApp(runner)
            run_id, graph_input = runner.create(layout=sample_layout())
            app.state.drivers.start(run_id, graph_input)
            stream = open_stream(app, run_id)
            async for event in stream:
                if event.event == "question":
                    break
            assert runner.history._watchers  # the stream is waiting for the answer
            await stream.aclose()  # what the server does when the client goes away
            assert runner.history._watchers == {}
            await app.state.drivers.shutdown()

    asyncio.run(body())


def test_streams_end_at_shutdown(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            app = FakeApp(runner)
            run_id, graph_input = runner.create(layout=sample_layout())
            app.state.drivers.start(run_id, graph_input)
            seen: list[str] = []

            async def follow() -> None:
                async for event in open_stream(app, run_id):
                    seen.append(event.event)
                    if event.event == "question":
                        events_route.stop_streams(app)  # type: ignore[arg-type]

            await asyncio.wait_for(follow(), timeout=10)  # a stuck stream would time out
            assert seen[-1] == "question"
            assert runner.history._watchers == {}
            await app.state.drivers.shutdown()

    asyncio.run(body())


def test_a_cancelled_driver_ends_the_followers_with_the_true_status(settings: Settings) -> None:
    release = threading.Event()

    def blocked(layout: dict[str, Any]) -> dict[str, Any]:
        release.wait(timeout=10)
        return {"passed": True, "rules": []}

    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            app = FakeApp(runner)
            run_id, graph_input = runner.create(layout=sample_layout())
            app.state.drivers.start(run_id, graph_input)
            seen: list[Any] = []

            async def follow() -> None:
                async for event in open_stream(app, run_id):
                    seen.append(event)
                    if (event.event, (event.data or {}).get("stage")) == ("stage_started", "check"):
                        app.state.drivers._tasks[run_id].cancel()  # the server is stopping

            await asyncio.wait_for(follow(), timeout=10)  # a hung follower would time out
            release.set()
            assert seen[-1].event == "finished" and seen[-1].data["status"] == "stalled"
            assert seen[-1].id is None  # not in the log
            last = runner.history.last(run_id)
            assert last and last.event == "stage_started"  # no false terminal event stored
            assert not runner.is_active(run_id)
            await app.state.drivers.shutdown()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.agent.stubs.check_layout", blocked)
        asyncio.run(body())


def test_cancel_right_after_an_answer_keeps_the_open_question_in_the_replay(
    settings: Settings,
) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=sample_layout())
            run = await runner.run(run_id, graph_input)  # waits on the first question
            assert run.question
            command = runner.resume_input(run, run.question["interrupt_id"], "skip")
            stored = runner.history.after(run_id)

            reached, real_truth = asyncio.Event(), runner._truth

            async def stuck(*args: Any, **kwargs: Any) -> Any:
                reached.set()
                await asyncio.Event().wait()  # the shutdown lands before any step commits
                return await real_truth(*args, **kwargs)

            runner._truth = stuck  # type: ignore[method-assign]
            task = asyncio.create_task(runner.run(run_id, command))
            await reached.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            runner._truth = real_truth  # type: ignore[method-assign]

            assert runner.history.after(run_id) == stored  # nothing was added after the question
            assert stored[-1].event == "question"
            assert (await runner.view(run_id)).status.value == "waiting"

            app = FakeApp(runner)  # a new tab replays from 0 and still gets the open question
            replay = [e async for e in _until_question(open_stream(app, run_id))]
            assert replay[-1].event == "question"
            assert replay[-1].data["interrupt_id"] == run.question["interrupt_id"]

    asyncio.run(body())


async def _until_question(stream: Any) -> Any:
    async for event in stream:
        yield event
        if event.event == "question":
            await stream.aclose()
            return


def test_signals_end_the_streams_and_the_earlier_handler_comes_back(settings: Settings) -> None:
    ran: list[int] = []

    def recording(number: int, frame: Any) -> None:
        ran.append(number)

    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            app = FakeApp(runner)
            before = signal.signal(signal.SIGINT, recording)
            try:
                restore = events_route.stop_streams_on_signal(app, asyncio.get_running_loop())  # type: ignore[arg-type]
                assert signal.getsignal(signal.SIGINT) is not recording
                signal.raise_signal(signal.SIGINT)  # handlers run in this (the main) thread
                await asyncio.wait_for(app.state.stopping.wait(), timeout=10)
                assert ran == [signal.SIGINT]  # the earlier handler still ran
                restore()
                assert signal.getsignal(signal.SIGINT) is recording
            finally:
                signal.signal(signal.SIGINT, before)

    asyncio.run(body())
