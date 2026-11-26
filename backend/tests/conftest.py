"""Tests never call a model: every Settings() here replays recordings."""

import os
from pathlib import Path

import pytest

os.environ["MODEL_MODE"] = "replay"

XDIST_WORKERS = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "0"))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Under -n, wall-clock tests would see the other workers' load: they run alone instead."""
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return
    skip = pytest.mark.skip(reason="timing test: run alone with `pytest -m serial` (no -n)")
    for item in items:
        if item.get_closest_marker("serial"):
            item.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _share_cores_between_workers() -> None:
    """N xdist workers each starting the bots' process pool would oversubscribe the CPU."""
    if XDIST_WORKERS > 1:
        from app.bots import playtest

        playtest.DEFAULT_WORKERS = max(1, playtest.DEFAULT_WORKERS // XDIST_WORKERS)


@pytest.fixture(autouse=True)
def fake_blender(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list:
    """The scene stage writes placeholder files instead of starting Blender.

    Tests marked `blender` get the real thing. Each call is kept in the returned list as
    `(spec, glb, preview)`.
    """
    calls: list = []
    if request.node.get_closest_marker("blender"):
        return calls

    async def build(spec, glb: Path | None = None, preview: Path | None = None, timeout_s=120.0):
        calls.append((spec, glb, preview))
        if glb:
            glb.write_bytes(b"glTF placeholder")
        if preview:
            preview.write_bytes(b"png placeholder")

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender_async", build)
    return calls
