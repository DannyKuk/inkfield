"""The scene stage: the newest layout built into a 3D scene (`.glb` and preview PNG) per theme."""

import contextlib
import logging
from pathlib import Path
from typing import Any

from app.layout import Layout
from app.scene.build import build_in_blender_async, scene_spec
from app.scene.runner import BlenderError, BlenderFailed, BlenderNotFound
from app.scene.themes import THEMES

log = logging.getLogger(__name__)

DEFAULT_THEME = "industrial"


def glb_name(theme: str) -> str:
    return f"scene-{theme}.glb"


def preview_name(theme: str) -> str:
    return f"scene-{theme}.png"


def scene_folder(version: int) -> str:
    """The run's subfolder for the scene of one layout version."""
    return f"scene-v{version}"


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
    """Builds the scene in every theme into `folder`; returns the shown theme and the file names.

    The shown theme is the layout's own, else the default, and comes first in `themes`.
    A failed or cancelled build leaves no files.
    """
    parsed = Layout.model_validate(layout)
    theme = parsed.theme or DEFAULT_THEME
    names = [theme, *(name for name in THEMES if name != theme)]
    folder.mkdir(parents=True, exist_ok=True)
    try:
        for name in names:
            spec = scene_spec(parsed, name)
            await build_in_blender_async(spec, folder / glb_name(name), folder / preview_name(name))
    except BaseException as error:  # a failure or a cancel: leave no half-written files behind
        for name in names:
            (folder / glb_name(name)).unlink(missing_ok=True)
            (folder / preview_name(name)).unlink(missing_ok=True)
        with contextlib.suppress(OSError):  # only once it is empty
            folder.rmdir()
        if isinstance(error, BlenderError):
            log.warning("scene build failed: %s", error)
            raise SceneBuildError(_short(error)) from None
        raise
    return {
        "theme": theme,
        "themes": [{"name": n, "glb": glb_name(n), "preview": preview_name(n)} for n in names],
    }
