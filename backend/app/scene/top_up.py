"""Top-up: props added by code round the ground Luna left empty, when it placed only a few."""

import tomllib
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from app.layout import Layout
from app.scene.placement import Placement
from app.scene.props import (
    BARREL_HEIGHT_M,
    BARREL_RADIUS_M,
    CRATE_SIZE_M,
    LAMP_HEIGHT_M,
    PROPS,
    ROCK_RADIUS_M,
    SANDBAG_LAYERS,
    SANDBAG_LENGTH_M,
    reach_m,
)
from app.scene.themes import Theme
from app.settings import REPO_ROOT

with (REPO_ROOT / "config" / "scene_dressing.toml").open("rb") as _f:
    _CONFIG = tomllib.load(_f)["top_up"]
MIN_PROPS: int = _CONFIG["min_props"]
STEP_M: float = _CONFIG["step_m"]

# The biggest of each prop to read from the default camera, then a small low crate to fill gaps.
KINDS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("crate", {"size": CRATE_SIZE_M[1], "variant": "stacked"}),
    (
        "sandbag_stack",
        {"length": SANDBAG_LENGTH_M[1], "layers": SANDBAG_LAYERS[1], "variant": "straight"},
    ),
    ("lamp", {"height": LAMP_HEIGHT_M[1], "variant": "post"}),
    ("rock", {"radius": ROCK_RADIUS_M[1], "variant": "boulder"}),
    ("barrel", {"radius": BARREL_RADIUS_M[1], "height": BARREL_HEIGHT_M[1], "variant": "pair"}),
    ("crate", {"size": 1.0, "variant": "plain"}),  # low and small: fits where the big ones do not
)


# The smallest low prop: ground where even this is refused is no use to any kind.
PREFILTER: tuple[str, dict[str, Any]] = ("crate", {"size": CRATE_SIZE_M[0], "variant": "plain"})


def _centres(layout: Layout, placement: Placement, theme: Theme) -> np.ndarray:
    """Grid points on the floor where the smallest low prop is allowed."""
    width, depth = layout.size_m
    m = theme.floor_margin_m
    name, base = PREFILTER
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
    placed = [(p["params"]["x"], p["params"]["y"], reach_m(p["name"], p["params"])) for p in props]
    added: list[dict[str, Any]] = []
    for i in range(need):
        for turn in range(len(KINDS)):  # the next kind that fits somewhere
            name, base = KINDS[(i + turn) % len(KINDS)]
            rotation = float((i * 67) % 360)
            spot = _next_spot(placement, pts, placed, name, {**base, "rotation_deg": rotation})
            if spot:
                added.append({"name": name, "params": spot})
                placed.append((spot["x"], spot["y"], reach_m(name, spot)))
                break
        else:
            break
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
    # rounded and stable, so a tie (two points at one distance) falls to the first in grid order
    for k in np.argsort(-np.round(gap, 6), kind="stable"):
        if gap[k] < reach_m(name, base):
            return None  # every later point is closer to a prop than this kind allows
        params = {"x": float(pts[k][0]), "y": float(pts[k][1]), **base}
        if placement.check(name, params).allowed:
            return PROPS[name].params.model_validate(params).model_dump()
    return None
