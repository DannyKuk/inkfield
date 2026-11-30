"""The code reader runs in a child process: a time limit and a cancel stop a slow reading."""

import asyncio
import logging
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.agent import read_stage
from app.agent.runs import PipelineRunner, RunStatus
from app.layout import MAX_COVER_POINTS, MAX_WALLS
from app.settings import Settings
from tests.test_pipeline_stages import alive_in_group, assert_group_ends

# A stand-in reader that never ends, with a child of its own: the whole group must go.
SLOW = (
    "-c",
    "import subprocess, sys, time;"
    " subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']);"
    " time.sleep(600)",
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def upload(tmp_path: Path) -> Path:
    path = tmp_path / "sketch.png"
    Image.new("RGB", (40, 30), "white").save(path)
    return path


@pytest.fixture
def children(monkeypatch: pytest.MonkeyPatch) -> list[asyncio.subprocess.Process]:
    """The reader children started from now on."""
    started: list[asyncio.subprocess.Process] = []
    start = asyncio.create_subprocess_exec

    async def spy(*args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        started.append(await start(*args, **kwargs))
        return started[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    return started


async def until_group_has(pgid_of: list, size: int) -> None:
    for _ in range(600):  # the stand-in and its own child are up (a loaded machine is slow)
        if pgid_of and len(alive_in_group(pgid_of[0].pid)) >= size:
            return
        await asyncio.sleep(0.05)
    pytest.fail("the stand-in reader did not start")


def test_a_reading_past_the_time_limit_fails_the_run_with_a_reason(
    settings: Settings, upload: Path, children: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(read_stage, "WORKER_ARGS", SLOW)
    monkeypatch.setattr(read_stage, "TIMEOUT_S", 2.0)

    async def go():
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(upload=str(upload))
            with pytest.raises(read_stage.ReadError):
                await runner.run(run_id, graph_input)
            return await runner.view(run_id), runner.stages.list(run_id)

    run, stages = asyncio.run(go())
    assert run.status is RunStatus.FAILED
    assert "took longer than 2 seconds, so it was stopped" in run.error
    assert [(s.stage, s.outcome) for s in stages] == [("read", "failed")]
    assert stages[0].seconds >= 2.0
    assert_group_ends(children[0].pid)


def test_cancelling_a_run_stops_the_reading(
    settings: Settings, upload: Path, children: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(read_stage, "WORKER_ARGS", SLOW)

    async def go():
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(upload=str(upload))
            task = asyncio.create_task(runner.run(run_id, graph_input))
            await until_group_has(children, 2)
            task.cancel()  # what the server's shutdown does to a driver
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 10)
            return await runner.view(run_id)

    run = asyncio.run(go())
    assert children[0].returncode is not None
    assert_group_ends(children[0].pid)
    assert run.status is RunStatus.STALLED  # it can be continued; the read starts again


def test_a_reader_that_crashes_fails_with_a_short_reason(
    settings: Settings,
    upload: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    crash = ("-c", "import sys; sys.exit('reader blew up in /Users/someone/project')")
    monkeypatch.setattr(read_stage, "WORKER_ARGS", crash)

    async def go():
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(upload=str(upload))
            with pytest.raises(read_stage.ReadError):
                await runner.run(run_id, graph_input)
            return await runner.view(run_id)

    with caplog.at_level(logging.WARNING, logger="app.agent.read_stage"):
        run = asyncio.run(go())
    assert run.error.endswith("the reader stopped with code 1.")
    assert "/Users/someone" not in run.error
    assert "/Users/someone/project" in caplog.text  # the stderr tail is kept server-side


def test_the_child_reads_what_the_reader_reads_in_process(upload: Path) -> None:
    from app.reader import load_image, read_sketch

    reading = asyncio.run(read_stage.read_image(upload))
    here = read_sketch(load_image(upload))
    assert (reading.size_m, reading.walls, reading.covers) == (here.size_m, here.walls, here.covers)


def test_a_picture_that_makes_too_big_a_map_is_refused_with_a_reason(tmp_path: Path) -> None:
    tall = tmp_path / "tall.png"
    Image.new("RGB", (400, 1500), "white").save(tall)  # 80 m wide, 300 m deep
    with pytest.raises(read_stage.ReadError, match="too long and narrow"):
        asyncio.run(read_stage.read_image(tall))


# The real reader on the blank upload, then one wall more than a map may have.
TOO_MANY_WALLS = (
    "-c",
    "import pickle, sys; from app.layout import MAX_WALLS, Wall;"
    " from app.reader import load_image, read_sketch;"
    " r = read_sketch(load_image(sys.argv[1]));"
    " r.walls += [Wall(a=(1.0, 1.0), b=(2.0, 2.0))] * (MAX_WALLS + 1);"
    " sys.stdout.buffer.write(pickle.dumps(r))",
)


def test_a_reading_over_a_cap_fails_the_run_with_what_to_do(
    settings: Settings, upload: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(read_stage, "WORKER_ARGS", TOO_MANY_WALLS)

    async def go():
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(upload=str(upload))
            with pytest.raises(read_stage.ReadError):
                await runner.run(run_id, graph_input)
            return await runner.view(run_id)

    run = asyncio.run(go())
    assert run.status is RunStatus.FAILED
    assert run.error.endswith(
        f"The sketch has too much in it to check: {MAX_WALLS + 1} walls, and a map can have at"
        f" most {MAX_WALLS}. Draw fewer or straighter lines (a wavy line is read as many short"
        " walls) and try again."
    )


# A traced shape with one corner more than a cover may have, built the way the reader builds it.
TOO_MANY_CORNERS = (
    "-c",
    "import pickle, sys, numpy as np; from app.layout import MAX_COVER_POINTS;"
    " from app.reader.parts import Shape; from app.reader.sketch import PixelReading, to_metres;"
    " ring = [(10 + i % 8, 10 + i // 8) for i in range(MAX_COVER_POINTS + 1)];"
    " p = PixelReading(size_px=(40, 30), ink=np.zeros((30, 40), bool));"
    " p.covers.append(Shape(points=ring, height='low', outline=np.zeros((1, 1, 2))));"
    " sys.stdout.buffer.write(pickle.dumps(to_metres(p)))",
)


def test_a_shape_over_the_corner_cap_fails_the_run_with_the_plain_message(
    settings: Settings, upload: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(read_stage, "WORKER_ARGS", TOO_MANY_CORNERS)

    async def go():
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(upload=str(upload))
            with pytest.raises(read_stage.ReadError):
                await runner.run(run_id, graph_input)
            return await runner.view(run_id)

    run = asyncio.run(go())
    assert run.status is RunStatus.FAILED
    assert "code 1" not in run.error
    assert run.error.endswith(
        f"The sketch has too much in it to check: {MAX_COVER_POINTS + 1} corners on one cover,"
        f" and a map can have at most {MAX_COVER_POINTS}. Draw fewer or straighter lines (a wavy"
        " line is read as many short walls) and try again."
    )
