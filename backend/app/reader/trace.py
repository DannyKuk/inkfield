"""Step 4: lines. Skeleton of a stroke part -> paths -> straight segments (Douglas-Peucker).

Port of `trace_paths` and the skeleton loop from docs/spikes/2026-11-sketch3d/codetrace.py.
Everything here is in pixels: (x, y) with y down.
"""

import cv2
import numpy as np
from skimage.morphology import skeletonize

Pixel = tuple[int, int]  # (row, col) inside the skeleton walk
Segment = tuple[tuple[float, float], tuple[float, float]]  # ((x1, y1), (x2, y2)) in pixels


def trace_paths(skel: np.ndarray) -> list[list[Pixel]]:
    """Walk the 1-px skeleton from node to node (nodes = ends, junctions); loops are walked too."""
    ys, xs = np.nonzero(skel)
    pix = set(zip(ys.tolist(), xs.tolist(), strict=True))

    def neighbours(p: Pixel) -> list[Pixel]:
        found = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                q = (p[0] + dy, p[1] + dx)
                if (dy or dx) and q in pix:
                    found.append(q)
        return found

    nbs = {p: neighbours(p) for p in pix}
    nodes = {p for p, n in nbs.items() if len(n) != 2}
    used: set[frozenset[Pixel]] = set()
    paths: list[list[Pixel]] = []

    def walk(a: Pixel, b: Pixel) -> list[Pixel]:
        path, prev, cur = [a, b], a, b
        while cur not in nodes:
            nxt = [q for q in nbs[cur] if q != prev and frozenset((cur, q)) not in used]
            if not nxt:
                break
            used.add(frozenset((cur, nxt[0])))
            prev, cur = cur, nxt[0]
            path.append(cur)
            if cur == a:
                break
        return path

    for a in [*nodes, *pix]:  # the second pass catches pure loops
        for b in nbs[a]:
            edge = frozenset((a, b))
            if edge in used:
                continue
            used.add(edge)
            paths.append(walk(a, b))
    return paths


def straighten(path: list[Pixel], eps: float) -> list[tuple[int, int]]:
    """Douglas-Peucker: the corner points (x, y) of a path, keeping it within `eps` px."""
    pts = np.array([[c, r] for r, c in path], np.int32).reshape(-1, 1, 2)
    return [(int(x), int(y)) for x, y in cv2.approxPolyDP(pts, eps, False)[:, 0, :]]


def trace_segments(part: np.ndarray, min_path_px: int, eps: float) -> list[Segment]:
    """Straight wall segments (pixels) along the strokes of one connected part (boolean mask)."""
    segments: list[Segment] = []
    for path in trace_paths(skeletonize(part)):
        if len(path) < min_path_px:  # spur from skeletonising a thick stroke
            continue
        corners = straighten(path, eps)
        segments += [
            ((float(x1), float(y1)), (float(x2), float(y2)))
            for (x1, y1), (x2, y2) in zip(corners[:-1], corners[1:], strict=True)
        ]
    return segments
