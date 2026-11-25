"""Stub stage results from `backend/tests/fixtures/`: no model, no bots, no Blender.

Each stub returns the shape its real stage will, so the graph does not change when they land.
"""

import json
from pathlib import Path
from typing import Any

from app.layout import Layout

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
SAMPLES = ("paper-sketch", "digital-sketch")


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / "pipeline" / f"{name}.json").read_text())


def sample_layout(name: str) -> dict[str, Any]:
    if name not in SAMPLES:
        raise ValueError(f"unknown sample {name!r}, expected one of {SAMPLES}")
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    return layout.model_dump(mode="json")


def check_layout(layout: dict[str, Any]) -> dict[str, Any]:
    return _fixture("check")


def playtest(round_no: int) -> dict[str, Any]:
    """The sample playtest of that round; rounds past the last sample repeat the last one."""
    reports = _fixture("playtest")
    return reports[min(round_no, len(reports)) - 1]


def fix_options(round_no: int) -> list[dict[str, Any]]:
    return _fixture("fix-options")


def apply_option(layout: dict[str, Any], option: dict[str, Any]) -> dict[str, Any]:
    """A copy of `layout` with the option's marker moved, kept inside the map."""
    marker = option["marker"]
    width, depth = layout["size_m"]
    x, y = layout["markers"][marker]
    dx, dy = option["delta"]
    moved = {**layout, "markers": {**layout["markers"]}}
    moved["markers"][marker] = [min(max(x + dx, 0.0), width), min(max(y + dy, 0.0), depth)]
    return Layout.model_validate(moved).model_dump(mode="json")


def build_scene(layout: dict[str, Any]) -> dict[str, Any]:
    return {**_fixture("scene"), "theme": layout.get("theme")}
