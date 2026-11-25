"""Close nearly-closed boxes into covers: bridge a small corner gap in a small box.

Doors, rooms and open letters are left alone. Distances are shares of the image width.
"""

import cv2
import numpy as np

from app.reader.join import End
from app.reader.parts import Part, Shape, classify

CLOSE_GAP = 0.0125  # 1 m: the widest gap closed
CLOSE_GAP_SHARE = 0.4  # ... and at most this share of the box's longest side
CLOSE_SHAPE_MAX = 0.10  # 8 m: the largest box closed; bigger shapes are rooms
MAX_PARALLEL = 0.6  # |cos| of the angle between the ends: a corner gap is not parallel (C, U)
BRIDGE_PX = 3

Point = tuple[float, float]


def close_open_shape(
    part: Part, ends: list[End], width: int, eps: float
) -> tuple[Part, Shape, tuple[Point, Point]] | None:
    """The part with its nearest corner gap bridged, the shape that makes, and the bridge."""
    pairs = sorted(
        (
            (float(np.hypot(b.x - a.x, b.y - a.y)), a, b)
            for i, a in enumerate(ends)
            for b in ends[i + 1 :]
        ),
        key=lambda pair: pair[0],
    )
    for d, a, b in pairs:
        if d > CLOSE_GAP * width:
            break
        if abs(a.dx * b.dx + a.dy * b.dy) > MAX_PARALLEL:
            continue
        canvas = part.mask.astype(np.uint8)
        cv2.line(canvas, (a.x, a.y), (b.x, b.y), 1, BRIDGE_PX)
        x, y, w, h = cv2.boundingRect(canvas)
        closed = Part(canvas > 0, int(x), int(y), int(w), int(h))
        found = classify(closed, width, eps)
        if not isinstance(found, Shape):
            continue
        side = max(cv2.boundingRect(found.outline)[2:])
        if side <= CLOSE_SHAPE_MAX * width and d <= CLOSE_GAP_SHARE * side:
            return closed, found, ((float(a.x), float(a.y)), (float(b.x), float(b.y)))
    return None
