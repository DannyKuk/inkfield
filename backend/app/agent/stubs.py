"""Stub stage results: sample data from the test fixtures, no model, no bots, no Blender.

Each function stands in for a real stage (read, check, playtest, fixes, scene) and returns the
shape that stage will return, so the graph, the run store and the UI can be built first. They are
replaced one by one; the graph does not change.
"""

from pathlib import Path
from typing import Any

from app.layout import Layout

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
SAMPLES = ("paper-sketch", "digital-sketch")
# Stub playtest: side A's win share per round. Round 3 is fair, so two fixes get offered.
WIN_RATE_A = (0.74, 0.58, 0.52)
FAIR_BAND = 0.05


def sample_layout(name: str) -> dict[str, Any]:
    if name not in SAMPLES:
        raise ValueError(f"unknown sample {name!r}, expected one of {SAMPLES}")
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    return layout.model_dump(mode="json")


def check_layout(layout: dict[str, Any]) -> dict[str, Any]:
    rules = ("bounds", "reachable", "equal_walks")
    return {"passed": True, "rules": [{"id": rule, "passed": True} for rule in rules]}


def playtest(round_no: int) -> dict[str, Any]:
    rate = WIN_RATE_A[min(round_no, len(WIN_RATE_A)) - 1]
    return {"rounds": 600, "win_rate_a": rate, "fair": abs(rate - 0.5) <= FAIR_BAND}


def fix_options(round_no: int) -> list[dict[str, Any]]:
    return [
        {"id": "move_spawn_b", "label": "Move spawn B 4 m up", "cost": 1, "delta": [0.0, -4.0]},
        {"id": "move_x", "label": "Move X 3 m right", "cost": 2, "delta": [3.0, 0.0]},
    ]


def apply_option(layout: dict[str, Any], option: dict[str, Any]) -> dict[str, Any]:
    """A copy of `layout` with the option's marker moved, kept inside the map."""
    marker = "spawn_b" if option["id"] == "move_spawn_b" else "objective"
    width, depth = layout["size_m"]
    x, y = layout["markers"][marker]
    dx, dy = option["delta"]
    moved = {**layout, "markers": {**layout["markers"]}}
    moved["markers"][marker] = [min(max(x + dx, 0.0), width), min(max(y + dy, 0.0), depth)]
    return Layout.model_validate(moved).model_dump(mode="json")


def build_scene(layout: dict[str, Any]) -> dict[str, Any]:
    return {"glb": None, "preview": None, "theme": layout.get("theme"), "stub": True}
