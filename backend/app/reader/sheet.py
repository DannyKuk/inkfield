"""Find the sheet of paper in a photo: ink on the desk or along the paper's edge is not map.

The sheet is the largest smooth region whose border is a clear step down to a darker desk. A
drawn line is no such step (paper on both sides), so a drawn outline is never taken for the sheet.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from app.reader.ink import to_gray
from app.reader.parts import Part

WORK_SIDE = 400  # px: the sheet is looked for in a copy this size
SMOOTH = 5  # px in that copy: a median this wide erases pen strokes
EDGE_STEP = 15  # grey levels between neighbours: a steeper step is an edge
MIN_SHARE = 0.25  # the sheet covers at least this share of the photo
SOLID = 0.9  # and fills at least this share of its convex outline
RING = 0.04  # of the copy's longest side: the strips inside and outside the outline compared
DESK_STEP = 30  # grey levels: the desk outside is at least this much darker than the paper
MIN_DESK = 0.05  # the desk strip is at least this share of the paper strip, else it is all paper
BAND = 0.02  # of the image width: ink this close to the paper's edge is the edge itself
KEEP_SHARE = 0.5  # a part is kept if this share of its ink lies on the sheet

Box = tuple[int, int, int, int]  # left, top, right, bottom (px)


@dataclass(frozen=True)
class Sheet:
    outline: list[tuple[int, int]]  # corners of the paper, px
    inside: np.ndarray  # boolean, image-sized: where ink counts (the paper minus its edge)

    def keeps(self, part: Part) -> bool:
        on = int(self.inside[part.mask].sum())
        return on >= KEEP_SHARE * int(part.mask.sum())

    def contains(self, x: float, y: float) -> bool:
        h, w = self.inside.shape
        return bool(self.inside[min(h - 1, max(0, round(y))), min(w - 1, max(0, round(x)))])


def bounds(part: Part) -> Box:
    return part.x, part.y, part.x + part.w, part.y + part.h


def _strips(small: np.ndarray, hull: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    r = max(2, round(RING * max(small.shape)))
    kernel = np.ones((2 * r + 1, 2 * r + 1), np.uint8)
    inner = (hull > 0) & ~(cv2.erode(hull, kernel) > 0)
    outer = (cv2.dilate(hull, kernel) > 0) & ~(hull > 0)
    return small[inner], small[outer]


def _sheet_hull(small: np.ndarray, region: np.ndarray) -> np.ndarray | None:
    """The region's convex outline if the region is a sheet of paper on a darker desk, else None."""
    grown = cv2.dilate(region.astype(np.uint8), np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(grown, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    outline = max(contours, key=cv2.contourArea)
    hull = cv2.convexHull(outline)
    hull_mask = cv2.fillPoly(np.zeros_like(small), [hull], 1)
    filled = cv2.fillPoly(np.zeros_like(small), [outline], 1)
    if filled.sum() < SOLID * hull_mask.sum():
        return None
    paper, desk = _strips(small, hull_mask)
    if desk.size == 0 or desk.size < MIN_DESK * paper.size:  # no desk in view
        return None
    if np.median(paper) - np.median(desk) < DESK_STEP:
        return None
    return hull


def _full_size(hull: np.ndarray, small: tuple[int, ...], scale: float, full: tuple[int, int]):
    """The outline in photo pixels; a corner on the copy's border stays on the photo's border."""
    points = np.round(hull[:, 0, :] / scale).astype(np.int32)
    for axis in (0, 1):
        on_border = hull[:, 0, axis] >= small[1 - axis] - 1
        points[on_border, axis] = full[1 - axis] - 1
    return points.reshape(-1, 1, 2)


def find_sheet(image: np.ndarray) -> Sheet | None:
    """The sheet of paper in a photo, or None (no desk in view, or too little contrast to tell)."""
    gray = to_gray(image)
    height, width = gray.shape
    scale = WORK_SIDE / max(height, width)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    small = cv2.resize(gray, size, interpolation=cv2.INTER_AREA).astype(np.uint8)
    small = cv2.medianBlur(small, SMOOTH)  # a closing would join bright desk prints to the paper
    step = cv2.morphologyEx(small, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(
        (step <= EDGE_STEP).astype(np.uint8), connectivity=4
    )
    order = sorted(range(1, n), key=lambda i: -stats[i, cv2.CC_STAT_AREA])
    for i in order:
        if stats[i, cv2.CC_STAT_AREA] < MIN_SHARE * small.size:
            break
        hull = _sheet_hull(small, labels == i)
        if hull is None:
            continue
        hull = _full_size(hull, small.shape, scale, (height, width))
        paper = cv2.fillPoly(np.zeros((height, width), np.uint8), [hull], 1)
        band = max(1, round(BAND * width))
        edge = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band + 1, 2 * band + 1))
        inside = cv2.erode(paper, edge) > 0  # the photo border is not an edge: erode keeps it
        corners = cv2.approxPolyDP(hull, 0.01 * cv2.arcLength(hull, True), True)[:, 0, :]
        return Sheet([(int(x), int(y)) for x, y in corners], inside)
    return None
