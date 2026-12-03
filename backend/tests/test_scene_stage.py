"""The pipeline's scene stage: theme choice, files stored with the run, events, failures.

Blender is replaced by the `fake_blender` fixture except in the one `blender`-marked test.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.agent import plain_errors
from app.agent.history import StoredEvent
from app.agent.runs import PipelineRunner, Run, RunStatus
from app.agent.scene_stage import SceneBuildError
from app.layout import Layout
from app.llm.cost import CallStore
from app.main import create_app
from app.scene.build import scene_spec
from app.scene.dressing import Dressing
from app.scene.runner import BlenderFailed, BlenderNotFound, find_blender
from app.scene.themes import THEMES
from app.scene.top_up import MIN_PROPS
from app.settings import Settings
from tests.replay import replay_settings

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def layout_with(theme: str | None) -> dict[str, Any]:
    layout = json.loads((FIXTURES / "digital-sketch.layout.json").read_text())
    return {**layout, "theme": theme}


def run_to_the_end(
    settings: Settings, layout: dict[str, Any]
) -> tuple[Run, list[StoredEvent], dict[str, Any]]:
    """Starts a run, skips every fix question, returns the run, its events and its state."""

    async def go() -> tuple[Run, list[StoredEvent], dict[str, Any]]:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=layout)
            try:
                run = await runner.run(run_id, graph_input)
                while run.status is RunStatus.WAITING:
                    assert run.question
                    run = await runner.answer(run_id, run.question["interrupt_id"], "skip")
            except Exception:
                run = await runner.view(run_id)
            return run, runner.history.after(run_id), await runner.state(run_id)

    return asyncio.run(go())


def scene_events(events: list[StoredEvent]) -> list[tuple[str, Any]]:
    return [
        (e.event, e.data.get("progress"))
        for e in events
        if e.data.get("stage") == "scene" and e.event != "error"
    ]


def test_scene_files_are_stored_with_the_run(settings: Settings, fake_blender: list) -> None:
    run, events, state = run_to_the_end(settings, layout_with(None))

    assert run.status is RunStatus.DONE
    assert [p.name for p in (settings.run_files_dir / run.id).iterdir()] == ["scene-v1"]
    folder = settings.run_files_dir / run.id / "scene-v1"  # a folder per layout version
    assert sorted(p.name for p in folder.iterdir()) == [
        "scene-desert.glb",
        "scene-desert.png",
        "scene-industrial.glb",
        "scene-industrial.png",
    ]
    assert state["scene"] == {
        "folder": "scene-v1",
        "layout_version": 1,  # every answer was "skip"
        "note": state["scene"]["note"],  # the stub map misses the goal; the note has its own test
        "dressing": None,  # off by default: no model call, no props
        "theme": "industrial",
        "themes": [
            {
                "name": "industrial",
                "glb": "scene-industrial.glb",
                "preview": "scene-industrial.png",
            },
            {"name": "desert", "glb": "scene-desert.glb", "preview": "scene-desert.png"},
        ],
    }
    assert [(s.sky, g, p) for s, g, p in fake_blender] == [
        (
            THEMES["industrial"].sky,
            folder / "scene-industrial.glb",
            folder / "scene-industrial.png",
        ),
        (THEMES["desert"].sky, folder / "scene-desert.glb", folder / "scene-desert.png"),
    ]
    assert scene_events(events) == [
        ("stage_started", None),
        ("progress", 0.0),
        ("progress", 1.0),
        ("stage_finished", None),
    ]
    assert events[-1].event == "finished"


def test_the_layouts_theme_is_the_one_shown_first(settings: Settings, fake_blender: list) -> None:
    run, _, state = run_to_the_end(settings, layout_with("desert"))

    assert run.status is RunStatus.DONE
    assert state["scene"]["theme"] == "desert"
    assert [t["name"] for t in state["scene"]["themes"]] == ["desert", "industrial"]
    assert [spec.sky for spec, _, _ in fake_blender] == [
        THEMES["desert"].sky,
        THEMES["industrial"].sky,
    ]


def test_an_unknown_theme_is_refused_when_the_layout_comes_in(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="unknown theme; choose one of.*desert"):
        Layout.model_validate(layout_with("lava"))

    with TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path))) as client:
        response = client.post("/runs", json={"layout": layout_with("lava")})
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert error["details"][0]["loc"][-1] == "theme"
        assert "desert" in error["details"][0]["message"]
        assert "lava" not in response.text  # the submitted value is never echoed


def test_a_missing_blender_fails_the_run_with_a_short_message(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def missing(*args: Any, **kwargs: Any) -> None:
        raise BlenderNotFound("Blender not found at BLENDER_PATH=/Users/someone/secret/Blender.")

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender_async", missing)
    run, events, state = run_to_the_end(settings, layout_with(None))

    assert run.status is RunStatus.FAILED
    assert run.error == plain_errors.BLENDER_FAILED
    assert "/Users" not in (run.error or "")
    assert events[-1].event == "error" and events[-1].data["stage"] == "scene"
    assert "scene" not in state


def test_blender_output_stays_in_the_log_not_in_the_run(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def crashes(spec: Any, glb: Path, preview: Path, **kwargs: Any) -> None:
        glb.write_bytes(b"half a file")  # Blender wrote something before it failed
        if spec.sky == THEMES["industrial"].sky:  # the first theme is done, the second one fails
            return
        raise BlenderFailed(3, "", "Traceback ... File /Users/someone/project/x.py, line 9")

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender_async", crashes)
    with caplog.at_level("WARNING", logger="app.agent.scene_stage"):
        run, events, _ = run_to_the_end(settings, layout_with(None))

    assert run.error == plain_errors.BLENDER_FAILED
    assert events[-1].data == {"stage": "scene", "message": run.error}
    assert "/Users/someone/project" in caplog.text  # the full tail is kept server-side
    assert list((settings.run_files_dir / run.id).iterdir()) == []  # no half-written files


def test_cancelling_a_run_in_the_scene_stage_stops_blender(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, cancelled = asyncio.Event(), []

    async def blocks_until_cancelled(spec: Any, glb: Path, preview: Path, **kwargs: Any) -> None:
        glb.write_bytes(b"half a file")
        started.set()
        try:
            await asyncio.Event().wait()  # Blender "running"
        except asyncio.CancelledError:
            cancelled.append(True)  # the real runner kills the process here
            raise

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender_async", blocks_until_cancelled)

    async def body() -> None:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=layout_with(None))

            async def drive() -> None:
                run = await runner.run(run_id, graph_input)
                while run.status is RunStatus.WAITING:
                    assert run.question
                    run = await runner.answer(run_id, run.question["interrupt_id"], "skip")

            task = asyncio.create_task(drive())
            await started.wait()  # the scene stage is inside the Blender call
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert cancelled == [True]
            assert list((settings.run_files_dir / run_id).iterdir()) == []
            assert "scene" not in await runner.state(run_id)
            assert (await runner.view(run_id)).status is RunStatus.STALLED

    asyncio.run(body())


def dressed_settings(tmp_path: Path, **kw: Any) -> Settings:
    """Replay mode with a placeholder key: the digital sample's dressing is recorded."""
    return replay_settings(data_dir=tmp_path / "data", scene_dressing="luna", **kw)


def prop_shapes(spec: Any, layout: dict[str, Any], theme: str) -> list[Any]:
    """The shapes of `spec` that the layout alone does not build."""
    bare = scene_spec(Layout.model_validate(layout), theme).primitives
    assert spec.primitives[: len(bare)] == bare  # the layout's own shapes are unchanged
    return spec.primitives[len(bare) :]


def test_the_recorded_props_stand_in_every_theme(tmp_path: Path, fake_blender: list) -> None:
    settings = dressed_settings(tmp_path)
    layout = layout_with(None)
    run, _, state = run_to_the_end(settings, layout)

    assert run.status is RunStatus.DONE
    assert state["scene"]["dressing"] == {"props": 24, "note": None}
    assert run.cost_usd == pytest.approx(0.00184916)  # the recorded dressing's spend
    shown, other = (
        prop_shapes(spec, layout, t)
        for (spec, _, _), t in zip(fake_blender, ("industrial", "desert"), strict=True)
    )
    assert len(shown) == len(other) > 24  # a prop is several shapes; the same ones in both themes
    assert [s.name for s in shown] == [s.name for s in other]
    assert shown != other  # each theme's own look


@pytest.mark.parametrize("how", ["fails", "is cancelled"])
def test_a_build_that_fails_or_is_cut_short_does_not_pay_for_the_dressing_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    settings = dressed_settings(tmp_path)
    layout = layout_with(None)
    specs: list[Any] = []
    broken = [True]
    building = asyncio.Event()

    async def build(spec: Any, glb: Path, preview: Path, **kwargs: Any) -> None:
        specs.append(spec)
        if broken[0]:
            building.set()
            if how == "fails":
                raise BlenderNotFound("no Blender")
            await asyncio.Event().wait()  # Blender "running" until the cancel
        glb.write_bytes(b"glTF placeholder")
        preview.write_bytes(b"png placeholder")

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender_async", build)

    async def body() -> Any:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=layout)

            async def drive(first: Any) -> Any:
                run = await runner.run(run_id, first)
                while run.status is RunStatus.WAITING:
                    run = await runner.answer(run_id, run.question["interrupt_id"], "skip")
                return run

            if how == "fails":
                with pytest.raises(SceneBuildError):
                    await drive(graph_input)
                assert (await runner.view(run_id)).status is RunStatus.FAILED
            else:
                task = asyncio.create_task(drive(graph_input))
                waiting = asyncio.ensure_future(building.wait())
                await asyncio.wait({task, waiting}, return_when=asyncio.FIRST_COMPLETED)
                if task.done():  # the run ended before the build, e.g. a missing recording
                    waiting.cancel()
                    task.result()
                    pytest.fail("the run ended before the scene was built")
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert (await runner.view(run_id)).status is RunStatus.STALLED
            broken[0] = False
            run = await drive(None)  # a continue runs the scene node again
            return run, await runner.state(run_id)

    run, state = asyncio.run(body())

    assert run.status is RunStatus.DONE
    calls = CallStore(settings.runs_dir / "runs.sqlite").calls(run.id)
    assert len(calls) == 2  # the recorded dressing's two requests, asked once
    assert run.cost_usd == pytest.approx(0.00184916)
    assert state["cost_usd"] == pytest.approx(0.00184916)  # counted once in the state too
    assert state["scene"]["dressing"] == {"props": 24, "note": None}
    assert len(prop_shapes(specs[0], layout, "industrial")) > 24  # the failed try had them too
    assert specs[1].primitives == specs[0].primitives  # the same props, built again


def test_a_dressing_the_run_budget_stops_leaves_a_bare_scene(
    tmp_path: Path, fake_blender: list, caplog: pytest.LogCaptureFixture
) -> None:
    layout = layout_with(None)
    with caplog.at_level("WARNING", logger="app.agent.scene_stage"):
        run, _, state = run_to_the_end(dressed_settings(tmp_path, run_budget_usd=0.0001), layout)

    assert run.status is RunStatus.DONE  # the scene is built anyway
    assert state["scene"]["dressing"]["props"] == 0
    assert state["scene"]["dressing"]["note"].startswith("The scene has no props: ")
    assert "scene dressing stopped" in caplog.text
    assert [
        prop_shapes(spec, layout, t)
        for (spec, _, _), t in zip(fake_blender, ("industrial", "desert"), strict=True)
    ] == [[], []]


@pytest.mark.parametrize(
    "failure", [RuntimeError("boom"), ValidationError.from_exception_data("x", [])]
)
def test_a_dressing_that_crashes_leaves_a_bare_scene(
    tmp_path: Path, fake_blender: list, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    def crashes(*args: Any, **kwargs: Any) -> None:
        raise failure

    monkeypatch.setattr("app.agent.scene_stage.dress", crashes)
    layout = layout_with(None)
    run, _, state = run_to_the_end(dressed_settings(tmp_path), layout)

    assert run.status is RunStatus.DONE
    assert state["scene"]["dressing"] == {
        "props": 0,
        "note": "The scene has no props: dressing failed.",
    }
    assert len(fake_blender) == 2
    assert prop_shapes(fake_blender[0][0], layout, "industrial") == []


def test_a_dressing_that_stopped_part_way_is_dropped_whole(
    tmp_path: Path, fake_blender: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = [{"name": "crate", "params": {"x": 1, "y": 1}}]
    stopped = Dressing("industrial", kept, [], 0.001, 1, 1, stopped="the model call failed (X).")
    monkeypatch.setattr("app.agent.scene_stage.dress", lambda *a, **k: stopped)
    layout = layout_with(None)
    run, _, state = run_to_the_end(dressed_settings(tmp_path), layout)

    assert run.status is RunStatus.DONE
    assert state["scene"]["dressing"] == {
        "props": 0,
        "note": "The scene has no props: the model call failed (X).",  # one full stop
    }
    assert prop_shapes(fake_blender[0][0], layout, "industrial") == []


def test_a_sparse_dressing_is_topped_up_in_every_theme(
    tmp_path: Path, fake_blender: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    crate = {"x": 82.0, "y": 46.0, "rotation_deg": 0.0, "size": 0.5, "variant": "plain"}
    monkeypatch.setattr(
        "app.agent.scene_stage.dress",
        lambda *a, **k: Dressing(
            "industrial", [{"name": "crate", "params": crate}], [], 0.001, 1, 1
        ),
    )
    layout = layout_with(None)
    _, _, state = run_to_the_end(dressed_settings(tmp_path), layout)

    assert state["scene"]["dressing"] == {"props": MIN_PROPS, "note": None}
    shown, other = (
        prop_shapes(spec, layout, t)
        for (spec, _, _), t in zip(fake_blender, ("industrial", "desert"), strict=True)
    )
    assert shown and {s.name for s in shown} == {s.name for s in other}  # bags differ in size


def test_an_answer_with_no_usable_prop_leaves_a_bare_scene(
    tmp_path: Path, fake_blender: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = [{"name": "crate", "params": None, "reason": "bad_params"}]
    monkeypatch.setattr(
        "app.agent.scene_stage.dress",
        lambda *a, **k: Dressing("industrial", [], refused, 0.001, 1, 1),
    )
    _, _, state = run_to_the_end(dressed_settings(tmp_path), layout_with(None))

    assert state["scene"]["dressing"] == {
        "props": 0,
        "note": "The scene has no props: none could be placed.",
    }


def test_a_setup_fault_is_not_hidden_as_a_bare_scene(tmp_path: Path, fake_blender: list) -> None:
    layout = layout_with(None)
    layout["walls"] = layout["walls"][:-1]  # a map nobody recorded a dressing for
    run, _, state = run_to_the_end(dressed_settings(tmp_path), layout)

    assert run.status is RunStatus.FAILED and run.error == plain_errors.NOT_RECORDED
    assert "scene" not in state and fake_blender == []


@pytest.mark.blender
def test_a_run_ends_in_a_real_scene(settings: Settings) -> None:
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")

    run, events, state = run_to_the_end(settings, layout_with("desert"))

    assert run.status is RunStatus.DONE
    folder = settings.run_files_dir / run.id / state["scene"]["folder"]
    assert state["scene"]["theme"] == "desert"
    for built in state["scene"]["themes"]:
        glb = (folder / built["glb"]).read_bytes()
        assert glb[:4] == b"glTF" and len(glb) > 10_000
        assert (folder / built["preview"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert ("stage_finished", None) in scene_events(events)
    assert events[-1].event == "finished"
