"""Join the dashes of a broken pencil line, so faint walls do not become fake doors.

Two stroke ends that face each other are bridged when they are at most `SAFE_GAP` apart, or at most
`FAINT_BRIDGE_MAX` apart with faint pencil along the line between them. Blank paper is a door and
stays open. Distances are shares of the image width (metres are for an 80 m wide map).
"""

from dataclasses import dataclass

import cv2
import numpy as np
from scipy import ndimage
from skimage.morphology import skeletonize

SAFE_GAP = 0.0125  # 1 m: bridged without evidence
DOOR_GAP = 0.025  # 2 m: blank paper this wide is a door
FAINT_BRIDGE_MAX = 0.10  # 8 m: the longest gap bridged, and only along faint pencil
ANGLE_MAX = 20.0  # degrees a stroke end may point away from the other end
FAINT_COVERAGE = 0.8  # share of the line between two ends that must lie on faint pencil
FAINT_BAND = 3  # px either side of the line searched for faint pencil
DIRECTION_REACH = 0.0133  # how far back along a stroke its direction is measured (1 m)
MIN_DIRECTION_PX = 5  # a stroke end shorter than this has no usable direction

Point = tuple[float, float]


@dataclass(frozen=True)
class End:
    """A stroke end: its pixel and the unit vector pointing out of the stroke."""

    x: int
    y: int
    dx: float
    dy: float


def _neighbours(skel: np.ndarray) -> np.ndarray:
    return ndimage.convolve(skel.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - 1


def stroke_ends(ink: np.ndarray, reach: int) -> list[End]:
    """The free ends of the skeleton of `ink`, with the direction each stroke is heading."""
    skel = skeletonize(ink)
    height, width = skel.shape
    ends = np.argwhere(skel & (_neighbours(skel) == 1))
    found = []
    for y, x in ends:
        # the average of the last `reach` steps is where the stroke came from; the way out is away
        seen = {(int(y), int(x))}
        frontier = [(int(y), int(x))]
        for _ in range(reach):
            nxt = []
            for cy, cx in frontier:
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        q = (cy + dy, cx + dx)
                        if q not in seen and 0 <= q[0] < height and 0 <= q[1] < width and skel[q]:
                            seen.add(q)
                            nxt.append(q)
            if not nxt:
                break
            frontier = nxt
        if len(seen) < MIN_DIRECTION_PX:
            continue
        cy, cx = np.mean(list(seen), axis=0)
        vx, vy = x - cx, y - cy
        norm = float(np.hypot(vx, vy))
        if norm < 1e-6:
            continue
        found.append(End(int(x), int(y), vx / norm, vy / norm))
    return found


def _faces(a: End, b: End, cos_max: float) -> bool:
    """True if both ends point at each other, within the angle limit."""
    vx, vy = b.x - a.x, b.y - a.y
    d = float(np.hypot(vx, vy))
    ux, uy = vx / d, vy / d
    return a.dx * ux + a.dy * uy >= cos_max and -(b.dx * ux + b.dy * uy) >= cos_max


def _on_faint_pencil(faint_near: np.ndarray, a: End, b: End) -> bool:
    """True if faint pencil lies along `FAINT_COVERAGE` of the line a-b."""
    n = int(max(abs(b.x - a.x), abs(b.y - a.y))) + 1
    xs = np.rint(np.linspace(a.x, b.x, n)).astype(int)
    ys = np.rint(np.linspace(a.y, b.y, n)).astype(int)
    return float(faint_near[ys, xs].mean()) >= FAINT_COVERAGE


def find_bridges(ink: np.ndarray, faint: np.ndarray) -> list[tuple[Point, Point]]:
    """Bridges between facing stroke ends, as pixel pairs, within one stroke part or across."""
    width = ink.shape[1]
    ends = stroke_ends(ink, max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width)))
    safe, longest = SAFE_GAP * width, FAINT_BRIDGE_MAX * width
    cos_max = float(np.cos(np.radians(ANGLE_MAX)))
    faint_near = ndimage.maximum_filter(faint, size=FAINT_BAND * 2 + 1)
    candidates = []
    for i, a in enumerate(ends):
        for b in ends[i + 1 :]:
            d = float(np.hypot(b.x - a.x, b.y - a.y))
            if d < 1 or d > longest or not _faces(a, b, cos_max):
                continue
            if d <= safe or _on_faint_pencil(faint_near, a, b):
                candidates.append((d, a, b))
    bridges: list[tuple[Point, Point]] = []
    used: set[tuple[int, int]] = set()  # one bridge per end, nearest pair first
    for _, a, b in sorted(candidates, key=lambda c: c[0]):
        if (a.x, a.y) in used or (b.x, b.y) in used:
            continue
        used.update({(a.x, a.y), (b.x, b.y)})
        bridges.append(((float(a.x), float(a.y)), (float(b.x), float(b.y))))
    return bridges


def join_dashed_lines(
    ink: np.ndarray, faint: np.ndarray
) -> tuple[np.ndarray, list[tuple[Point, Point]]]:
    """`ink` with a thin bridge drawn across every break of a dashed line, and the bridges."""
    bridges = find_bridges(ink, faint)
    canvas = np.zeros(ink.shape, np.uint8)
    for (x1, y1), (x2, y2) in bridges:
        cv2.line(canvas, (int(x1), int(y1)), (int(x2), int(y2)), 1, 3)
    return ink | (canvas > 0), bridges
