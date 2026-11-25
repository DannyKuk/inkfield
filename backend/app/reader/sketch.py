"""The sketch reader: image array in, layout (metres) out. No model, no network.

Pipeline (each step is its own function so the later tickets slot in where marked):

    ink mask  ->  [#50 join dashed lines]  ->  close pen gaps  ->  connected parts
              ->  [#51 close nearly-closed shapes] [#52 drop ink outside the outline]
              ->  [#53 cut out marker blobs]  ->  classify each part  ->  skeleton -> segments
              ->  pixels to metres

Spike: docs/spikes/2026-11-sketch3d/codetrace.py. Decision: docs/decisions/sketch-reading.md.
"""

import time
from dataclasses import dataclass, field

import numpy as np

from app.layout import Cover, Layout, Markers, Wall
from app.reader.ink import ink_mask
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
    dropped_parts: int = 0
    seconds: float = 0.0


@dataclass
class Reading:
    """A PixelReading in metres. `layout` is the result; `markers` are the unlabelled blobs."""

    layout: Layout
    markers: list[tuple[float, float, float]]  # (x, y, radius) in metres, reading order
    pixels: PixelReading


def read_pixels(image: np.ndarray) -> PixelReading:
    """Find walls, closed shapes and marker blobs in an RGB or grey uint8 image, in pixels."""
    t0 = time.perf_counter()
    height, width = image.shape[:2]
    ink = ink_mask(image)
    # seam #50: join dashed lines in `ink` here, before the gap closing below
    closed = close_pen_gaps(ink)
    # seams #51 (close nearly-closed shapes) and #52 (drop ink outside the outline): act on `closed`
    result = PixelReading(size_px=(width, height), ink=ink)
    gap, eps = gap_px(width), tolerance_px(width)
    for part in connected_parts(closed):
        if touches_edge(part, width, height):
            result.dropped_parts += 1
            continue
        # seam #53: cut marker blobs out of the part here, before classifying it
        found = classify(part, width, eps)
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
    depth_m = round(height_px * scale, 3)

    def m(x: float, y: float) -> tuple[float, float]:
        return round((x + 0.5) * scale, 3), round((y + 0.5) * scale, 3)

    markers = [(*m(k.x, k.y), round(k.r * scale, 3)) for k in pixels.markers]
    layout = Layout(
        version=1,
        size_m=(width_m, depth_m),
        walls=[Wall(a=m(*a), b=m(*b)) for a, b in pixels.walls],
        covers=[
            Cover(points=[m(x, y) for x, y in c.points], height=c.height) for c in pixels.covers
        ],
        markers=_placeholder_markers(markers, width_m, depth_m),
    )
    return Reading(layout=layout, markers=markers, pixels=pixels)


def _placeholder_markers(
    found: list[tuple[float, float, float]], width_m: float, depth_m: float
) -> Markers:
    """The layout needs spawn A, spawn B and the objective; this reader cannot tell which is which.

    Until the letters are read (#54), the blobs found, left to right, stand in for A, B, X in that
    order. Missing ones sit at the map centre. Treat these three points as unlabelled.
    """
    centre = (round(width_m / 2, 3), round(depth_m / 2, 3))
    points = [(x, y) for x, y, _ in found[:3]]
    points += [centre] * (3 - len(points))
    return Markers(spawn_a=points[0], spawn_b=points[1], objective=points[2])


def read_sketch(image: np.ndarray, width_m: float = DEFAULT_WIDTH_M) -> Layout:
    """Read a sketch (RGB or grey uint8 array) into the layout, `width_m` metres wide."""
    return read_sketch_detailed(image, width_m).layout


def read_sketch_detailed(image: np.ndarray, width_m: float = DEFAULT_WIDTH_M) -> Reading:
    """Like `read_sketch`, plus the unlabelled marker blobs and the pixel-space result."""
    return to_metres(read_pixels(image), width_m)
