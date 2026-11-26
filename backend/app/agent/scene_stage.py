"""The scene stage: the newest layout built into a themed 3D scene (`.glb` and preview PNG)."""

from pathlib import Path
from typing import Any

from app.layout import Layout
from app.scene.build import build_in_blender, scene_spec

DEFAULT_THEME = "industrial"
GLB = "scene.glb"
PREVIEW = "scene.png"


def build_scene(layout: dict[str, Any], folder: Path) -> dict[str, Any]:
    """Builds the scene into `folder`; returns the theme and the file names inside it.

    The theme is the layout's own, else the default. An unknown theme raises `ValueError`
    (before Blender starts), a missing or failing Blender raises the runner's errors.
    """
    parsed = Layout.model_validate(layout)
    theme = parsed.theme or DEFAULT_THEME
    spec = scene_spec(parsed, theme)
    folder.mkdir(parents=True, exist_ok=True)
    build_in_blender(spec, folder / GLB, folder / PREVIEW)
    return {"theme": theme, "glb": GLB, "preview": PREVIEW}
