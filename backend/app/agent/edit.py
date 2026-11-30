"""A saved edit: the `outside` answers that still hold on the edited map."""

from collections.abc import Callable
from functools import partial

import numpy as np

from app.layout import Layout, Point
from app.rules.grid import Grid
from app.rules.map_area import lost_ground


def lost(layout: Layout) -> np.ndarray:
    """(rows, cols) bool: the ground markers walk to that the layout's `outside` points take."""
    return lost_ground(layout, Grid.from_layout(layout))


def taken(layout: Layout, point: Point) -> np.ndarray:
    """(rows, cols) bool: the ground markers walk to that goes when `point` alone is outside."""
    return lost(layout.model_copy(update={"outside": [point]}))


def unfenced(layout: Layout) -> Layout:
    """`layout` without its approved fences: the ground an answer names behind a fenced gap."""
    if not any(c.fence for c in layout.covers):
        return layout
    return layout.model_copy(update={"covers": [c for c in layout.covers if not c.fence]})


def _within(inner: np.ndarray, outer: np.ndarray) -> bool:
    """Every cell of `inner` is in `outer`; both grids start top-left with the same cell size."""
    rows, cols = outer.shape
    if inner[rows:, :].any() or inner[:, cols:].any():
        return False
    return not (inner[:rows, :cols] & ~outer[: inner.shape[0], : inner.shape[1]]).any()


def _holds(edited: Layout, then: np.ndarray, ground: Callable[[Layout], np.ndarray]) -> bool:
    """What `ground` takes, with the fences and without, lies within `then`; without, not empty."""
    open_edited = unfenced(edited)
    now = ground(open_edited)
    if not (now.any() and _within(now, then)):
        return False
    return open_edited is edited or _within(ground(edited), then)


def kept_outside(edited: Layout, base: Layout) -> Layout:
    """`edited` with only the points that were answered on `base` and take no ground there that
    they did not take on `base`; any other point is dropped, so its ground stays on the map.

    Both maps are compared without their approved fences too: a fence shuts the ground its gap's
    answer names, and taking the fence out must not hand that ground to the map unasked.
    Together the kept points may also take ground markers reach only through their regions; if
    that is more than the base's answers took together, every point is dropped."""
    answered = {tuple(p) for p in base.outside}
    open_base = unfenced(base)
    kept = []
    for point in edited.outside:
        if tuple(point) not in answered:
            continue
        if _holds(edited, taken(open_base, point), partial(taken, point=point)):
            kept.append(point)
    out = edited.model_copy(update={"outside": kept})
    if kept and not _holds(out, lost(open_base), lost):
        return edited.model_copy(update={"outside": []})
    return out
