"""Layout to scene spec (shapes), and the call that builds it in Blender. No Blender needed to
make the spec; `build_in_blender` writes it to a file and runs `blender_build.py`.
"""

import json
import tempfile
from pathlib import Path

from app.layout import Layout
from app.scene.generators import GENERATORS
from app.scene.primitives import Primitive, SceneSpec
from app.scene.runner import BlenderResult, run_blender
from app.scene.themes import THEMES

BLENDER_SCRIPT = Path(__file__).with_name("blender_build.py")


def scene_spec(layout: Layout, theme: str = "industrial", seed: int = 1) -> SceneSpec:
    """Run the generators over every part of the layout (already validated by `Layout`)."""
    th = THEMES[theme]
    width, depth = layout.size_m
    shapes: list[Primitive] = []

    def run(name: str, params: dict) -> None:
        shapes.extend(GENERATORS[name].build_trusted(th, params, seed=seed + len(shapes)))

    run("floor", {"width": width, "depth": depth})
    for w in layout.walls:
        run("wall", {"a": w.a, "b": w.b})
    for c in layout.covers:
        run("low_cover" if c.height == "low" else "full_cover", {"points": c.points})
    for kind in ("spawn_a", "spawn_b", "objective"):
        x, y = getattr(layout.markers, kind)
        run("marker", {"kind": kind, "x": x, "y": y})
    return SceneSpec(primitives=shapes)


def build_in_blender(spec: SceneSpec, timeout_s: float = 120.0) -> BlenderResult:
    """Build the spec in headless Blender; stdout has a JSON line {"objects": n}."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "scene.json"
        path.write_text(json.dumps(spec.model_dump(mode="json")))
        return run_blender(BLENDER_SCRIPT, [str(path)], timeout_s=timeout_s)
