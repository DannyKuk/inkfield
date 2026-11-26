"""Split a letter off the wall it touches (a long straight run of strokes), so it is cut out."""

import cv2
import numpy as np
from skimage.morphology import skeletonize

from app.reader.ink import speck_px
from app.reader.join import DIRECTION_REACH, MIN_DIRECTION_PX, stroke_ends
from app.reader.parts import CUTOUT_MAX, Part, Shape, classify, connected_parts
from app.reader.trace import loop_corners, straighten, trace_paths

RUN_ANGLE = 15.0  # degrees: strokes meeting at a junction this straight are one wall
JUNCTION_PX = 3  # stroke pieces whose ends are this close meet at a junction
LETTER_ENDS = 3  # a letter has a loop or at least this many stroke ends; a wall stub has two
CUT_PX = 3  # a letter is cut off this far beyond the wall's stroke; its foot then goes up to it

Pixel = tuple[int, int]  # (row, col)


def _pieces(path: list[Pixel], eps: float) -> list[list[Pixel]]:
    """The path cut at its corners: one list of pixels per straight piece."""
    if len(path) > 3 and path[0] == path[-1]:
        corners = loop_corners(path, eps, junction=True)
    else:
        corners = straighten(path, eps)
    pieces, start, i = [], 0, 0
    for x, y in corners[1:]:
        while i < len(path) - 1 and path[i] != (y, x):
            i += 1
        if i > start:
            pieces.append(path[start : i + 1])
        start = i
    return pieces


def _wall_pixels(skel: np.ndarray, length: float, eps: float) -> np.ndarray:
    """Skeleton pixels on straight runs at least `length` long, joined across junctions."""
    pieces = [p for path in trace_paths(skel) for p in _pieces(path, eps)]
    ends = np.array([[*p[0], *p[-1]] for p in pieces], float).reshape(-1, 2, 2)  # (row, col)
    vec = ends[:, 1] - ends[:, 0]
    norm = np.maximum(np.hypot(vec[:, 0], vec[:, 1]), 1e-9)
    unit = vec / norm[:, None]
    parent = list(range(len(pieces)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def off_line(i: int, j: int) -> float:
        rel = ends[j] - ends[i][0]
        return float(np.abs(rel[:, 0] * unit[i][1] - rel[:, 1] * unit[i][0]).max())

    gaps = np.linalg.norm(ends[:, None, :, None] - ends[None, :, None], axis=-1).min(axis=(2, 3))
    straight = np.abs(unit @ unit.T) >= np.cos(np.radians(RUN_ANGLE))
    for i, j in zip(*np.nonzero(np.triu((gaps <= JUNCTION_PX) & straight, 1)), strict=True):
        if off_line(i, j) <= eps and off_line(j, i) <= eps:
            parent[root(int(i))] = root(int(j))
    groups: dict[int, list[int]] = {}
    for i in range(len(pieces)):
        groups.setdefault(root(i), []).append(i)
    wall = np.zeros(skel.shape, bool)
    for members in groups.values():
        u = unit[max(members, key=lambda i: norm[i])]
        along = ends[members].reshape(-1, 2) @ u
        if along.max() - along.min() >= length:
            for i in members:
                rows, cols = zip(*pieces[i], strict=True)
                wall[rows, cols] = True
    return wall


def _grow(mask: np.ndarray, px: int) -> np.ndarray:
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1,) * 2)
    return cv2.dilate(mask.astype(np.uint8), disc) > 0


def is_letter(mask: np.ndarray, width: int, eps: float) -> bool:
    """A piece of ink (a tight crop) that may be a letter: no cover, and a loop or 3+ ends."""
    h, w = mask.shape
    if max(w, h) >= CUTOUT_MAX * width:
        return False
    m = 2
    crop = np.pad(mask, m)
    if isinstance(classify(Part(crop, m, m, w, h), width, eps), Shape):
        return False
    _, hierarchy = cv2.findContours(crop.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if any(hh[3] != -1 for hh in hierarchy[0]):  # a loop, as in A and B
        return True
    reach = max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width))
    return len(stroke_ends(crop, reach)) >= LETTER_ENDS  # an X; a short wall or a corner has two


def split_letters(part: Part, width: int, eps: float) -> list[Part]:
    """The part, or its walls and each letter that touches them as separate parts."""
    if max(part.w, part.h) < CUTOUT_MAX * width:
        return [part]
    m = 2
    y0, x0 = max(0, part.y - m), max(0, part.x - m)
    mask = part.mask[y0 : part.y + part.h + m, x0 : part.x + part.w + m]
    skel = skeletonize(mask)
    wall = _wall_pixels(skel, CUTOUT_MAX * width, eps)
    if not wall.any():
        return [part]
    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3)
    half = max(1, round(float(np.median(dist[skel]))) - 1)  # the wall's stroke either side
    off = (mask & ~_grow(wall, half + CUT_PX)).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(off, connectivity=8)
    found = np.zeros(mask.shape, bool)
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < speck_px(width) or max(w, h) >= CUTOUT_MAX * width:
            continue
        if is_letter(labels[y : y + h, x : x + w] == i, width, eps):
            found |= labels == i
    if not found.any():
        return [part]
    foot = found | (_grow(found, CUT_PX + 1) & mask & ~_grow(wall, half))  # up to the wall
    _, labels = cv2.connectedComponents(foot.astype(np.uint8), connectivity=8)
    found = np.isin(labels, np.unique(labels[found]))  # no loose bits of the wall's stroke
    letters = np.zeros(part.mask.shape, bool)
    letters[y0 : y0 + mask.shape[0], x0 : x0 + mask.shape[1]] = found
    return connected_parts(part.mask & ~letters) + connected_parts(letters)
