"""Step 3b (#51): close nearly-closed shapes, so a box the user meant as cover becomes cover.

A hand-drawn box rarely closes: the last stroke stops a little short of the first, or overshoots.
Left as it is, the box is four walls with a door in one corner. This step looks at the parts that
came out as plain lines and, for the stroke ends that nearly meet, tries a bridge between them;
if the part is then a closed shape (same test as any other cover: `parts.classify`) the bridge
stays and the shape is a cover, otherwise nothing changes.

Small parts that are letters or symbols (markers) are never touched, and no bridge is tried
between ends further apart than `CLOSE_GAP`. Like the thresholds in `join.py` it is a share of the
image width (metres for the default 80 m wide map).
"""

import cv2
import numpy as np

from app.reader.join import End
from app.reader.parts import Marker, Part, Shape, classify

CLOSE_GAP = 0.02  # 1.6 m: ends of one part nearer than this may be closed into a shape
BRIDGE_PX = 3  # thickness of the bridge drawn between two ends


def close_open_shape(
    part: Part, ends: list[End], width: int, eps: float
) -> tuple[Part, Shape] | None:
    """The part with a bridge across its nearest closing gap, and the shape that makes.

    `ends` are the stroke ends of this part. None if no bridge turns it into a closed shape.
    """
    longest = CLOSE_GAP * width
    pairs = sorted(
        (
            (float(np.hypot(b.x - a.x, b.y - a.y)), a, b)
            for i, a in enumerate(ends)
            for b in ends[i + 1 :]
        ),
        key=lambda pair: pair[0],
    )
    for d, a, b in pairs:
        if d > longest:
            break
        canvas = part.mask.astype(np.uint8)
        cv2.line(canvas, (a.x, a.y), (b.x, b.y), 1, BRIDGE_PX)
        mask = canvas > 0
        x, y, w, h = cv2.boundingRect(canvas)
        closed = Part(mask, int(x), int(y), int(w), int(h))
        found = classify(closed, width, eps)
        if isinstance(found, Shape):
            return closed, found
        if isinstance(found, Marker):  # a letter or symbol, not a box: stop
            return None
    return None
