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


def _holds(edited: Layout, base: Layout, ground: Callable[[Layout], np.ndarray]) -> bool:
    """What `ground` takes on `edited` is not empty and lies within what it took on `base`, on
    the maps as they are or, with the fences, within either and without them within the open."""
    now, then = ground(edited), ground(base)
    if now.any() and _within(now, then):
        return True
    open_edited, open_base = unfenced(edited), unfenced(base)
    if open_edited is edited and open_base is base:
        return False
    now_open, then_open = ground(open_edited), ground(open_base)
    if not (now_open.any() and _within(now_open, then_open)):
        return False
    return _within(now, _union(then, then_open))


def _union(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Cells in either grid; both start top-left with the same cell size."""
    out = np.zeros(np.maximum(a.shape, b.shape), bool)
    out[: a.shape[0], : a.shape[1]] |= a
    out[: b.shape[0], : b.shape[1]] |= b
    return out


def kept_outside(edited: Layout, base: Layout) -> Layout:
    """`edited` with only the points that were answered on `base` and take no ground there that
    they did not take on `base`; any other point is dropped, so its ground stays on the map.

    When that fails, both maps are compared without their approved fences too: a fence shuts the
    ground its gap's answer names, and taking the fence out must not hand that ground to the map
    unasked.
    Together the kept points may also take ground markers reach only through their regions; if
    that is more than the base's answers took together, every point is dropped."""
    answered = {tuple(p) for p in base.outside}
    kept = []
    for point in edited.outside:
        if tuple(point) not in answered:
            continue
        if _holds(edited, base, partial(taken, point=point)):
            kept.append(point)
    out = edited.model_copy(update={"outside": kept})
    if kept and not _holds(out, base, lost):
        return edited.model_copy(update={"outside": []})
    return out
