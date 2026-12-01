"""A saved edit: the `outside` answers that still hold on the edited map."""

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


def uncovered(layout: Layout) -> Layout:
    """`layout` without its covers: the ground an answer names, as the walls draw it."""
    if not layout.covers:
        return layout
    return layout.model_copy(update={"covers": []})


def _within(inner: np.ndarray, outer: np.ndarray) -> bool:
    """Every cell of `inner` is in `outer`; both grids start top-left with the same cell size."""
    rows, cols = outer.shape
    if inner[rows:, :].any() or inner[:, cols:].any():
        return False
    return not (inner[:rows, :cols] & ~outer[: inner.shape[0], : inner.shape[1]]).any()


def _union(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Cells in either grid; both start top-left with the same cell size."""
    out = np.zeros(np.maximum(a.shape, b.shape), bool)
    out[: a.shape[0], : a.shape[1]] |= a
    out[: b.shape[0], : b.shape[1]] |= b
    return out


def _names_its_ground(edited: Layout, base: Layout, point: Point) -> bool:
    """The point takes some ground within what it took on `base`, on the maps as they are or with
    every cover taken out of both."""
    now = taken(edited, point)
    if now.any() and _within(now, taken(base, point)):
        return True
    open_edited, open_base = uncovered(edited), uncovered(base)
    if open_edited is edited and open_base is base:
        return False
    now_open = taken(open_edited, point)
    return bool(now_open.any()) and _within(now_open, taken(open_base, point))


def _takes_nothing_new(out: Layout, base: Layout) -> bool:
    """The kept points together take nothing the base's points together did not take on `base`,
    with or without its covers."""
    now, then = lost(out), lost(base)
    if _within(now, then):
        return True
    open_base = uncovered(base)
    return open_base is not base and _within(now, _union(then, lost(open_base)))


def kept_outside(edited: Layout, base: Layout) -> Layout:
    """`edited` with only the points that were answered on `base` and still name the ground they
    named there; any other point is dropped, so its ground stays on the map.

    A cover never changes what an answer names: one across its gap shuts that ground, and taking
    the cover out must not hand that ground to the map unasked.
    Together the kept points may also take ground markers reach only through their regions; if
    they take anything the base's answers did not, every point is dropped."""
    answered = {tuple(p) for p in base.outside}
    kept = [
        p for p in edited.outside if tuple(p) in answered and _names_its_ground(edited, base, p)
    ]
    out = edited.model_copy(update={"outside": kept})
    if kept and not _takes_nothing_new(out, base):
        return edited.model_copy(update={"outside": []})
    return out
