"""POST /check runs on its own small pool, and a layout at the caps checks in seconds."""

import asyncio
import math
import random
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent import check_stage
from app.api.checks import CheckPool
from app.api.errors import ApiError
from app.layout import MAX_ALL_COVER_POINTS, MAX_COVERS, MAX_WALLS, Layout
from app.main import create_app
from app.settings import Settings
from tests.test_api_runs import assert_error, sample_layout

WAIT_S = 10  # only a hang reaches it


class Stub:
    """A check that waits on `release` for a layout with walls; one without walls is quick."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.started = threading.Event()
        self.threads: list[str] = []

    def __call__(self, layout: dict[str, Any]) -> dict[str, Any]:
        self.threads.append(threading.current_thread().name)
        if layout["walls"]:
            self.started.set()
            assert self.release.wait(WAIT_S)
        return {"passed": True, "rules": []}


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[Stub]:
    stub = Stub()
    monkeypatch.setattr(check_stage, "check_layout", stub)
    try:
        yield stub
    finally:
        stub.release.set()


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path / "data"))) as client:
        yield client


def light() -> dict[str, Any]:
    return {**sample_layout(), "walls": []}


def post_in_background(client: TestClient, answers: list) -> threading.Thread:
    def post() -> None:
        answers.append(client.post("/check", json={"layout": sample_layout()}))

    thread = threading.Thread(target=post)
    thread.start()
    return thread


def test_a_check_runs_on_the_check_pool(client: TestClient, stub: Stub) -> None:
    assert client.post("/check", json={"layout": light()}).status_code == 200
    assert stub.threads and stub.threads[0].startswith("check")


def test_a_heavy_check_does_not_hold_up_the_next_one(client: TestClient, stub: Stub) -> None:
    heavy: list = []
    thread = post_in_background(client, heavy)
    assert stub.started.wait(WAIT_S)

    assert client.post("/check", json={"layout": light()}).status_code == 200
    assert not heavy  # still working

    stub.release.set()
    thread.join(WAIT_S)
    assert heavy[0].status_code == 200


def test_a_full_pool_answers_busy_at_once(client: TestClient, stub: Stub) -> None:
    client.app.state.checks = CheckPool(workers=1, waiting=0)
    heavy: list = []
    thread = post_in_background(client, heavy)
    assert stub.started.wait(WAIT_S)

    busy = assert_error(client.post("/check", json={"layout": light()}), 503, "busy")
    assert "try again" in busy["message"]

    stub.release.set()
    thread.join(WAIT_S)
    assert heavy[0].status_code == 200
    assert client.post("/check", json={"layout": light()}).status_code == 200


def test_a_place_is_freed_only_when_its_check_ends() -> None:
    release, started = threading.Event(), threading.Event()

    def slow() -> str:
        started.set()
        assert release.wait(WAIT_S)
        return "slow"

    ran: list[str] = []

    def quick(name: str) -> str:
        ran.append(name)
        return name

    async def scenario() -> None:
        pool = CheckPool(workers=1, waiting=1)
        try:
            running = asyncio.create_task(pool.run(slow))
            await asyncio.to_thread(started.wait, WAIT_S)
            waiting = asyncio.create_task(pool.run(quick, "waited"))
            await asyncio.sleep(0)  # both hold a place now
            with pytest.raises(ApiError):
                await pool.run(quick, "refused")

            running.cancel()  # no longer awaited, but the thread can't be stopped: still full
            with pytest.raises(asyncio.CancelledError):
                await running
            with pytest.raises(ApiError):
                await pool.run(quick, "refused")

            release.set()
            assert await asyncio.wait_for(waiting, WAIT_S) == "waited"
            deadline = time.monotonic() + WAIT_S
            while True:  # the slow one's place frees when its thread ends
                try:
                    assert await pool.run(quick, "free") == "free"
                    break
                except ApiError:
                    assert time.monotonic() < deadline
                    await asyncio.sleep(0.01)
            assert ran == ["waited", "free"]
        finally:
            release.set()
            pool.shutdown()

    asyncio.run(scenario())


def at_the_caps(side: float = 250.0) -> dict[str, Any]:
    """Every cap full: 80 m walls crossing at random and small round covers."""
    rnd = random.Random(1)
    walls = []
    for _ in range(MAX_WALLS):
        x, y, turn, length = rnd.uniform(0, side), rnd.uniform(0, side), rnd.uniform(0, 7), 80
        end = [
            min(max(x + length * math.cos(turn), 0), side),
            min(max(y + length * math.sin(turn), 0), side),
        ]
        walls.append({"a": [x, y], "b": end})
    corners = MAX_ALL_COVER_POINTS // MAX_COVERS
    covers = [
        {
            "points": [
                [
                    15 + k % 30 * 7 + 3 * math.cos(t * math.tau / corners),
                    15 + k // 30 * 7 + 3 * math.sin(t * math.tau / corners),
                ]
                for t in range(corners)
            ],
            "height": "full",
        }
        for k in range(MAX_COVERS)
    ]
    markers = {"spawn_a": [3.0, 3.0], "spawn_b": [side - 3, side - 3], "objective": [125.3, 125.7]}
    layout = {
        "version": 1,
        "size_m": [side, side],
        "walls": walls,
        "covers": covers,
        "markers": markers,
    }
    return Layout.model_validate(layout).model_dump(mode="json")


@pytest.mark.serial
@pytest.mark.real_stages
@pytest.mark.parametrize("name", ["crossing walls", "band"])
def test_a_layout_at_the_caps_checks_in_seconds(name: str) -> None:
    from tests.test_bots_big_maps import slowest_at_the_caps

    if name == "band":
        layout = slowest_at_the_caps().model_dump(mode="json")
    else:
        layout = at_the_caps()
    start = time.perf_counter()
    check_stage.check_layout(layout)
    # crossing walls take about 2 s on a laptop, the band about 14.5 s
    assert time.perf_counter() - start < 20


@pytest.mark.real_stages
def test_rule9_on_the_band_cap_map_reads_both_ends() -> None:
    # each end of the band leaves a 1.6 m gap to the outline, a row of one gap per wall; shutting
    # them cuts the far triangle off
    from app.rules.base import run_rule
    from tests.test_bots_big_maps import slowest_at_the_caps

    result = run_rule(9, slowest_at_the_caps())
    assert (result.value, result.location) == (2.0, [(10.0, 1.0), (249.0, 237.1)])
