"""POST /runs/{id}/layout: a saved edit in each run state, the races, the stream and the scene.

A test named `test_rowN_...` checks row N of the save's case table.
"""

import asyncio
import sqlite3
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent import read_stage
from app.agent.runs import PipelineRunner, RunConflict, RunStatus
from app.api import events as events_route
from app.api.drivers import RunDrivers
from app.main import create_app
from app.scene.runner import BlenderNotFound
from app.settings import Settings
from tests.test_api_events import FakeApp, read_events
from tests.test_api_runs import assert_error, png_bytes, sample_layout, settle


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def edited(layout: dict[str, Any] | None = None) -> dict[str, Any]:
    """The sample with spawn A moved a metre: a real change."""
    layout = layout or sample_layout()
    x, y = layout["markers"]["spawn_a"]
    return {**layout, "markers": {**layout["markers"], "spawn_a": [x + 1.0, y]}}


def save(client: TestClient, run_id: str, layout: dict[str, Any], base: int) -> Any:
    return client.post(f"/runs/{run_id}/layout", json={"layout": layout, "base_version": base})


def answer(client: TestClient, run_id: str, run: dict[str, Any], value: str) -> dict[str, Any]:
    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": value}
    assert client.post(f"/runs/{run_id}/answer", json=body).status_code == 202
    return settle(client, run_id)


def waiting_run(client: TestClient) -> tuple[str, dict[str, Any]]:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    run = settle(client, run_id)
    assert (run["status"], run["stage"]) == ("waiting", "approve")
    return run_id, run


def done_run(client: TestClient) -> tuple[str, dict[str, Any]]:
    run_id, run = waiting_run(client)
    run = answer(client, run_id, run, "stop")  # the scene is built from version 1
    assert run["status"] == "done"
    return run_id, run


def kinds(run: dict[str, Any]) -> list[tuple[int, str]]:
    return [(v["version"], v["stage"]) for v in run["versions"]]


@pytest.fixture
def gated_playtest(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """While `gate.closed`, the playtest waits for `gate.release`; `gate.playing` says it began."""
    from app.agent import stubs

    gate = SimpleNamespace(
        closed=False, playing=threading.Event(), release=threading.Event(), fail=0
    )

    async def playtest_layout(layout, round_no, on_progress):
        if gate.fail:
            gate.fail -= 1
            raise RuntimeError("the bots fell over")
        if gate.closed:
            gate.playing.set()
            assert await asyncio.to_thread(gate.release.wait, 30)
        return stubs.playtest(round_no)

    monkeypatch.setattr("app.agent.playtest_stage.playtest_layout", playtest_layout)
    return gate


@pytest.fixture
def reader(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Uploads read as `reader.result()`, after `reader.release` if `reader.gated`."""
    reader = SimpleNamespace(
        gated=False, started=threading.Event(), release=threading.Event(), result=None
    )

    async def no_reading(image: Any) -> Any:
        return SimpleNamespace(image=None)

    def read_upload(*args: Any) -> Any:
        reader.started.set()
        if reader.gated:
            assert reader.release.wait(30)
        return reader.result()

    reader.result = lambda: read_stage.ReadResult(None, sample_layout(), {}, 0.0)
    monkeypatch.setattr(read_stage, "read_image", no_reading)
    monkeypatch.setattr(read_stage, "read_upload", read_upload)
    return reader


def upload(client: TestClient) -> str:
    image = ("sketch.png", png_bytes(), "image/png")
    return client.post("/runs", files={"image": image}).json()["id"]


# -- refused: nothing to edit yet (rows 1 to 4) ----------------------------------------------


def test_row1_a_queued_run_has_nothing_to_edit(client: TestClient) -> None:
    run_id, _ = client.app.state.runner.create(layout=sample_layout())  # a row, never started
    error = assert_error(save(client, run_id, sample_layout(), 1), 409, "conflict")
    assert error["message"] == "nothing to edit yet"
    run = client.get(f"/runs/{run_id}").json()
    assert (run["status"], run["versions"]) == ("queued", [])


def test_row2_a_run_still_reading_has_nothing_to_edit(client: TestClient, reader) -> None:
    reader.gated = True
    run_id = upload(client)
    assert_error(save(client, run_id, sample_layout(), 1), 409, "conflict")
    reader.release.set()  # reading goes on
    run = settle(client, run_id)
    assert (run["status"], kinds(run)) == ("waiting", [(1, "read")])


def test_row3_a_read_question_stays_pending(client: TestClient, reader) -> None:
    ask = {"round": 0, "question": "Which?", "options": [{"id": "a", "label": "A"}], "skip": "skip"}
    reader.result = lambda: read_stage.ReadResult({"key": "k", "ask": ask}, None, {}, 0.0)
    run_id = upload(client)
    run = settle(client, run_id)
    assert (run["status"], run["stage"]) == ("waiting", "read_question")
    error = assert_error(save(client, run_id, sample_layout(), 1), 409, "conflict")
    assert error["message"] == "nothing to edit yet"
    after = client.get(f"/runs/{run_id}").json()
    assert after["question"]["interrupt_id"] == run["question"]["interrupt_id"]
    assert after["versions"] == []


def test_row4_a_read_that_failed_has_nothing_to_edit(client: TestClient, reader) -> None:
    def broken() -> Any:
        raise RuntimeError("unreadable")

    reader.result = broken
    run_id = upload(client)
    run = settle(client, run_id)
    assert (run["status"], run["versions"]) == ("failed", [])
    assert_error(save(client, run_id, sample_layout(), 1), 409, "conflict")
    assert client.get(f"/runs/{run_id}").json()["status"] == "failed"


def test_row4_a_read_that_stalled_has_nothing_to_edit(settings: Settings, reader) -> None:
    reader.gated = True

    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(upload=str(settings.data_dir / "sketch.png"))
            task = asyncio.create_task(runner.run(run_id, graph_input))
            assert await asyncio.to_thread(reader.started.wait, 30)
            task.cancel()  # a shutdown while reading
            reader.release.set()  # the read pass ends; the cancel goes on
            with pytest.raises(asyncio.CancelledError):
                await task
            assert (await runner.view(run_id)).status is RunStatus.STALLED
            drivers = RunDrivers(runner)
            with pytest.raises(RunConflict, match="nothing to edit yet"):
                await drivers.save_edit(run_id, sample_layout(), 1)
            assert not drivers.busy(run_id)
            assert (await runner.state(run_id)).get("layout_versions", []) == []

    asyncio.run(body())


# -- refused: running or waiting (rows 5 and 6) ----------------------------------------------


def test_row5_a_running_run_is_refused_and_goes_on(client: TestClient, gated_playtest) -> None:
    gated_playtest.closed = True
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    assert gated_playtest.playing.wait(30)
    error = assert_error(save(client, run_id, edited(), 1), 409, "conflict")
    assert error["message"] == "the run is running"
    gated_playtest.release.set()
    run = settle(client, run_id)
    assert (run["status"], kinds(run)) == ("waiting", [(1, "drawn")])


def test_row5_busy_also_covers_the_moment_after_the_driver_let_go(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=sample_layout())
            await runner.run(run_id, graph_input)
            drivers = RunDrivers(runner)
            # events() has ended (not active) but its driver task has not: busy all the same
            drivers._tasks[run_id] = asyncio.create_task(asyncio.Event().wait())
            with pytest.raises(RunConflict, match="running"):
                await drivers.save_edit(run_id, edited(), 1)
            drivers._tasks[run_id].cancel()
            await drivers.shutdown()
            runner._active.add(run_id)  # a driver in the runner with no task: busy as well
            with pytest.raises(RunConflict, match="running"):
                await drivers.save_edit(run_id, edited(), 1)
            runner._active.discard(run_id)
            assert len((await runner.state(run_id))["layout_versions"]) == 1

    asyncio.run(body())


def test_row6_a_fix_round_question_is_answered_first(client: TestClient) -> None:
    run_id, run = waiting_run(client)
    error = assert_error(save(client, run_id, edited(), 1), 409, "conflict")
    assert error["message"] == "answer the fix-round question first"
    after = client.get(f"/runs/{run_id}").json()
    assert after["question"]["interrupt_id"] == run["question"]["interrupt_id"]
    assert kinds(after) == [(1, "drawn")]


# -- taken: done, failed, stalled (rows 7 to 9, 12) -------------------------------------------


def test_row7_a_done_run_runs_again_from_check(client: TestClient) -> None:
    run_id, before = done_run(client)
    layout = edited()
    response = save(client, run_id, layout, 1)
    assert response.status_code == 202, response.text
    out = response.json()
    assert out["status"] == "running"
    assert kinds(out) == [(1, "drawn"), (2, "edit")]
    assert out["versions"][1] == {
        "version": 2, "stage": "edit", "note": "Edited", "round": None, "option": None,
        "cost": None, "tested": None,
    }  # fmt: skip
    assert out["layout"] == layout

    run = settle(client, run_id)
    assert (run["status"], run["stage"], run["question"]["round"]) == ("waiting", "approve", 1)
    assert all(o["before"] == layout for o in run["question"]["options"])  # cards of the new map
    new = [s["stage"] for s in run["stages"][len(before["stages"]) :]]
    assert new == ["check", "playtest", "propose_fixes", "approve"]  # read does not run again
    assert client.get(f"/runs/{run_id}/check").json()["layout_version"] == 2
    assert client.get(f"/runs/{run_id}/playtest").json()["layout_version"] == 2
    assert client.get(f"/runs/{run_id}/scene").json()["layout_version"] == 1  # until rebuilt


def test_a_layout_of_any_version_is_served_and_an_unknown_one_is_404(client: TestClient) -> None:
    run_id, _ = done_run(client)
    layout = edited()
    assert save(client, run_id, layout, 1).status_code == 202
    settle(client, run_id)
    assert client.get(f"/runs/{run_id}/layout/1").json() == sample_layout()
    assert client.get(f"/runs/{run_id}/layout/2").json() == layout
    assert_error(client.get(f"/runs/{run_id}/layout/3"), 404, "not_found")
    assert_error(client.get("/runs/nope/layout/1"), 404, "run_not_found")


def test_row8_a_failed_run_with_a_layout_restarts_at_check(
    client: TestClient, gated_playtest
) -> None:
    gated_playtest.fail = 1
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    run = settle(client, run_id)
    assert run["status"] == "failed" and run["error"]
    failed_stages = len(run["stages"])

    response = save(client, run_id, sample_layout(), 1)  # unchanged: still taken
    assert response.status_code == 202, response.text
    assert (response.json()["status"], response.json()["error"]) == ("running", None)
    run = settle(client, run_id)
    assert (run["status"], run["error"], kinds(run)) == (
        "waiting",
        None,
        [(1, "drawn"), (2, "edit")],
    )
    new = [s["stage"] for s in run["stages"][failed_stages:]]
    assert new[0] == "check"  # the failed playtest is not retried before it
    names = [e["event"] for e in read_events(client, run_id, lambda e: e["event"] == "question")]
    assert "error" not in names and "edited" in names  # the old pass's end is skipped


def test_row9_a_stalled_run_with_a_layout_drops_its_pending_node(settings: Settings) -> None:
    started = asyncio.Event()

    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=sample_layout())
            task = asyncio.create_task(runner.run(run_id, graph_input))
            await started.wait()  # the playtest is running: a shutdown stops it there
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert (await runner.view(run_id)).status is RunStatus.STALLED
            gate.clear()

            drivers = RunDrivers(runner)
            assert await drivers.save_edit(run_id, sample_layout(), 1) == 2  # unchanged: taken
            await asyncio.gather(*drivers._tasks.values())
            run = await runner.view(run_id)
            assert (run.status, run.stage, run.question["round"]) == (
                RunStatus.WAITING,
                "approve",
                1,
            )
            state = await runner.state(run_id)
            assert [v["stage"] for v in state["layout_versions"]] == ["drawn", "edit"]
            assert state["playtest"]["layout_version"] == 2

    gate = threading.Event()
    gate.set()

    async def playtest_layout(layout, round_no, on_progress):
        from app.agent import stubs

        if gate.is_set():
            started.set()
            await asyncio.Event().wait()
        return stubs.playtest(round_no)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.agent.playtest_stage.playtest_layout", playtest_layout)
        asyncio.run(body())


def test_row12_get_right_after_a_save_says_running(client: TestClient, gated_playtest) -> None:
    run_id, _ = done_run(client)
    gated_playtest.closed = True
    assert save(client, run_id, edited(), 1).status_code == 202
    run = client.get(f"/runs/{run_id}").json()
    assert (run["status"], kinds(run)) == ("running", [(1, "drawn"), (2, "edit")])
    gated_playtest.release.set()
    assert settle(client, run_id)["status"] == "waiting"


# -- the races (rows 10 and 11) --------------------------------------------------------------


def test_row10_two_saves_together_make_one_version(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=sample_layout())
            run = await runner.run(run_id, graph_input)
            await runner.answer(run_id, run.question["interrupt_id"], "stop")
            drivers = RunDrivers(runner)
            outcomes = await asyncio.gather(
                drivers.save_edit(run_id, edited(), 1),
                drivers.save_edit(run_id, edited(edited()), 1),
                return_exceptions=True,
            )
            assert sorted(type(o).__name__ for o in outcomes) == ["RunConflict", "int"]
            assert 2 in outcomes
            await asyncio.gather(*drivers._tasks.values())
            versions = (await runner.state(run_id))["layout_versions"]
            assert [(v["version"], v["stage"]) for v in versions] == [(1, "drawn"), (2, "edit")]
            with pytest.raises(RunConflict, match="answer the fix-round question first"):
                await drivers.save_edit(run_id, edited(edited()), 1)

    asyncio.run(body())


def test_row10_two_saves_over_http_one_202_one_409(client: TestClient) -> None:
    run_id, _ = done_run(client)
    layouts = (edited(), {**edited(), "theme": "desert"})
    with ThreadPoolExecutor(2) as pool:
        sent = [pool.submit(save, client, run_id, layout, 1) for layout in layouts]
        codes = sorted(f.result().status_code for f in sent)
    assert codes == [202, 409]
    assert kinds(settle(client, run_id)) == [(1, "drawn"), (2, "edit")]


def test_row11_a_save_and_an_answer_together(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            drivers = RunDrivers(runner)
            for answer_first in (True, False):
                run_id, graph_input = runner.create(layout=sample_layout())
                run = await runner.run(run_id, graph_input)
                command = runner.resume_input(run, run.question["interrupt_id"], "skip")
                if answer_first:
                    drivers.start(run_id, command)  # the answer claims at once
                    with pytest.raises(RunConflict, match="running"):
                        await drivers.save_edit(run_id, edited(), 1)
                else:
                    with pytest.raises(RunConflict, match="answer the fix-round question"):
                        await drivers.save_edit(run_id, edited(), 1)
                    drivers.start(run_id, command)  # refused before it claimed: the answer goes
                await asyncio.gather(*drivers._tasks.values())
                run = await runner.view(run_id)
                assert (run.status, run.question["round"]) == (RunStatus.WAITING, 2)
                versions = (await runner.state(run_id))["layout_versions"]
                assert [v["stage"] for v in versions] == ["drawn"]

    asyncio.run(body())


def test_row11_over_http_the_answer_wins_either_way(client: TestClient) -> None:
    run_id, run = waiting_run(client)
    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": "skip"}
    with ThreadPoolExecutor(2) as pool:
        saved = pool.submit(save, client, run_id, edited(), 1)
        answered = pool.submit(client.post, f"/runs/{run_id}/answer", json=body)
        assert (saved.result().status_code, answered.result().status_code) == (409, 202)
    run = settle(client, run_id)
    assert (run["question"]["round"], kinds(run)) == (2, [(1, "drawn")])


# -- refused: the body and the map (rows 13 to 16) -------------------------------------------


def test_row13_a_stale_base_version_is_refused(client: TestClient) -> None:
    run_id, _ = done_run(client)
    assert save(client, run_id, edited(), 1).status_code == 202
    answer(client, run_id, settle(client, run_id), "stop")
    error = assert_error(save(client, run_id, edited(edited()), 1), 409, "conflict")
    assert error["message"] == "the map changed since you opened the editor"
    assert_error(save(client, run_id, edited(edited()), 3), 409, "conflict")  # not a version
    assert kinds(client.get(f"/runs/{run_id}").json()) == [(1, "drawn"), (2, "edit")]


def test_row14_a_layout_that_breaks_the_contract(client: TestClient) -> None:
    run_id, _ = done_run(client)
    no_x = sample_layout()
    del no_x["markers"]["objective"]
    assert_error(save(client, run_id, no_x, 1), 422, "validation_error")
    far = edited()
    far["markers"]["spawn_b"] = [9999.0, 1.0]
    assert_error(save(client, run_id, far, 1), 422, "validation_error")
    assert_error(
        client.post(f"/runs/{run_id}/layout", json={"layout": edited()}), 422, "validation_error"
    )
    assert_error(
        client.post(f"/runs/{run_id}/layout", content=b"x", headers={"content-type": "text/plain"}),
        415,
        "unsupported_media_type",
    )
    assert kinds(client.get(f"/runs/{run_id}").json()) == [(1, "drawn")]


def test_row14_a_body_over_a_megabyte(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    run_id, _ = done_run(client)
    monkeypatch.setattr("app.api.runs.MAX_JSON_BYTES", 100)
    assert_error(save(client, run_id, edited(), 1), 413, "too_large")


def test_row15_an_unchanged_map_on_a_done_run(client: TestClient) -> None:
    run_id, _ = done_run(client)
    assert_error(save(client, run_id, sample_layout(), 1), 422, "no_change")
    # an `outside` point nobody answered is dropped on save, so this is the same map too
    stray = {**sample_layout(), "outside": [[1.0, 1.0]]}
    assert_error(save(client, run_id, stray, 1), 422, "no_change")
    assert kinds(client.get(f"/runs/{run_id}").json()) == [(1, "drawn")]


def test_row16_no_such_run(client: TestClient) -> None:
    assert_error(save(client, "nope", edited(), 1), 404, "run_not_found")
    response = client.post(
        "/runs/nope/layout", content=b"x", headers={"content-type": "text/plain"}
    )
    assert_error(response, 404, "run_not_found")  # 404 before the body


# -- the scene (row 17) ------------------------------------------------------------------------


def test_row17_a_failed_new_scene_keeps_the_old_one(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, _ = done_run(client)
    old = client.get(f"/runs/{run_id}/scene").json()
    assert old["layout_version"] == 1
    assert save(client, run_id, edited(), 1).status_code == 202

    async def no_blender(*args: Any, **kwargs: Any) -> None:
        raise BlenderNotFound("no blender here")

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender_async", no_blender)
    run = answer(client, run_id, settle(client, run_id), "stop")
    assert run["status"] == "failed"
    assert client.get(f"/runs/{run_id}/scene").json() == old
    for theme in old["themes"]:
        assert client.get(theme["glb"]).content == b"glTF placeholder"
        assert client.get(theme["preview"]).status_code == 200
    folders = sorted(p.name for p in (settings.run_files_dir / run_id).iterdir())
    assert folders == ["scene-v1"]  # the failed build left nothing


def test_a_new_scene_is_built_beside_the_old_one(client: TestClient, settings: Settings) -> None:
    run_id, _ = done_run(client)
    assert save(client, run_id, edited(), 1).status_code == 202
    run = answer(client, run_id, settle(client, run_id), "stop")
    assert run["status"] == "done"
    assert client.get(f"/runs/{run_id}/scene").json()["layout_version"] == 2
    folders = sorted(p.name for p in (settings.run_files_dir / run_id).iterdir())
    assert folders == ["scene-v1", "scene-v2"]


def test_an_old_scene_without_a_version_is_not_current_after_an_edit(
    client: TestClient,
) -> None:
    run_id, _ = done_run(client)
    runner = client.app.state.runner
    real_state = runner.state

    async def unversioned(run: str) -> dict[str, Any]:  # a scene built before it kept its version
        state = dict(await real_state(run))
        state["scene"] = {k: v for k, v in state["scene"].items() if k != "layout_version"}
        return state

    runner.state = unversioned
    try:
        assert client.get(f"/runs/{run_id}/scene").json()["layout_version"] == 1  # newest
        assert save(client, run_id, edited(), 1).status_code == 202
        settle(client, run_id)
        assert client.get(f"/runs/{run_id}/scene").json()["layout_version"] is None
    finally:
        runner.state = real_state


# -- a save that fails half-way -----------------------------------------------------------------


def test_a_save_that_fails_after_the_checkpoint_write_still_happens(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=sample_layout())
            run = await runner.run(run_id, graph_input)
            await runner.answer(run_id, run.question["interrupt_id"], "stop")
            fails = {"update": 2, "append": 1}
            real_update, real_append = runner.store.update, runner.history.append

            def update(*args: Any, **kwargs: Any) -> None:
                if fails["update"]:
                    fails["update"] -= 1
                    raise sqlite3.OperationalError("database is locked")
                real_update(*args, **kwargs)

            def append(run: str, event: str, data: dict[str, Any]) -> int:
                if event == "edited" and fails["append"]:
                    fails["append"] -= 1
                    raise sqlite3.OperationalError("database is locked")
                return real_append(run, event, data)

            runner.store.update = update  # type: ignore[method-assign]
            runner.history.append = append  # type: ignore[method-assign]
            drivers = RunDrivers(runner)
            assert await drivers.save_edit(run_id, edited(), 1) == 2
            await asyncio.gather(*drivers._tasks.values())
            assert fails == {"update": 0, "append": 0}
            names = [e.event for e in runner.history.after(run_id)]
            assert names.count("edited") == 1
            run = await runner.view(run_id)
            assert (run.status, run.question["round"], run.layout_versions) == (
                RunStatus.WAITING,
                1,
                2,
            )

    asyncio.run(body())


def test_a_cancel_during_the_checkpoint_write_leaves_a_whole_save(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=sample_layout())
            run = await runner.run(run_id, graph_input)
            await runner.answer(run_id, run.question["interrupt_id"], "stop")
            reached, release = asyncio.Event(), asyncio.Event()
            real = runner.graph.aupdate_state

            async def slow_write(*args: Any, **kwargs: Any) -> Any:
                reached.set()
                await release.wait()
                return await real(*args, **kwargs)

            runner.graph.aupdate_state = slow_write  # type: ignore[method-assign]
            drivers = RunDrivers(runner)
            saving = asyncio.create_task(drivers.save_edit(run_id, edited(), 1))
            await reached.wait()
            job = drivers._tasks[run_id]
            job.cancel()  # a shutdown while the checkpoint is being written
            for _ in range(5):
                await asyncio.sleep(0)
            release.set()
            assert await saving == 2  # the save happened, so the route says so
            with pytest.raises(asyncio.CancelledError):
                await job
            runner.graph.aupdate_state = real  # type: ignore[method-assign]
            last = runner.history.last(run_id)
            assert last and (last.event, last.data) == ("edited", {"version": 2})
            run = await runner.view(run_id)
            assert (run.status, run.layout_versions) == (RunStatus.STALLED, 2)
            assert await drivers.save_edit(run_id, edited(), 2) == 3  # a save restarts it
            await asyncio.gather(*drivers._tasks.values())

    asyncio.run(body())


# -- the event stream --------------------------------------------------------------------------


def test_a_stream_from_the_start_follows_the_new_pass_to_its_end(client: TestClient) -> None:
    run_id, _ = done_run(client)
    assert save(client, run_id, edited(), 1).status_code == 202
    answer(client, run_id, settle(client, run_id), "stop")

    events = read_events(client, run_id)  # from the start, as a browser that opens it again
    names = [e["event"] for e in events]
    assert names.count("finished") == 1 and names[-1] == "finished"  # the old one is skipped
    assert names.count("edited") == 1
    edit = names.index("edited")
    assert events[edit]["data"] == {"version": 2}
    after = [e["data"]["stage"] for e in events[edit:] if e["event"] == "stage_started"]
    assert after[0] == "check"
    ids = [e["id"] for e in events]
    assert ids == sorted(ids)  # ids carry on; the skipped one leaves a gap


def test_a_save_while_a_stream_replays_does_not_end_it_on_the_old_end(
    settings: Settings,
) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            app = FakeApp(runner)
            run_id, graph_input = runner.create(layout=sample_layout())
            run = await runner.run(run_id, graph_input)
            await runner.answer(run_id, run.question["interrupt_id"], "stop")
            stream = events_route.run_events(run_id, SimpleNamespace(app=app), 0)  # type: ignore[arg-type]
            seen = [(await anext(stream)).event]  # the replay has begun, the old end ahead
            assert await app.state.drivers.save_edit(run_id, edited(), 1) == 2
            await asyncio.gather(*app.state.drivers._tasks.values())  # the new pass asks, idle
            async for event in stream:
                seen.append(event.event)
                if event.event == "question" and "edited" in seen:
                    break
            await stream.aclose()
            assert "finished" not in seen and "edited" in seen
            await app.state.drivers.shutdown()

    asyncio.run(body())


async def _stream_during_a_held_save(
    runner: PipelineRunner, app: FakeApp, run_id: str, resume_after: int, refused: bool
) -> tuple[list[str], int | BaseException]:
    """A stream resumed at `resume_after` while a save has claimed the run and not yet written;
    the events it sent once the save went on (or was refused), and the save's outcome."""
    reached, release = asyncio.Event(), asyncio.Event()
    real = runner.save_edit

    async def held(*args: Any) -> int:
        reached.set()
        await release.wait()
        if refused:
            raise RunConflict("the map changed since you opened the editor")
        return await real(*args)

    runner.save_edit = held  # type: ignore[method-assign]
    saving = asyncio.create_task(app.state.drivers.save_edit(run_id, edited(), 1))
    await reached.wait()  # claimed, nothing written yet
    seen: list[str] = []

    async def follow() -> None:
        request = SimpleNamespace(app=app)
        async for event in events_route.run_events(run_id, request, resume_after):  # type: ignore[arg-type]
            seen.append(event.event)
            if event.event == "question":
                return

    following = asyncio.create_task(follow())
    for _ in range(20):
        await asyncio.sleep(0)
    assert seen == []  # the old end is held while the save goes on
    release.set()
    await asyncio.wait_for(following, timeout=10)
    runner.save_edit = real  # type: ignore[method-assign]
    outcome = (await asyncio.gather(saving, return_exceptions=True))[0]
    return seen, outcome


def test_a_stream_waits_while_a_save_holds_the_run(settings: Settings) -> None:
    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            app = FakeApp(runner)
            run_id, graph_input = runner.create(layout=sample_layout())
            run = await runner.run(run_id, graph_input)
            await runner.answer(run_id, run.question["interrupt_id"], "stop")
            end = runner.history.last(run_id)
            assert end and end.event == "finished"

            # Refused first, so the run is still done for the second save.
            seen, outcome = await _stream_during_a_held_save(runner, app, run_id, end.id - 1, True)
            assert isinstance(outcome, RunConflict)
            assert seen == ["finished"]  # no new pass: the stream ends on the old end

            seen, outcome = await _stream_during_a_held_save(runner, app, run_id, end.id - 1, False)
            assert outcome == 2
            assert seen[0] == "edited" and seen[-1] == "question"  # the old end was skipped
            await app.state.drivers.shutdown()

    asyncio.run(body())
