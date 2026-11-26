"""The pipeline's scene stage: theme choice, files stored with the run, events, failures.

Blender is replaced by the `fake_blender` fixture except in the one `blender`-marked test.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.agent.history import StoredEvent
from app.agent.runs import PipelineRunner, Run, RunStatus
from app.scene.runner import BlenderNotFound, find_blender
from app.scene.themes import THEMES
from app.settings import Settings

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
    folder = settings.run_files_dir / run.id
    assert sorted(p.name for p in folder.iterdir()) == ["scene.glb", "scene.png"]
    assert state["scene"] == {"theme": "industrial", "glb": "scene.glb", "preview": "scene.png"}
    ((spec, glb, preview),) = fake_blender
    assert (glb, preview) == (folder / "scene.glb", folder / "scene.png")
    assert spec.sky == THEMES["industrial"].sky
    assert scene_events(events) == [
        ("stage_started", None),
        ("progress", 0.0),
        ("progress", 1.0),
        ("stage_finished", None),
    ]
    assert events[-1].event == "finished"


def test_the_layouts_theme_is_the_scene_theme(settings: Settings, fake_blender: list) -> None:
    run, _, state = run_to_the_end(settings, layout_with("desert"))

    assert run.status is RunStatus.DONE
    assert state["scene"]["theme"] == "desert"
    ((spec, _, _),) = fake_blender
    assert spec.sky == THEMES["desert"].sky != THEMES["industrial"].sky


def test_an_unknown_theme_fails_the_run_before_blender_starts(
    settings: Settings, fake_blender: list
) -> None:
    run, events, _ = run_to_the_end(settings, layout_with("lava"))

    assert run.status is RunStatus.FAILED
    assert "lava" in (run.error or "") and "desert" in (run.error or "")
    assert events[-1].event == "error" and events[-1].data["stage"] == "scene"
    assert fake_blender == []


def test_a_missing_blender_fails_the_run_with_its_message(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*args: Any, **kwargs: Any) -> None:
        raise BlenderNotFound("Blender not found. Install it.")

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender", missing)
    run, events, state = run_to_the_end(settings, layout_with(None))

    assert run.status is RunStatus.FAILED
    assert "BlenderNotFound" in (run.error or "")
    assert events[-1].event == "error" and events[-1].data["stage"] == "scene"
    assert "scene" not in state


@pytest.mark.blender
def test_a_run_ends_in_a_real_scene(settings: Settings) -> None:
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")

    run, events, state = run_to_the_end(settings, layout_with("desert"))

    assert run.status is RunStatus.DONE
    folder = settings.run_files_dir / run.id
    glb = (folder / state["scene"]["glb"]).read_bytes()
    assert glb[:4] == b"glTF" and len(glb) > 10_000
    assert (folder / state["scene"]["preview"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert state["scene"]["theme"] == "desert"
    assert ("stage_finished", None) in scene_events(events)
    assert events[-1].event == "finished"
