"""Find the sheet of paper in a photo, so ink on the desk or on the paper's edge is not map.
The sheet is a big smooth region; every side of it steps down to a darker desk that runs on to the
photo border. A drawn line or a shadow has paper beyond it, so neither is taken for the edge."""

from dataclasses import dataclass

import cv2
import numpy as np

from app.reader.ink import drop_small, speck_px, to_gray
from app.reader.parts import MARKER_MAX

WORK_SIDE = 400  # px: the sheet is looked for in a copy this size
SMOOTH = 5  # px in that copy: a median this wide erases pen strokes
EDGE_STEP = 15  # grey levels between neighbours: a steeper step is an edge
MIN_SHARE = 0.25  # the sheet covers at least this share of the photo
SOLID = 0.9  # and desk reaches into no more than the rest of its convex outline
RING = 0.04  # of the copy's longest side: the strips inside and outside each side compared
DESK_STEP = 30  # grey levels: the desk outside is at least this much darker than the paper
DESK_REACH = 0.5  # share of the strip outside a side that must reach the photo border (desk)
SIDE_TOL = 0.01  # of the outline's length: how far a side may bend and still be one side
GROW_ROUNDS = 3  # times a sheet may take in shaded paper beyond one of its sides
BAND = 0.005  # of the sheet's shorter side, at least 2 px of the copy: ink this far in is edge

Box = tuple[int, int, int, int]  # left, top, right, bottom (px)


@dataclass(frozen=True)
class Sheet:
    outline: list[tuple[int, int]]  # corners of the paper, px
    inside: np.ndarray  # boolean, image-sized: where ink counts (the paper minus its edge)
    rim: np.ndarray  # boolean, image-sized: the paper's edge band left out of `inside`
    reach: int  # px: the rim's width

    def keep(self, ink: np.ndarray) -> np.ndarray:
        """The ink on the sheet. A piece cut at the rim gets its own ink in the rim back (all of a
        stroke that stays on the paper, else what lies within the rim's width of the piece), unless
        it is small and more of it was cut off than kept (a stub of the paper's edge)."""
        height, width = ink.shape
        kept = drop_small(ink & self.inside, speck_px(width))
        cut = ink & ~kept
        _, labels, stats, _ = cv2.connectedComponentsWithStats(
            kept.astype(np.uint8), connectivity=8
        )
        _, cut_labels = cv2.connectedComponents(cut.astype(np.uint8), connectivity=8)
        off_sheet = set(np.unique(cut_labels[cut & ~(self.rim | self.inside)]).tolist())
        whole: set[int] = set()  # cut strokes that stay on the paper: given back entire
        touching = cv2.dilate(cut.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * self.reach + 1,) * 2)
        result = kept.copy()
        for i in np.unique(labels[touching & kept]):
            if i == 0:
                continue
            x, y, w, h = stats[i, :4]
            m = self.reach + 1
            x0, y0, x1, y1 = (
                max(0, x - m),
                max(0, y - m),
                min(width, x + w + m),
                min(height, y + h + m),
            )
            piece = (labels[y0:y1, x0:x1] == i).astype(np.uint8)
            local = cut_labels[y0:y1, x0:x1]
            own = np.unique(local[cv2.dilate(piece, np.ones((3, 3), np.uint8)) > 0])
            lost = np.isin(local, own[own > 0]) & (cv2.dilate(piece, disc) > 0)
            if max(w, h) < MARKER_MAX * width and lost.sum() > piece.sum():
                result[y0:y1, x0:x1] &= piece == 0
            else:
                result[y0:y1, x0:x1] |= lost & self.rim[y0:y1, x0:x1]
                whole |= {int(c) for c in own if c > 0 and c not in off_sheet}
        if whole:
            result |= np.isin(cut_labels, list(whole)) & self.rim
        return result


def ink_boxes(ink: np.ndarray) -> list[Box]:
    """Bounding boxes of the connected parts of an ink mask."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    return [(int(x), int(y), int(x + w), int(y + h)) for x, y, w, h, _ in stats[1:n]]


def _outline(region: np.ndarray) -> np.ndarray:
    """Convex outline of a region."""
    grown = cv2.dilate(region.astype(np.uint8), np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(grown, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return cv2.convexHull(np.concatenate(contours))


def _on_border(p: np.ndarray, h: int, w: int) -> tuple[bool, bool, bool, bool]:
    return p[0] <= 1, p[1] <= 1, p[0] >= w - 2, p[1] >= h - 2


def _sides(small, labels, reaches, hull, paper) -> set[int] | None:
    """Check each side of the outline that is not the photo border. None: not a sheet; else the
    regions beyond sides that are not desk (empty: every side is desk)."""
    h, w = small.shape
    r = max(2, round(RING * max(h, w)))
    mask = cv2.fillPoly(np.zeros((h, w), np.uint8), [hull], 1) > 0
    kernel = np.ones((2 * r + 1, 2 * r + 1), np.uint8)
    outer = (cv2.dilate(mask.astype(np.uint8), kernel) > 0) & ~mask
    inner = mask & ~(cv2.erode(mask.astype(np.uint8), kernel) > 0)
    corners = cv2.approxPolyDP(hull, SIDE_TOL * cv2.arcLength(hull, True), True)[:, 0, :]
    beyond: set[int] = set()
    desk_sides = 0
    for a, b in zip(corners, np.roll(corners, -1, axis=0), strict=True):
        if any(x and y for x, y in zip(_on_border(a, h, w), _on_border(b, h, w), strict=True)):
            continue  # along the photo border
        band = cv2.line(
            np.zeros((h, w), np.uint8), tuple(map(int, a)), tuple(map(int, b)), 1, 2 * r + 1
        )
        out, ins = outer & (band > 0), inner & (band > 0)
        if (ins & paper).sum() >= r * r:  # the step from the paper, not from desk reaching in
            ins &= paper
        if out.sum() < r * r:
            continue  # a short side: too little to judge
        regions = labels[out]
        regions = regions[regions > 0]
        desk = regions.size > 0 and reaches[regions].mean() >= DESK_REACH
        if desk and np.median(small[ins]) - np.median(small[out]) >= DESK_STEP:
            desk_sides += 1
        elif not desk and regions.size:
            beyond |= {int(i) for i in np.unique(regions) if not reaches[i]}
        else:
            return None
    if desk_sides == 0:
        return None  # no desk in view: a tight crop or a digital sketch
    return beyond


def _sheet_hull(small, labels, reaches, first: int) -> tuple[np.ndarray, np.ndarray] | None:
    """The outline of the sheet grown from region `first`, and the desk reaching into it (a
    notch); or None. The rest of the outline is paper, shaded or not."""
    members = {first}
    for _ in range(GROW_ROUNDS + 1):
        hull = _outline(np.isin(labels, list(members)))
        inside = cv2.fillPoly(np.zeros(small.shape, np.uint8), [hull], 1) > 0
        desk = reaches.copy()
        desk[list(members)] = False
        notches = desk[labels] & inside
        if notches.sum() > (1 - SOLID) * inside.sum():
            return None
        beyond = _sides(small, labels, reaches, hull, np.isin(labels, list(members)))
        if beyond is None:
            return None
        if not beyond:
            return hull, notches
        members |= beyond  # shaded paper beyond a shadow's edge: still the sheet
    return None


def _full_size(hull: np.ndarray, small: tuple[int, ...], scale: float, full: tuple[int, int]):
    """The outline in photo pixels; a corner on the copy's border stays on the photo's border."""
    points = np.round(hull[:, 0, :] / scale).astype(np.int32)
    for axis in (0, 1):
        on_border = hull[:, 0, axis] >= small[1 - axis] - 1
        points[on_border, axis] = full[1 - axis] - 1
    return points.reshape(-1, 1, 2)


def find_sheet(image: np.ndarray) -> Sheet | None:
    """The sheet of paper in a photo, or None when unsure (no desk in view, too little contrast)."""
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
    x, y, w, h = (stats[:, i] for i in range(4))
    reaches = (x == 0) | (y == 0) | (x + w == size[0]) | (y + h == size[1])
    reaches[0] = False
    big = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= MIN_SHARE * small.size]
    found = [f for f in (_sheet_hull(small, labels, reaches, i) for i in big) if f is not None]
    if len(found) != 1:  # two bright regions (say, a white desk beside the paper): can't tell
        return None
    hull_small, notches = found[0]
    hull = _full_size(hull_small, small.shape, scale, (height, width))
    paper = cv2.fillPoly(np.zeros((height, width), np.uint8), [hull], 1)
    desk = cv2.dilate(notches.astype(np.uint8), np.ones((5, 5), np.uint8))  # and its step
    paper &= cv2.resize(1 - desk, (width, height), interpolation=cv2.INTER_NEAREST)
    (_, (side_a, side_b), _) = cv2.minAreaRect(hull)
    band = max(1, round(max(BAND * min(side_a, side_b), 2 / scale)))  # the copy is this coarse
    edge = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band + 1, 2 * band + 1))
    inside = cv2.erode(paper, edge) > 0  # the photo border is not an edge: erode keeps it
    coarse = max(1, round(1 / scale))  # the outline may lie one copy pixel inside the paper
    grown = cv2.dilate(paper, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * coarse + 1,) * 2))
    corners = cv2.approxPolyDP(hull, 0.01 * cv2.arcLength(hull, True), True)[:, 0, :]
    outline = [(int(x), int(y)) for x, y in corners]
    return Sheet(outline, inside, (grown > 0) & ~inside, band + coarse)
