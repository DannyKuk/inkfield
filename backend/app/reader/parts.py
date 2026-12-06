"""Connected parts of the ink, and what each is: a marker blob, a closed shape (cover) or lines."""

from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np

# Size limits as a fraction of the image width.
MARKER_MAX = 0.06  # a part smaller than this, without a roomy inside, is a letter or symbol
SHAPE_MAX = 0.25  # a closed shape larger than this is not a cover block
LOW_COVER_MAX = 0.09  # smaller closed shapes are low cover, larger are full cover
ROOMY = 0.3  # the inside must fill this share of the bounding box to count as a closed shape
LETTER_ROOMY = 0.35  # ... and a small part with a roomier inside than this is not a letter
CUTOUT_MAX = 0.10  # a part smaller than this may be a letter: it is cut out for the letter question
MARKER_OF_DRAWING = 0.09  # the marker limit as a share of the drawing's long side, if larger
MARKER_CAP = 0.09  # ... but never over this share of the width: a blob must stay under the cutout
SPECK = 0.015  # parts under this share of the width (dust, a nick) are not the drawing
SECOND_LOOP = 0.05  # of the bounding box: a small shape with a second loop this big ...
LOOPS_FILL = 0.65  # ... whose loops fill less of its box than this is a symbol (a B), not a cover
PIECE_INSIDE = 0.5  # a marker piece whose box lies at least this share inside a bigger marker's,
PIECE_GAP = 0.25  # ... whose ink is within this share of the bigger one's long side,
PIECE_THIN = 0.4  # ... and whose turned box is at most this wide per length joins it (a B's stem)


@dataclass(frozen=True)
class Part:
    mask: np.ndarray  # boolean, image-sized
    x: int
    y: int
    w: int
    h: int  # bounding box, px


@dataclass(frozen=True)
class Marker:
    """A small unlabelled blob: centre and radius in pixels."""

    x: float
    y: float
    r: float


@dataclass(frozen=True)
class Shape:
    """A closed shape: outline corners (x, y) in pixels, and its height class."""

    points: list[tuple[int, int]]
    height: str
    outline: np.ndarray  # the contour as an OpenCV array, to cut it out of the part


def gap_px(width: int) -> int:
    """Pen gaps up to this size are closed; real door gaps are wider."""
    return max(3, width // 200)


def tolerance_px(width: int) -> float:
    """Douglas-Peucker tolerance: how wobbly a line may be and still count as straight."""
    return max(2.0, width / 160)


def close_pen_gaps(ink: np.ndarray) -> np.ndarray:
    gap = gap_px(ink.shape[1])
    kernel = np.ones((gap, gap), np.uint8)
    return cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, kernel) > 0


def connected_parts(mask: np.ndarray) -> list[Part]:
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return [
        Part(labels == i, int(x), int(y), int(w), int(h))
        for i, (x, y, w, h, _area) in ((i, stats[i]) for i in range(1, n))
    ]


def touches_edge(part: Part, width: int, height: int) -> bool:
    """A part touching the photo edge is desk or paper edge, not map."""
    return (
        part.x <= 1 or part.y <= 1 or part.x + part.w >= width - 2 or part.y + part.h >= height - 2
    )


def _holes(part: Part) -> list[np.ndarray]:
    contours, hierarchy = cv2.findContours(
        part.mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE
    )
    return [c for c, hh in zip(contours, hierarchy[0], strict=True) if hh[3] != -1]


def hole_share(part: Part) -> float:
    """The biggest loop's area as a share of the part's box."""
    biggest = max((cv2.contourArea(c) for c in _holes(part)), default=0.0)
    return biggest / (part.w * part.h)


def _corners(outline: np.ndarray, eps: float) -> np.ndarray | None:
    """Corners of a closed outline. A tiny loop collapses to under 3 corners at the page's
    tolerance, so retry with a finer one; None if even that leaves no polygon."""
    for tolerance in (eps, eps / 2, eps / 4, 1.0):
        corners = cv2.approxPolyDP(outline, tolerance, True)[:, 0, :]
        if len(corners) >= 3:
            return corners
    return None


def marker_max(parts: list[Part], width: int) -> float:
    """The marker size limit as a share of the width: `MARKER_MAX`, or more when the drawing is
    large in the photo, so a photo taken closer reads its letters as letters."""
    boxes = [p for p in parts if max(p.w, p.h) >= SPECK * width]
    if not boxes:
        return MARKER_MAX
    reach = max(
        max(p.x + p.w for p in boxes) - min(p.x for p in boxes),
        max(p.y + p.h for p in boxes) - min(p.y for p in boxes),
    )
    return min(MARKER_CAP, max(MARKER_MAX, MARKER_OF_DRAWING * reach / width))


def classify(
    part: Part, width: int, eps: float, symbols: bool = True, marker_limit: float = MARKER_MAX
) -> Marker | Shape | None:
    """Marker candidate, closed shape, or None (the part is just lines). Without `symbols`, never
    a marker: what the part is if it is not a letter."""
    size = max(part.w, part.h) / width
    holes = _holes(part)
    biggest_hole = max((cv2.contourArea(c) for c in holes), default=0.0)
    box = part.w * part.h
    if symbols and size < marker_limit and biggest_hole < LETTER_ROOMY * box:
        return Marker(part.x + part.w / 2, part.y + part.h / 2, max(part.w, part.h) / 2)
    if size < SHAPE_MAX and biggest_hole > ROOMY * box:
        loops = sorted((cv2.contourArea(c) for c in holes), reverse=True)
        if (
            symbols
            and size < CUTOUT_MAX
            and len(loops) > 1
            and loops[1] > SECOND_LOOP * box
            and sum(loops) < LOOPS_FILL * box  # a box with a line across still fills its box
        ):
            return Marker(part.x + part.w / 2, part.y + part.h / 2, max(part.w, part.h) / 2)
        outline = max(holes, key=cv2.contourArea)
        corners = _corners(outline, eps)
        if corners is None:  # too small to keep as a shape: leave it to the line tracer
            return None
        return Shape(
            [(int(x), int(y)) for x, y in corners],
            "low" if size < LOW_COVER_MAX else "full",
            outline,
        )
    return None


def join_letter_pieces(
    parts: list[tuple[Part, bool]],
    width: int,
    eps: float,
    marker_limit: float = MARKER_MAX,
    closes: Callable[[Part], bool] = lambda part: False,
) -> list[tuple[Part, bool]]:
    """Each thin marker stroke nested in a bigger marker's box joined to the nearest, as one blob.

    `closes` says a part would be closed into a cover: that is no marker blob. A joined blob is
    not closed afterwards: a letter's stroke may end next to its bowl."""
    small = [
        i
        for i, (p, on_wall) in enumerate(parts)
        if max(p.w, p.h) < CUTOUT_MAX * width
        and (on_wall or isinstance(classify(p, width, eps, marker_limit=marker_limit), Marker))
    ]
    shut: dict[int, bool] = {}

    def blob(i: int) -> bool:
        if i not in shut:
            shut[i] = not parts[i][1] and closes(parts[i][0])
        return not shut[i]

    near: dict[int, list[tuple[float, int]]] = {}  # piece: (ink gap, bigger part) it could join
    for n, i in enumerate(small):
        for j in small[n + 1 :]:
            a, b = parts[i][0], parts[j][0]
            big, piece = (i, j) if max(a.w, a.h) >= max(b.w, b.h) else (j, i)
            gap = piece_gap(parts[piece][0], parts[big][0])
            if gap is not None and blob(big) and blob(piece):
                near.setdefault(piece, []).append((gap, big))
    parents = {big for found in near.values() for _, big in found}
    groups: dict[int, list[int]] = {}
    for piece, found in near.items():
        if piece not in parents:  # no chains: a piece joins its nearest letter, a letter nothing
            groups.setdefault(min(found)[1], []).append(piece)
    out, gone = list(parts), set()
    for top, pieces in groups.items():
        members = [top, *pieces]
        mask = np.logical_or.reduce([parts[i][0].mask for i in members])
        x, y, w, h = cv2.boundingRect(mask.astype(np.uint8))
        part = Part(mask, x, y, w, h)
        if isinstance(classify(part, width, eps, marker_limit=marker_limit), Marker):
            out[top] = (part, True)
            gone |= set(members) - {top}
    return [item for i, item in enumerate(out) if i not in gone]


def piece_gap(piece: Part, big: Part) -> float | None:
    """The ink gap, px, when the piece's box lies mostly in the big one's, it is one thin stroke
    and its ink is near; else None."""
    x0, y0 = max(piece.x, big.x), max(piece.y, big.y)
    x1, y1 = min(piece.x + piece.w, big.x + big.w), min(piece.y + piece.h, big.y + big.h)
    if max(0, x1 - x0) * max(0, y1 - y0) < PIECE_INSIDE * piece.w * piece.h:
        return None
    ys, xs = np.nonzero(piece.mask[piece.y : piece.y + piece.h, piece.x : piece.x + piece.w])
    _, sides, _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
    if (min(sides) + 1) > PIECE_THIN * (max(sides) + 1):
        return None
    size = max(big.w, big.h)
    reach = int(np.ceil(PIECE_GAP * size)) + 1
    wy = slice(max(0, min(piece.y, big.y) - reach), max(piece.y + piece.h, big.y + big.h) + reach)
    wx = slice(max(0, min(piece.x, big.x) - reach), max(piece.x + piece.w, big.x + big.w) + reach)
    away = cv2.distanceTransform((~big.mask[wy, wx]).astype(np.uint8), cv2.DIST_L2, 5)
    gap = float(away[piece.mask[wy, wx]].min())
    return gap if gap <= PIECE_GAP * size else None


def without_outline(part: Part, shape: Shape, gap: int) -> np.ndarray:
    """The part with the closed shape's outline cut away; a wall touching it stays."""
    canvas = np.zeros(part.mask.shape, np.uint8)
    ring = cv2.drawContours(canvas, [shape.outline], -1, 1, gap * 3)
    return part.mask & ~(cv2.dilate(ring, np.ones((3, 3), np.uint8)).astype(bool))
