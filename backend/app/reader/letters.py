"""Split a letter off the wall it touches (a long run of strokes), so it is cut out."""

from collections.abc import Sequence
from itertools import combinations

import cv2
import numpy as np
from scipy.spatial import cKDTree
from skimage.morphology import skeletonize

from app.reader.join import ANGLE_MAX, DIRECTION_REACH, MIN_DIRECTION_PX, stroke_ends
from app.reader.parts import (
    CUTOUT_MAX,
    MARKER_MAX,
    Marker,
    Part,
    classify,
    connected_parts,
    hole_share,
    piece_gap,
)
from app.reader.trace import loop_corners, straighten, trace_paths

WALL_MIN = 2**0.5  # times the marker limit: a run this long is no stroke of a marker-sized letter
JUNCTION_PX = 6  # stroke pieces whose ends are this close meet at a junction
CUT_PX = 3  # a letter is cut off this far beyond the wall's stroke
LETTER_MIN = 0.015  # of the width (1.2 m): a smaller bit of ink by a wall is a nick, not a letter
LETTER_ENDS = (3, 6)  # free stroke ends of a letter without a loop (X); more is hatching
LIFTED_ROOMY = 0.5  # with a lifted stroke inside, a loop up to this share of the box (an A's legs)

Pixel = tuple[int, int]  # (row, col)
Box = tuple[int, int, int, int]  # x, y, w, h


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


Run = tuple[np.ndarray, float, list[list[Pixel]]]  # direction, length along it, its pieces


def _runs(skel: np.ndarray, eps: float) -> list[Run]:
    """The skeleton's straight pieces joined end to end where they bend under `ANGLE_MAX`."""
    pieces = [p for path in trace_paths(skel) for p in _pieces(path, eps)]
    if not pieces:
        return []
    ends = np.array([[*p[0], *p[-1]] for p in pieces], float).reshape(-1, 2, 2)  # (row, col)
    vec = ends[:, 1] - ends[:, 0]
    norm = np.maximum(np.hypot(vec[:, 0], vec[:, 1]), 1e-9)
    unit = vec / norm[:, None]
    cos_min = float(np.cos(np.radians(ANGLE_MAX)))
    parent = list(range(len(pieces)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    pairs = cKDTree(ends.reshape(-1, 2)).query_pairs(JUNCTION_PX, output_type="ndarray")
    pairs = pairs[pairs[:, 0] // 2 != pairs[:, 1] // 2]
    straight = np.abs(np.einsum("ij,ij->i", unit[pairs[:, 0] // 2], unit[pairs[:, 1] // 2]))
    used: set[int] = set()  # each stroke end goes on into at most one piece: the straightest
    for k in np.argsort(-straight):
        a, b = (int(v) for v in pairs[k])
        if straight[k] < cos_min:  # bends more than a dashed line may
            break
        if a not in used and b not in used:
            used |= {a, b}
            parent[root(a // 2)] = root(b // 2)
    groups: dict[int, list[int]] = {}
    for i in range(len(pieces)):
        groups.setdefault(root(i), []).append(i)
    found = []
    for members in groups.values():
        u = unit[max(members, key=lambda i: norm[i])]
        along = ends[members].reshape(-1, 2) @ u
        found.append((u, float(along.max() - along.min()), [pieces[i] for i in members]))
    return found


def _wall_runs(found: list[Run], shape: tuple[int, ...], length: float) -> tuple[np.ndarray, dict]:
    """Skeleton pixels on runs at least `length` long, by run."""
    runs = np.zeros(shape, np.int32)
    directions = {}
    for u, span, pieces in found:
        if span >= length:
            directions[len(directions) + 1] = u
            for piece in pieces:
                rows, cols = zip(*piece, strict=True)
                runs[rows, cols] = len(directions)
    return runs, directions


def _grow(mask: np.ndarray, px: int) -> np.ndarray:
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1,) * 2)
    return cv2.dilate(mask.astype(np.uint8), disc) > 0


def _holes(mask: np.ndarray) -> bool:
    _, hierarchy = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    return hierarchy is not None and any(h[3] != -1 for h in hierarchy[0])


def _box_part(mask: np.ndarray) -> Part:
    ys, xs = np.nonzero(mask)
    x, y = int(xs.min()), int(ys.min())
    return Part(mask, x, y, int(xs.max()) - x + 1, int(ys.max()) - y + 1)


def _meets(a: Box, b: Box) -> bool:
    """Whether two boxes (x, y, w, h) overlap."""
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _box(p: Part) -> Box:
    return (p.x, p.y, p.w, p.h)


def _lifted(piece: Part, strokes: list[Part]) -> list[Part]:
    """The strokes that would join the piece as a letter's lifted stroke (a B's stem)."""
    size = max(piece.w, piece.h)
    return [s for s in strokes if max(s.w, s.h) <= size and piece_gap(s, piece) is not None]


def letter(
    piece, ink, runs, directions, half, width, eps, marker_limit, lifted=None
) -> np.ndarray | None:
    """The letter (with its foot) in a piece of ink cut off the walls, or None. `lifted` are its
    strokes drawn apart from it: they count, but are not returned."""
    lifted = np.zeros_like(piece) if lifted is None else lifted
    ink = ink | lifted
    wall = runs > 0
    core = _grow(wall, half) & ink  # the wall's own stroke
    near = _grow(wall, half + CUT_PX + 2)
    contact = runs * _grow(piece, half + CUT_PX + 2)
    py, px = (float(v.mean()) for v in np.nonzero(piece))
    sides = []  # from the piece's middle towards each wall it touches
    for r in np.unique(contact[contact > 0]):
        ys, xs = np.nonzero(contact == r)
        v = np.array([ys.mean() - py, xs.mean() - px])
        sides.append((v / max(float(np.hypot(*v)), 1e-9), directions[r]))
    if any(a @ b < -0.5 for (a, _), (b, _) in combinations(sides, 2)):
        return None  # strokes joining walls on opposite sides: a crate's cross, a brace
    grown = piece | (_grow(piece, CUT_PX + 1) & ink & ~core)
    _, labels = cv2.connectedComponents(grown.astype(np.uint8), connectivity=8)
    foot = np.isin(labels, np.unique(labels[piece]))  # up to the wall's stroke
    ys, xs = np.nonzero(foot | lifted)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    m = CUT_PX + half + 1
    level = any(abs(u[1]) > abs(u[0]) for _, u in sides)  # a wall across: reach up or down to it
    upright = any(abs(u[0]) >= abs(u[1]) for _, u in sides)
    under = np.zeros_like(ink)
    under[
        max(0, y0 - m * level) : y1 + m * level + 1, max(0, x0 - m * upright) : x1 + m * upright + 1
    ] = True
    closed = foot | lifted | (ink & near & under)  # with the stretch of wall it stands on
    ys, xs = np.nonzero(closed)
    box = np.pad(closed[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1], 2)
    size = Part(box, 2, 2, int(x1 - x0 + 1), int(y1 - y0 + 1))  # the wall closes, it adds no size
    if lifted.any():  # a stroke inside a loop leaves its area whole: an A's legs on a floor
        if max(size.w, size.h) >= marker_limit * width or hole_share(size) > LIFTED_ROOMY:
            return None
    elif not isinstance(classify(size, width, eps, marker_limit=marker_limit), Marker):
        return None
    reach = max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width))
    free = [e for e in stroke_ends(foot | lifted, reach) if not near[e.y, e.x]]
    cos_min = np.cos(np.radians(ANGLE_MAX))
    parallel = all(a.dx * b.dx + a.dy * b.dy >= cos_min for a, b in combinations(free, 2))
    if len(free) > LETTER_ENDS[1] or (len(free) >= LETTER_ENDS[0] and parallel):
        return None  # hatching: many strokes, or strokes all ending the same way
    return foot if _holes(closed) or len(free) >= LETTER_ENDS[0] else None


def _letters_at(
    mask, others, found_runs, half, run_min, width, eps, marker_limit
) -> list[np.ndarray]:
    """The letters among the ink, one mask each, when walls are the runs of at least `run_min`
    px. `others` are the small parts nearby, whole in `mask`'s frame: maybe lifted strokes."""
    runs, directions = _wall_runs(found_runs, mask.shape, run_min)
    found: list[np.ndarray] = []
    if not directions:
        return found
    off = (mask & ~_grow(runs > 0, half + CUT_PX)).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(off, connectivity=8)
    boxes = [tuple(int(v) for v in s[:4]) for s in stats]
    pad = 2 * (half + CUT_PX + 4)
    for i in range(1, n):
        x, y, w, h = boxes[i]
        if not LETTER_MIN * width <= max(w, h) < CUTOUT_MAX * width:
            continue
        meet = [j for j in range(1, n) if j != i and _meets(boxes[j], boxes[i])]
        near = [p for p in others if _meets(_box(p), boxes[i])]
        lifted = []  # judged on whole masks: a long stroke cut to a window would pass as short
        if meet or near:
            strokes = [Part(labels == j, *boxes[j]) for j in meet] + near
            lifted = _lifted(Part(labels == i, *boxes[i]), strokes)
        x0, y0 = min([x] + [s.x for s in lifted]), min([y] + [s.y for s in lifted])
        x1 = max([x + w] + [s.x + s.w for s in lifted])
        y1 = max([y + h] + [s.y + s.h for s in lifted])
        window = np.s_[max(0, y0 - pad) : y1 + pad, max(0, x0 - pad) : x1 + pad]
        piece = labels[window] == i
        lifted_w = np.zeros_like(piece)
        for s in lifted:
            lifted_w |= s.mask[window]
        args = (runs[window], directions, half, width, eps, marker_limit)
        own = piece | (lifted_w & mask[window])
        got = letter(own, mask[window], *args, lifted=lifted_w)
        if got is not None:
            out = np.zeros(mask.shape, bool)
            out[window] = got & mask[window]
            found.append(out)
    return found


def split_letters(
    part: Part,
    width: int,
    eps: float,
    marker_limit: float = MARKER_MAX,
    drawn: Sequence[Part] = (),
) -> list[tuple[Part, bool]]:
    """The part, or its walls and each letter that touches them as separate parts (True).
    `drawn` are the other parts: a small one may be a letter's lifted stroke."""
    if max(part.w, part.h) < CUTOUT_MAX * width:  # a smaller part is cut out whole
        return [(part, False)]
    m = 2
    y0, x0 = max(0, part.y - m), max(0, part.x - m)
    y1, x1 = part.y + part.h + m, part.x + part.w + m
    near = [
        p
        for p in drawn
        if p is not part
        and max(p.w, p.h) < CUTOUT_MAX * width
        and _meets(_box(p), (x0, y0, x1 - x0, y1 - y0))
    ]
    for p in near:  # a lifted stroke is read whole, also where it leaves the part's box
        y0, x0 = min(y0, p.y), min(x0, p.x)
        y1, x1 = max(y1, p.y + p.h), max(x1, p.x + p.w)
    mask = part.mask[y0:y1, x0:x1]
    y1, x1 = y0 + mask.shape[0], x0 + mask.shape[1]
    skel = skeletonize(mask)
    found_runs = _runs(skel, eps)
    old, scaled = WALL_MIN * MARKER_MAX * width, WALL_MIN * marker_limit * width
    if not any(span >= old for _, span, _ in found_runs):
        return [(part, False)]
    others = [Part(p.mask[y0:y1, x0:x1], p.x - x0, p.y - y0, p.w, p.h) for p in near]
    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3)
    half = max(1, round(float(np.median(dist[skel]))) - 1)  # the wall's stroke either side
    args = (half, old, width, eps, marker_limit)
    found = _letters_at(mask, others, found_runs, *args)
    if scaled > old:
        # a big letter's long strokes are walls at the old length; a letter found at the scaled
        # length counts only where the old found none, else it is a short wall with its letters
        more = _letters_at(mask, others, found_runs, half, scaled, width, eps, marker_limit)
        found += [f for f in more if not any((f & g).any() for g in found)]
    if not found:
        return [(part, False)]
    letters = np.zeros(part.mask.shape, bool)
    for f in found:
        letters[y0:y1, x0:x1] |= f
    walls = [(p, False) for p in connected_parts(part.mask & ~letters)]
    return walls + [(_one_part(part.mask.shape, f, y0, x0), True) for f in found]


def _one_part(shape: tuple[int, ...], found: np.ndarray, y0: int, x0: int) -> Part:
    """A letter as one part, in pieces when a stroke was lifted (a B's stem)."""
    mask = np.zeros(shape, bool)
    mask[y0 : y0 + found.shape[0], x0 : x0 + found.shape[1]] = found
    return _box_part(mask)
