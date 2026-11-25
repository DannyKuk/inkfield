"""The sketch reader: image array in, a reading in metres out. No model, no network.

The reading holds walls, covers and unlabelled marker blobs. It is not a Layout until A, B and
X are known (`Reading.to_layout`).

Pipeline (each step is its own function so the later tickets slot in where marked):

    ink mask  ->  join dashed lines  ->  close pen gaps  ->  connected parts
              ->  drop ink off the sheet of paper
              ->  [#53 cut out marker blobs]  ->  classify each part
              ->  close nearly-closed boxes  ->  skeleton -> segments  ->  pixels to metres

Spike: docs/spikes/2026-11-sketch3d/codetrace.py. Decision: docs/decisions/sketch-reading.md.
"""

import time
from dataclasses import dataclass, field

import numpy as np

from app.layout import Cover, Layout, Markers, Wall
from app.reader.close import close_open_shape
from app.reader.ink import ink_layers
from app.reader.join import DIRECTION_REACH, MIN_DIRECTION_PX, End, join_dashed_lines, stroke_ends
from app.reader.parts import (
    Marker,
    Shape,
    classify,
    close_pen_gaps,
    connected_parts,
    gap_px,
    tolerance_px,
    touches_edge,
    without_outline,
)
from app.reader.sheet import Box, bounds, find_sheet
from app.reader.trace import Segment, trace_segments

DEFAULT_WIDTH_M = 80.0  # the map is this wide in metres unless the caller says otherwise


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
    dropped_parts: int = 0  # touching the photo edge
    sheet: list[tuple[int, int]] | None = None  # corners of the paper; None if none was found
    outside: list[Box] = field(default_factory=list)  # boxes of parts off the paper or on its edge
    outside_ink: np.ndarray | None = None  # those parts' ink, image-sized, for the editor to draw
    seconds: float = 0.0

    @property
    def outside_parts(self) -> int:
        return len(self.outside)


@dataclass
class Reading:
    """What the reader found, in metres. Not a Layout yet: it does not know A, B and X.

    `marker_candidates` are the unlabelled small blobs (x, y, radius), left to right.
    `markers_confirmed` is always False here; spawn A, spawn B and the objective are decided
    later (letters read in #54, the "exactly one of each, else ask the user" check in #55), and
    only then `to_layout` builds the Layout.
    """

    size_m: tuple[float, float]
    walls: list[Wall]
    covers: list[Cover]
    marker_candidates: list[tuple[float, float, float]]
    pixels: PixelReading
    markers_confirmed: bool = False

    def to_layout(self, markers: Markers) -> Layout:
        """The layout, once the three marker points are known."""
        return Layout(
            version=1,
            size_m=self.size_m,
            walls=self.walls,
            covers=self.covers,
            markers=markers,
        )


def read_pixels(image: np.ndarray) -> PixelReading:
    """Find walls, closed shapes and marker blobs in an RGB or grey uint8 image, in pixels."""
    t0 = time.perf_counter()
    height, width = image.shape[:2]
    ink, faint = ink_layers(image)
    joined, bridges = join_dashed_lines(ink, faint)
    closed = close_pen_gaps(joined)
    result = PixelReading(size_px=(width, height), ink=ink, bridges=bridges)
    result.outside_ink = np.zeros_like(closed)
    gap, eps = gap_px(width), tolerance_px(width)
    ends: list[End] | None = None  # stroke ends of `closed`, found when a part first needs them
    parts = []
    for part in connected_parts(closed):
        if touches_edge(part, width, height):
            result.dropped_parts += 1
        else:
            parts.append(part)
    sheet = find_sheet(image)
    if sheet is not None:
        result.sheet = sheet.outline
        result.bridges = [
            b for b in bridges if sheet.contains((b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2)
        ]
    for part in parts:
        if sheet is not None and not sheet.keeps(part):
            result.outside.append(bounds(part))
            result.outside_ink |= part.mask
            continue
        # seam #53: cut marker blobs out of the part here, before classifying it
        found = classify(part, width, eps)
        if not isinstance(found, Shape):  # lines or a small blob: maybe a box that nearly closes
            if ends is None:
                ends = stroke_ends(closed, max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width)))
            own = [e for e in ends if part.mask[e.y, e.x]]
            if (box := close_open_shape(part, own, width, eps)) is not None:
                part, found, bridge = box
                result.closures.append(bridge)
        lines = part.mask
        if isinstance(found, Marker):
            result.markers.append(found)
            continue
        if isinstance(found, Shape):
            result.covers.append(found)
            lines = without_outline(part, found, gap)
            if lines.sum() < gap * 20:
                continue
        result.walls += trace_segments(lines, min_path_px=gap * 3, eps=eps)
    result.markers.sort(key=lambda m: (m.x, m.y))
    result.seconds = time.perf_counter() - t0
    return result


def to_metres(pixels: PixelReading, width_m: float = DEFAULT_WIDTH_M) -> Reading:
    """Scale to metres: the image is `width_m` wide and `width_m * h / w` deep, pixels are square.

    A pixel (x, y) is its centre, ((x + 0.5) s, (y + 0.5) s) with s = width_m / width_px, so every
    point lies inside the map. Origin top-left, y down: same as the image.
    """
    width_px, height_px = pixels.size_px
    scale = width_m / width_px

    def m(x: float, y: float) -> tuple[float, float]:
        return round((x + 0.5) * scale, 3), round((y + 0.5) * scale, 3)

    return Reading(
        size_m=(width_m, round(height_px * scale, 3)),
        walls=[Wall(a=m(*a), b=m(*b)) for a, b in pixels.walls],
        covers=[
            Cover(points=[m(x, y) for x, y in c.points], height=c.height) for c in pixels.covers
        ],
        marker_candidates=[(*m(k.x, k.y), round(k.r * scale, 3)) for k in pixels.markers],
        pixels=pixels,
    )


def read_sketch(image: np.ndarray, width_m: float = DEFAULT_WIDTH_M) -> Reading:
    """Read a sketch (RGB, RGBA or grey uint8 array) into walls, covers and marker candidates.

    The map is `width_m` metres wide. Call `.to_layout(markers)` once A, B and X are known.
    """
    return to_metres(read_pixels(image), width_m)
