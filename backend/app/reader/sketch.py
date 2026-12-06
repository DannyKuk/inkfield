"""The sketch reader: image array in, a reading in metres out. No model, no network."""

import time
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from app.layout import MAX_COVER_POINTS, Cover, Layout, Markers, Wall
from app.reader.close import close_open_shape, nearly_closed
from app.reader.ink import SPECK_PENS, dilate, drop_small, ink_layers, pen_px, speck_px
from app.reader.join import DIRECTION_REACH, MIN_DIRECTION_PX, End, join_dashed_lines, stroke_ends
from app.reader.letters import split_letters
from app.reader.parts import (
    CUTOUT_MAX,
    Marker,
    Part,
    Shape,
    classify,
    close_pen_gaps,
    connected_parts,
    gap_px,
    join_letter_pieces,
    marker_max,
    tolerance_px,
    touches_edge,
    without_outline,
)
from app.reader.sheet import Box, Sheet, find_sheet, ink_boxes
from app.reader.trace import Segment, trace_segments
from app.reader.writing import Writing, find_writing

DEFAULT_WIDTH_M = 80.0  # the map is this wide in metres unless the caller says otherwise
FRINGE_PX = 2  # a stroke's edge that the threshold without the writing adds back
FAINT_EDGE_PX = 1  # a written stroke's faint edge, measured: within 1 px of its ink


@dataclass(frozen=True)
class PixelCutout:
    """A small part that may be a letter, and what code read it as; indices into the reading."""

    box: tuple[int, int, int, int]  # x, y, w, h of the part, px
    image: np.ndarray  # RGB crop: the part with a margin of half its longest side
    read_as: str  # "marker", "cover" or "walls": what the part stays if it is not A, B or X
    marker: int | None = None
    cover: int | None = None
    walls: tuple[int, ...] = ()
    fallback: tuple[Shape | None, tuple[Segment, ...]] = (None, ())  # a marker's cover and walls
    size_px: float = 0.0  # long side of the smallest turned rectangle round the part's ink
    ink_px: int = 0  # pen ink under the part itself, before gaps are closed


@dataclass(frozen=True)
class Cutout:
    """A cutout for the letter question, placed in metres; indices into the reading's lists."""

    position: tuple[float, float, float]  # centre x, y and radius, like a marker candidate
    box_px: tuple[int, int, int, int]  # x, y, w, h in the photo
    image: np.ndarray
    read_as: str
    marker: int | None
    cover: int | None
    walls: tuple[int, ...]
    fallback_cover: Cover | None = None  # what a marker blob is if it is no letter: put these
    fallback_walls: tuple[Wall, ...] = ()  # in its place, so no drawn line is lost
    size_px: float = 0.0  # long side of the smallest turned rectangle round the part's ink
    ink_px: int = 0  # pen ink under the part itself, before gaps are closed


@dataclass
class PixelReading:
    """What the reader found, still in pixels (x right, y down, origin top-left)."""

    size_px: tuple[int, int]  # (width, height)
    ink: np.ndarray
    walls: list[Segment] = field(default_factory=list)
    covers: list[Shape] = field(default_factory=list)
    markers: list[Marker] = field(default_factory=list)  # unlabelled: letter or symbol blobs
    bridges: list[Segment] = field(default_factory=list)  # breaks in dashed lines that were joined
    closures: list[Segment] = field(default_factory=list)  # gaps closed to make a cover
    cutouts: list[PixelCutout] = field(default_factory=list)  # small parts, maybe letters
    dropped_parts: int = 0  # touching the photo edge
    sheet: list[tuple[int, int]] | None = None  # corners of the paper; None if none was found
    outside: list[Box] = field(default_factory=list)  # boxes of ink off the paper or on its edge
    outside_ink: np.ndarray | None = None  # that ink, image-sized, for the editor to draw
    pen_px: float = 0.0  # stroke width of the ink on the sheet
    writing: list[Writing] = field(default_factory=list)  # lines of writing, in the order found
    writing_ink: np.ndarray | None = None  # the ink set aside on them, for the editor to draw
    note_ink: dict[int, np.ndarray] = field(default_factory=dict)  # per line asked about: the ink
    # answering "note" would take out, image-sized
    seconds: float = 0.0

    @property
    def outside_parts(self) -> int:
        return len(self.outside)


@dataclass
class Reading:
    """What the reader found, in metres. Not a Layout yet: it does not know A, B and X.

    `marker_candidates` are the unlabelled blobs (x, y, radius), left to right. `cutouts` are the
    small parts that may be letters; the reader never reads them, so `markers_confirmed` is False.
    """

    size_m: tuple[float, float]
    walls: list[Wall]
    covers: list[Cover]
    marker_candidates: list[tuple[float, float, float]]
    pixels: PixelReading
    cutouts: list[Cutout] = field(default_factory=list)
    markers_confirmed: bool = False
    image: np.ndarray | None = field(default=None, repr=False, compare=False)  # RGB, as read

    def to_layout(self, markers: Markers) -> Layout:
        """The layout, once the three marker points are known."""
        return Layout(
            version=1,
            size_m=self.size_m,
            walls=self.walls,
            covers=self.covers,
            markers=markers,
        )


def read_pixels(image: np.ndarray, notes: Collection[int] = ()) -> PixelReading:
    """Find walls, closed shapes and marker blobs in an RGB or grey uint8 image, in pixels.

    `notes` are the lines of writing on the drawing that the user called notes: set aside.
    """
    t0 = time.perf_counter()
    height, width = image.shape[:2]
    sheet = find_sheet(image)
    ink, faint, writing, writing_ink, note_ink = _without_writing(image, sheet, notes)
    result = PixelReading(size_px=(width, height), ink=ink, outside_ink=np.zeros_like(ink))
    result.writing, result.writing_ink, result.note_ink = writing, writing_ink, note_ink
    if sheet is not None:  # pixel by pixel: a wall may run to the edge
        result.sheet = sheet.outline
        kept = sheet.keep(ink)
        result.outside_ink = ink & ~kept
        result.outside = ink_boxes(close_pen_gaps(result.outside_ink))
        ink, faint = kept, faint & sheet.inside
    joined, result.bridges = join_dashed_lines(ink, faint)
    closed = close_pen_gaps(joined)
    gap, eps = gap_px(width), tolerance_px(width)
    ends: list[End] | None = None  # stroke ends of `closed`, found when a part first needs them
    parts: list[tuple[Part, bool]] = []
    every = connected_parts(closed)
    drawn = [p for p in every if not touches_edge(p, width, height)]
    result.dropped_parts = len(every) - len(drawn)
    limit = marker_max(drawn, width)
    for part in drawn:
        parts += split_letters(part, width, eps, limit, drawn)  # a letter on a wall is its own part
    parts = join_letter_pieces(  # a letter drawn in two strokes is one
        parts, width, eps, limit, lambda p: nearly_closed(p, width, eps, limit)
    )
    rgb = _rgb(image)
    for part, on_wall in parts:
        before = len(result.walls), len(result.covers), len(result.markers)
        bounds = (part.x, part.y, part.w, part.h)
        size = _ink_size(part) if max(bounds[2:]) < CUTOUT_MAX * width else 0.0
        found = _blob(part) if on_wall else classify(part, width, eps, marker_limit=limit)
        if not on_wall and not isinstance(
            found, Shape
        ):  # lines or a blob: maybe a box nearly closes
            if ends is None:
                ends = stroke_ends(closed, max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width)))
            own = [e for e in ends if part.mask[e.y, e.x]]
            if (box := close_open_shape(part, own, width, eps, limit)) is not None:
                part, found, bridge = box
                result.closures.append(bridge)
        fallback: tuple[Shape | None, list[Segment]] = (None, [])
        if isinstance(found, Marker):
            result.markers.append(found)
            fallback = _geometry(part, classify(part, width, eps, symbols=False), gap, eps)
        else:
            cover, walls = _geometry(part, found, gap, eps)
            result.covers += [cover] if cover else []
            result.walls += walls
        if max(bounds[2:]) < CUTOUT_MAX * width:
            cutout = _cutout(rgb, bounds, found, before, result, fallback)
            window = slice(part.y, part.y + part.h), slice(part.x, part.x + part.w)
            own = int((ink[window] & part.mask[window]).sum())
            result.cutouts.append(replace(cutout, size_px=size, ink_px=own))
    order = sorted(
        range(len(result.markers)), key=lambda i: (result.markers[i].x, result.markers[i].y)
    )
    result.markers = [result.markers[i] for i in order]
    rank = {old: new for new, old in enumerate(order)}
    result.cutouts = [
        replace(c, marker=rank[c.marker]) if c.marker is not None else c for c in result.cutouts
    ]
    result.pen_px = pen_px(ink)
    result.seconds = time.perf_counter() - t0
    return result


def _without_writing(
    image: np.ndarray, sheet: Sheet | None, notes: Collection[int]
) -> tuple[np.ndarray, np.ndarray, list[Writing], np.ndarray | None, dict[int, np.ndarray]]:
    """The ink with every line of writing out of the threshold, and off the ink when it lies off
    the drawing or is a note: a darker pen's words would thin out the drawing's pencil. Also, per
    line still asked about, the ink a "note" answer would take out."""
    ink, faint = ink_layers(image)
    height, width = ink.shape
    on_sheet = sheet.keep(ink) if sheet is not None else ink
    parts = connected_parts(close_pen_gaps(on_sheet))
    drawn = [p for p in parts if not touches_edge(p, width, height)]
    found = find_writing(drawn, width, SPECK_PENS * pen_px(on_sheet))
    if not found:
        return ink, faint, [], None, {}
    out = {i for i, line in enumerate(found) if not line.inside or i in notes}
    found = [replace(line, set_aside=i in out) for i, line in enumerate(found)]
    bands = _aside_mask(ink.shape, found, range(len(found)))
    ink2, faint2 = ink_layers(image, leave_out=bands)

    def without(lines: set[int]) -> tuple[np.ndarray, np.ndarray]:
        aside = _aside_mask(ink.shape, found, lines)
        aside &= ~_kept_as_drawn(parts, aside, [found[i] for i in lines])
        return drop_small(ink2 & ~aside, speck_px(width)), aside

    kept, aside = without(out)
    note_ink = {i: kept & ~without(out | {i})[0] for i in range(len(found)) if i not in out}
    gone = dilate(ink2 & aside, FAINT_EDGE_PX) & aside  # the words in faint, not pencil beside them
    return kept, faint2 & ~gone, found, ink & aside, note_ink


def _aside_mask(shape: tuple[int, ...], found: list[Writing], lines: Iterable[int]) -> np.ndarray:
    """The bands of the given lines, image-sized."""
    mask = np.zeros(shape, bool)
    for i in lines:
        x, y, w, h = found[i].box
        mask[max(0, y) : y + h, max(0, x) : x + w] = True
    return mask


def note_boxes(note_ink: np.ndarray) -> list[tuple[int, int, int, int]]:
    """x, y, w, h of each part of the ink a note answer takes out, a word's letters joined."""
    boxes = []
    for p in connected_parts(close_pen_gaps(note_ink) | note_ink):  # closing can shift a px
        ys, xs = np.nonzero(p.mask & note_ink)
        boxes.append((int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1))
    return boxes


def _kept_as_drawn(parts: list[Part], aside: np.ndarray, lines: list[Writing]) -> np.ndarray:
    """Parts in a set-aside band that stay as drawn: a wall reaching out, or a cover too tall to
    be a letter on that line."""
    keep = np.zeros_like(aside)
    for p in parts:
        near = [w for w in lines if _meet((p.x, p.y, p.w, p.h), w.box)]
        if not near or not (p.mask & aside).any():
            continue
        if (p.mask & ~aside).any() or any(p.h > w.tall_px for w in near):
            keep |= p.mask
    return dilate(keep, FRINGE_PX) if keep.any() else keep


def _meet(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    """Two x, y, w, h boxes overlap."""
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _blob(part: Part) -> Marker:
    """A marker blob over the whole part."""
    return Marker(part.x + part.w / 2, part.y + part.h / 2, max(part.w, part.h) / 2)


def _ink_size(part: Part) -> float:
    """The long side of the smallest rectangle round the part's ink, turned to fit, px."""
    ys, xs = np.nonzero(part.mask[part.y : part.y + part.h, part.x : part.x + part.w])
    _, (w, h), _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
    return float(max(w, h))


def _rgb(image: np.ndarray) -> np.ndarray:
    """RGB uint8 copy of an RGB, RGBA or grey image; transparent counts as white paper."""
    if image.ndim == 2:
        return np.repeat(image[..., None], 3, axis=2)
    if image.shape[-1] == 4:
        alpha = image[..., 3:4].astype(np.float32) / 255.0
        return (image[..., :3] * alpha + 255.0 * (1.0 - alpha)).round().astype(np.uint8)
    return image[..., :3]


def _geometry(part, found: Shape | None, gap: int, eps: float) -> tuple[Shape | None, list]:
    """The cover and the traced walls of a part that is not a marker."""
    if not isinstance(found, Shape):
        return None, trace_segments(part.mask, min_path_px=gap * 3, eps=eps)
    lines = without_outline(part, found, gap)
    if lines.sum() < gap * 20:
        return found, []
    return found, trace_segments(lines, min_path_px=gap * 3, eps=eps)


def _cutout(rgb, box, found, before, result: PixelReading, fallback) -> PixelCutout:
    """The cutout of one small part, pointing at what was just read from it."""
    x, y, w, h = box
    pad = max(w, h) // 2
    image = rgb[max(0, y - pad) : y + h + pad, max(0, x - pad) : x + w + pad].copy()
    n_walls, n_covers, n_markers = before
    walls = tuple(range(n_walls, len(result.walls)))
    if isinstance(found, Marker):
        cover, fallback_walls = fallback
        return PixelCutout(
            box, image, "marker", marker=n_markers, fallback=(cover, tuple(fallback_walls))
        )
    if isinstance(found, Shape):
        return PixelCutout(box, image, "cover", cover=n_covers, walls=walls)
    return PixelCutout(box, image, "walls", walls=walls)


def to_metres(pixels: PixelReading, width_m: float = DEFAULT_WIDTH_M) -> Reading:
    """Scale to metres: the image is `width_m` wide and pixels are square.

    A pixel is placed at its centre, ((x + 0.5) s, (y + 0.5) s), so every point lies inside the map.
    """
    width_px, height_px = pixels.size_px
    scale = width_m / width_px

    def m(x: float, y: float) -> tuple[float, float]:
        return round((x + 0.5) * scale, 3), round((y + 0.5) * scale, 3)

    def cover(shape: Shape) -> Cover:
        points = [m(x, y) for x, y in shape.points]
        if len(points) > MAX_COVER_POINTS:  # the read stage refuses it in plain words
            return Cover.model_construct(points=points, height=shape.height)
        return Cover(points=points, height=shape.height)

    return Reading(
        size_m=(width_m, round(height_px * scale, 3)),
        walls=[Wall(a=m(*a), b=m(*b)) for a, b in pixels.walls],
        covers=[cover(c) for c in pixels.covers],
        marker_candidates=[(*m(k.x, k.y), round(k.r * scale, 3)) for k in pixels.markers],
        pixels=pixels,
        cutouts=[
            Cutout(
                (*m(x + w / 2, y + h / 2), round(max(w, h) / 2 * scale, 3)),
                (x, y, w, h),
                c.image,
                c.read_as,
                c.marker,
                c.cover,
                c.walls,
                cover(c.fallback[0]) if c.fallback[0] else None,
                tuple(Wall(a=m(*a), b=m(*b)) for a, b in c.fallback[1]),
                size_px=c.size_px,
                ink_px=c.ink_px,
            )
            for c in pixels.cutouts
            for x, y, w, h in [c.box]
        ],
    )


def read_sketch(
    image: np.ndarray, width_m: float = DEFAULT_WIDTH_M, notes: Collection[int] = ()
) -> Reading:
    """Read a sketch (RGB, RGBA or grey uint8 array) into walls, covers and marker candidates."""
    reading = to_metres(read_pixels(image, notes), width_m)
    reading.image = _rgb(image)  # its pixels are the layout's frame: x_m = (x_px + 0.5) * scale
    return reading
