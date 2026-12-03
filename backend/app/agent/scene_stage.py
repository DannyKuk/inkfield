"""The scene stage: the newest layout built into a 3D scene (`.glb` and preview PNG) per theme."""

import contextlib
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.agent.dressing_memo import memo_for
from app.layout import Layout
from app.scene.build import build_in_blender_async, scene_spec
from app.scene.dressing import SETUP_FAULTS, dress
from app.scene.placement import Placement
from app.scene.runner import BlenderError, BlenderFailed, BlenderNotFound
from app.scene.themes import THEMES
from app.scene.top_up import MIN_PROPS, top_up
from app.settings import Settings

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


@dataclass(frozen=True)
class SceneProps:
    """The props to build in every theme; empty when dressing is off or failed."""

    props: list[dict[str, Any]] = field(default_factory=list)
    cost_usd: float = 0.0
    note: str | None = None  # why the scene has none, when dressing was on

    def summary(self) -> dict[str, Any]:
        return {"props": len(self.props), "note": self.note}


def dress_scene(
    run_id: str, layout: dict[str, Any], settings: Settings, layout_version: int
) -> SceneProps | None:
    """Luna's props for the scene, or none (with the reason) when dressing fails; blocks.

    None when dressing is off. A paid answer is kept per layout version, so a scene built again
    (a failed or cut-short build, then a continue) reuses it. A setup fault is raised.
    """
    if settings.scene_dressing != "luna":
        return None
    memo = memo_for(run_id, layout_version, settings)
    if kept := memo.get():
        return SceneProps(**kept)
    parsed = Layout.model_validate(layout)
    try:
        dressing = dress(run_id, parsed, settings=settings)
    except SETUP_FAULTS:
        raise
    except Exception:
        log.exception("scene dressing failed")
        return SceneProps(note="The scene has no props: dressing failed.")
    if dressing.stopped:
        log.warning("scene dressing stopped: %s", dressing.stopped)
        note = f"The scene has no props: {dressing.stopped.rstrip('.')}."
        found = SceneProps(cost_usd=dressing.cost_usd, note=note)
    else:
        note = None if dressing.props else "The scene has no props: none could be placed."
        found = SceneProps(_topped_up(parsed, dressing.props), dressing.cost_usd, note)
    if found.cost_usd > 0:  # an answer that cost nothing is asked again
        memo.put(asdict(found))
    return found


def _topped_up(layout: Layout, props: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The model's props plus a few more of code's, when it placed some but fewer than wanted."""
    if not props or len(props) >= MIN_PROPS:
        return props
    try:
        theme = THEMES[layout.theme or DEFAULT_THEME]
        return props + top_up(layout, Placement(layout, theme), props, theme)
    except Exception:
        log.exception("scene top-up failed")
        return props


def _short(error: BlenderError) -> str:
    """One line without Blender's output (paths, home folder); the full text goes to the log."""
    if isinstance(error, BlenderFailed):
        return f"Blender exited with code {error.returncode}"
    if isinstance(error, BlenderNotFound):
        return "Blender was not found (set BLENDER_PATH or put `blender` on PATH)"
    return f"Blender stopped: {type(error).__name__}"


async def build_scene(
    layout: dict[str, Any], folder: Path, props: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Builds the scene in every theme into `folder`; returns the shown theme and the file names.

    The same `props` stand in every theme, each built in that theme's look.

    The shown theme is the layout's own, else the default, and comes first in `themes`.
    A failed or cancelled build leaves no files.
    """
    parsed = Layout.model_validate(layout)
    theme = parsed.theme or DEFAULT_THEME
    names = [theme, *(name for name in THEMES if name != theme)]
    folder.mkdir(parents=True, exist_ok=True)
    try:
        for name in names:
            spec = scene_spec(parsed, name, props=props or ())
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
