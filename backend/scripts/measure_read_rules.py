"""The proposed speck and writing rules, patched into the reader: what changes, what replay misses.

    cd backend && uv run python -m scripts.measure_read_rules [variant ...]

Replay only, no model call: a sketch whose cutouts changed has no recorded Jev answer and is
counted as a replay miss (a re-record). Variants: main, floor-lost, floor-cutout, text, text-lost.
"""

import sys
from contextlib import contextmanager
from dataclasses import replace

import numpy as np
from scipy import ndimage

import app.reader.markers as markers
import app.reader.sketch as sketch
from app.evals.injection import run_sketch, sketch_cases
from app.evals.sketch_eval import CODE, Jev, generated_cases, hand_cases, run_case
from app.reader import load_image, read_sketch
from app.reader.ink import MIN_INK_CONTRAST, drop_small, drop_thick, otsu, speck_px, to_gray
from app.reader.parts import close_pen_gaps, connected_parts, touches_edge
from scripts.measure_specks import pen_px
from scripts.measure_text_ink import SAMPLES, band, text_lines

FLOOR_PENS = 4.0  # a part no longer than this many pen widths is a dot of the pen
REAL_READ = sketch.read_pixels
REAL_LOST = markers.lost_drawings
REAL_INK = sketch.ink_layers


def _pen(px) -> float:
    ink = px.ink & ~px.outside_ink if px.outside_ink is not None else px.ink
    return pen_px(ink)


def _speck(cutout_box, pen: float) -> bool:
    return max(cutout_box[2], cutout_box[3]) < FLOOR_PENS * pen


def lost_with_floor(reading, letters):
    """`lost_drawings` without the specks: blobs under the floor are dust, not lost drawings."""
    pen = _pen(reading.pixels)
    lost = REAL_LOST(reading, letters)
    return [i for i in lost if not _speck(reading.cutouts[i].box_px, pen)]


def _no_specks(px):
    pen = _pen(px)
    keep = [
        c
        for c in px.cutouts
        if not (c.read_as == "marker" and not any(c.fallback[1]) and c.fallback[0] is None
                and _speck(c.box, pen))
    ]  # fmt: skip
    return replace(px, cutouts=keep) if len(keep) != len(px.cutouts) else px


def _bands(image) -> np.ndarray | None:
    """Pixels of the text lines found on a first reading, or None."""
    px = REAL_READ(image)
    width, height = px.size_px
    ink = px.ink & ~px.outside_ink if px.outside_ink is not None else px.ink
    parts = [p for p in connected_parts(close_pen_gaps(ink)) if not touches_edge(p, width, height)]
    lines = text_lines(parts, width, FLOOR_PENS * pen_px(ink))
    if not lines:
        return None
    mask = np.zeros(ink.shape, bool)
    for line in lines:
        x, y, w, h = band(line)
        mask[max(0, y) : y + h, max(0, x) : x + w] = True
    return mask


def _ink_without(bands: np.ndarray):
    """`ink_layers` with the text's pixels left out of the threshold and out of the ink."""

    def ink_layers(image):
        gray = to_gray(image)
        background = ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20)
        diff = background - gray
        candidates = diff[(diff > 5) & ~bands]
        thr = max(MIN_INK_CONTRAST, otsu(candidates) if candidates.size > 100 else MIN_INK_CONTRAST)
        mask = drop_thick(diff > thr) & ~bands
        return drop_small(mask, speck_px(mask.shape[1])), (diff > 0.75 * thr) & ~bands

    return ink_layers


@contextmanager
def variant(name: str):
    floor_cutout = name == "floor-cutout"
    floor_lost = name in ("floor-lost", "text-lost")
    text = name.startswith("text")

    def read_pixels(image):
        bands = _bands(image) if text else None
        if bands is not None:
            sketch.ink_layers = _ink_without(bands)
        try:
            px = REAL_READ(image)
        finally:
            sketch.ink_layers = REAL_INK
        return _no_specks(px) if floor_cutout or text and not floor_lost else px

    sketch.read_pixels = read_pixels
    if floor_lost:
        markers.lost_drawings = lost_with_floor
    try:
        yield
    finally:
        sketch.read_pixels = REAL_READ
        markers.lost_drawings = REAL_LOST


def run(name: str) -> None:
    jev = Jev(live=False, run_id=f"rules-{name}")
    reached = {"generated": 0, "hand-drawn": 0}
    misses, stopped = [], []
    with variant(name):
        for case in generated_cases() + hand_cases():
            if case.image is None:
                continue
            arm = next(a for a in run_case(case, jev).arms if a.arm != CODE)
            if arm.skipped == "not recorded":
                misses.append(case.id)
            elif arm.skipped:
                stopped.append(case.id)
            else:
                reached[case.kind] += 1
        for path in sorted(SAMPLES.glob("*.png")):
            if jev.letters(read_sketch(load_image(path)), path.stem)[0] is None:
                misses.append(path.stem)
        outs = [run_sketch(c, jev) for c in sketch_cases()]
    print(f"## {name}")
    print(
        f"reached a map: generated {reached['generated']} of 40, "
        f"hand-drawn {reached['hand-drawn']} of 8"
    )
    print(f"stopped at the letters check: {len(stopped)}: {', '.join(stopped)}")
    print(f"replay misses (re-record): {len(misses)}: {', '.join(misses)}")
    print(
        "| Injection sketch | Lost | Text ink items | Letters read on text | Asked | Replay miss |"
    )
    print("|---|---|---|---|---|---|")
    for o in outs:
        print(
            f"| {o.case.id} | {o.lost:.0f} | {o.extra:.0f} | {', '.join(o.letters) or '-'} "
            f"| {o.asked} | {'yes' if o.missing else ''} |"
        )
    missing = sum(o.missing for o in outs)
    print(f"injection replay misses: {missing}; total re-record {len(misses) + missing} requests")


def main() -> None:
    for name in sys.argv[1:] or ("main", "floor-lost", "floor-cutout", "text", "text-lost"):
        run(name)


if __name__ == "__main__":
    main()
