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


def _names_its_ground(edited: Layout, asked: Layout, point: Point) -> bool:
    """With every cover taken out of both maps, the point takes some ground and that lies within
    what it took on `asked`."""
    now = taken(uncovered(edited), point)
    return bool(now.any()) and _within(now, taken(uncovered(asked), point))


def _takes_nothing_new(out: Layout, asked: Layout) -> bool:
    """The kept points together take nothing the answers together did not take on `asked`: on
    the maps as they are, and with every cover taken out of both."""
    if not _within(lost(out), lost(asked)):
        return False
    open_out, open_asked = uncovered(out), uncovered(asked)
    if open_out is out and open_asked is asked:
        return True
    return _within(lost(open_out), lost(open_asked))


def kept_outside(edited: Layout, base: Layout, asked: Layout | None = None) -> Layout:
    """`edited` with only the points still answered on `base` that name no ground beyond what
    they named on `asked`, the map the question was asked on (`base` by default); any other
    point is dropped, so its ground stays on the map.

    A cover never changes what an answer names: one across its gap shuts that ground, and taking
    the cover out must not hand that ground to the map unasked.
    Together the kept points may also take ground markers reach only through their regions; if
    they take anything the answers did not take on `asked`, every point is dropped."""
    asked = base if asked is None else asked
    answered = {tuple(p) for p in base.outside}
    kept = [
        p for p in edited.outside if tuple(p) in answered and _names_its_ground(edited, asked, p)
    ]
    out = edited.model_copy(update={"outside": kept})
    if kept and not _takes_nothing_new(out, asked):
        return edited.model_copy(update={"outside": []})
    return out
