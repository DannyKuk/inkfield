"""Layout to scene spec (no Blender needed), and the call that builds the spec in Blender."""

import json
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from app.fixes.fence_gaps import scene_barriers
from app.layout import Layout
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import map_area
from app.scene.generators import GENERATORS, edge_barrier
from app.scene.primitives import Primitive, SceneSpec
from app.scene.props import PROPS
from app.scene.runner import BlenderResult, run_blender, run_blender_async
from app.scene.themes import THEMES

BLENDER_SCRIPT = Path(__file__).with_name("blender_build.py")


def scene_spec(
    layout: Layout,
    theme: str = "industrial",
    seed: int = 1,
    props: Sequence[Mapping[str, Any]] = (),
) -> SceneSpec:
    """Run the generators over every part of the layout (already validated by `Layout`).

    `props` are `{"name", "params"}` calls the placement check allowed; they come last, so the
    layout's own shapes are the same with or without them.
    """
    if theme not in THEMES:
        raise ValueError(f"Unknown theme {theme!r}; choose one of {sorted(THEMES)}")
    th = THEMES[theme]
    width, depth = layout.size_m
    shapes: list[Primitive] = []

    def run(name: str, params: dict) -> None:
        shapes.extend(GENERATORS[name].build_trusted(th, params, seed=seed + len(shapes)))

    run("floor", {"width": width, "depth": depth})
    for w in layout.walls:
        run("wall", {"a": w.a, "b": w.b})
    for c in layout.covers:
        kind = "full_cover" if c.height == "full" else "fence" if c.fence else "low_cover"
        run(kind, {"points": c.points})
    for kind in ("spawn_a", "spawn_b", "objective"):
        x, y = getattr(layout.markers, kind)
        run("marker", {"kind": kind, "x": x, "y": y})
    config = load_config()
    grid = Grid.from_layout(layout)
    # a closed opening stays open to see through and every open edge holds, fenced or not
    for a, b in scene_barriers(layout, grid, map_area(layout, grid, config), config):
        shapes.extend(edge_barrier(th, a, b))
    for prop in props:
        shapes.extend(PROPS[prop["name"]].run(th, prop["params"], seed=seed + len(shapes)))
    return SceneSpec(primitives=shapes, size_m=layout.size_m, sky=th.sky, lighting=th.lighting)


def _blender_args(
    spec: SceneSpec, folder: Path, glb: Path | None, preview: Path | None
) -> list[str]:
    path = folder / "scene.json"
    path.write_text(json.dumps(spec.model_dump(mode="json")))
    args = [str(path)]
    if glb:
        args += ["--glb", str(glb)]
    if preview:
        args += ["--preview", str(preview)]
    return args


def build_in_blender(
    spec: SceneSpec,
    glb: Path | None = None,
    preview: Path | None = None,
    timeout_s: float = 120.0,
) -> BlenderResult:
    """Build the spec in headless Blender, optionally writing a .glb and a preview PNG."""
    with tempfile.TemporaryDirectory() as tmp:
        args = _blender_args(spec, Path(tmp), glb, preview)
        return run_blender(BLENDER_SCRIPT, args, timeout_s=timeout_s)


async def build_in_blender_async(
    spec: SceneSpec,
    glb: Path | None = None,
    preview: Path | None = None,
    timeout_s: float = 120.0,
) -> BlenderResult:
    """`build_in_blender` without blocking the event loop; cancelling it kills Blender."""
    with tempfile.TemporaryDirectory() as tmp:
        args = _blender_args(spec, Path(tmp), glb, preview)
        return await run_blender_async(BLENDER_SCRIPT, args, timeout_s=timeout_s)
