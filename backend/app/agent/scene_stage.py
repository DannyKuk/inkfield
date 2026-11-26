"""The scene stage: the newest layout built into a themed 3D scene (`.glb` and preview PNG)."""

import logging
from pathlib import Path
from typing import Any

from app.layout import Layout
from app.scene.build import build_in_blender_async, scene_spec
from app.scene.runner import BlenderError, BlenderFailed, BlenderNotFound

log = logging.getLogger(__name__)

DEFAULT_THEME = "industrial"
GLB = "scene.glb"
PREVIEW = "scene.png"


class SceneBuildError(Exception):
    """The scene could not be built; the message is short and safe to show in the UI."""


def _short(error: BlenderError) -> str:
    """One line without Blender's output (paths, home folder); the full text goes to the log."""
    if isinstance(error, BlenderFailed):
        return f"Blender exited with code {error.returncode}"
    if isinstance(error, BlenderNotFound):
        return "Blender was not found (set BLENDER_PATH or put `blender` on PATH)"
    return f"Blender stopped: {type(error).__name__}"


async def build_scene(layout: dict[str, Any], folder: Path) -> dict[str, Any]:
    """Builds the scene into `folder`; returns the theme and the file names inside it.

    The theme is the layout's own, else the default. Blender runs as a subprocess that is
    killed when this is cancelled; a failed or cancelled build leaves no files behind.
    """
    parsed = Layout.model_validate(layout)
    theme = parsed.theme or DEFAULT_THEME
    spec = scene_spec(parsed, theme)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        await build_in_blender_async(spec, folder / GLB, folder / PREVIEW)
    except BaseException as error:  # a failure or a cancel: leave no half-written files behind
        for name in (GLB, PREVIEW):
            (folder / name).unlink(missing_ok=True)
        if isinstance(error, BlenderError):
            log.warning("scene build failed: %s", error)
            raise SceneBuildError(_short(error)) from None
        raise
    return {"theme": theme, "glb": GLB, "preview": PREVIEW}
