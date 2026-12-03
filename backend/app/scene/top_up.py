"""Top-up: low props added by code round the ground Luna left empty, when it placed only a few."""

import tomllib
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from app.layout import Layout
from app.scene.placement import Placement
from app.scene.props import PROP_REACH_M, PROPS
from app.scene.themes import Theme
from app.settings import REPO_ROOT

with (REPO_ROOT / "config" / "scene_dressing.toml").open("rb") as _f:
    _CONFIG = tomllib.load(_f)["top_up"]
MIN_PROPS: int = _CONFIG["min_props"]
STEP_M: float = _CONFIG["step_m"]

# Low (top at most 1 m, so sight passes over), in turn: they never need the tall-prop rules.
KINDS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("crate", {"size": 0.9, "variant": "plain"}),
    ("barrel", {"radius": 0.35, "height": 0.9, "variant": "banded"}),
    ("sandbag_stack", {"length": 2.0, "layers": 2, "variant": "straight"}),
    ("barrel", {"radius": 0.3, "height": 0.8, "variant": "pair"}),
    ("rock", {"radius": 0.9, "variant": "boulder"}),
    ("crate", {"size": 0.9, "variant": "banded"}),
)


def _centres(layout: Layout, placement: Placement, theme: Theme) -> np.ndarray:
    """Grid points on the floor where the smallest kind is allowed."""
    width, depth = layout.size_m
    m = theme.floor_margin_m
    name, base = KINDS[1]
    xs = np.arange(0.0, width + m + 1e-9, STEP_M)  # a prop call takes no negative coordinate
    ys = np.arange(0.0, depth + m + 1e-9, STEP_M)
    pts = [
        (float(x), float(y))
        for y in ys
        for x in xs
        if placement.check(
            name, {"x": float(x), "y": float(y), "rotation_deg": 0.0, **base}
        ).allowed
    ]
    return np.array(pts, float).reshape(-1, 2)


def top_up(
    layout: Layout,
    placement: Placement,
    props: Sequence[Mapping[str, Any]],
    theme: Theme,
    min_props: int = MIN_PROPS,
) -> list[dict[str, Any]]:
    """Props to add to `props` so there are `min_props`; each is checked like a model's call.

    Each stands on the allowed ground farthest from every prop so far, so they spread round the map.
    """
    need = min_props - len(props)
    if need <= 0:
        return []
    pts = _centres(layout, placement, theme)
    if not len(pts):
        return []
    placed = [(p["params"]["x"], p["params"]["y"], PROP_REACH_M[p["name"]]) for p in props]
    added: list[dict[str, Any]] = []
    for i in range(need):
        name, base = KINDS[i % len(KINDS)]
        spot = _next_spot(
            placement, pts, placed, name, {**base, "rotation_deg": float((i * 67) % 360)}
        )
        if spot is None:
            break
        added.append({"name": name, "params": spot})
        placed.append((spot["x"], spot["y"], PROP_REACH_M[name]))
    return added


def _next_spot(
    placement: Placement,
    pts: np.ndarray,
    placed: Sequence[tuple[float, float, float]],
    name: str,
    base: dict[str, Any],
) -> dict[str, Any] | None:
    """Params for `name` on the allowed ground farthest from the props placed; None if none fits."""
    gap = np.full(len(pts), np.inf)
    for x, y, reach in placed:
        gap = np.minimum(gap, np.hypot(pts[:, 0] - x, pts[:, 1] - y) - reach)
    for k in np.argsort(-gap):
        if gap[k] < PROP_REACH_M[name]:
            return None  # every later point is closer to a prop than this kind allows
        params = {"x": float(pts[k][0]), "y": float(pts[k][1]), **base}
        if placement.check(name, params).allowed:
            return PROPS[name].params.model_validate(params).model_dump()
    return None
