"""A saved edit: the `outside` answers that still hold on the edited map."""

import numpy as np

from app.layout import Layout, Point
from app.rules.grid import Grid
from app.rules.map_area import lost_ground


def taken(layout: Layout, point: Point) -> np.ndarray:
    """(rows, cols) bool: the ground markers walk to that goes when `point` alone is outside."""
    alone = layout.model_copy(update={"outside": [point]})
    return lost_ground(alone, Grid.from_layout(alone))


def _within(inner: np.ndarray, outer: np.ndarray) -> bool:
    """Every cell of `inner` is in `outer`; both grids start top-left with the same cell size."""
    rows, cols = outer.shape
    if inner[rows:, :].any() or inner[:, cols:].any():
        return False
    return not (inner[:rows, :cols] & ~outer[: inner.shape[0], : inner.shape[1]]).any()


def kept_outside(edited: Layout, base: Layout) -> Layout:
    """`edited` with only the points that were answered on `base` and take no ground there that
    they did not take on `base`; any other point is dropped, so its ground stays on the map."""
    answered = {tuple(p) for p in base.outside}
    kept = []
    for point in edited.outside:
        if tuple(point) not in answered:
            continue
        now = taken(edited, point)
        if now.any() and _within(now, taken(base, point)):
            kept.append(point)
    return edited.model_copy(update={"outside": kept})
