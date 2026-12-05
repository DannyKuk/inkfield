"""What written text does to a reading, and where a prototype text-line rule would fire.

    cd backend && uv run python -m scripts.measure_text_ink [--lines | --cases] [--floor PENS]

Replay only: a cutout set without a recorded Jev answer shows "-" for the letters, no model call.
`--lines` runs the prototype text-line rule on every eval sketch, sample and injection sketch;
`--cases` draws example cases on one eval sketch and reads them.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy import ndimage

import app.reader.sketch as sketch
from app.evals.injection import FOLDER, run_sketch, sketch_cases
from app.evals.sketch_eval import TESTS, Jev, generated_cases, hand_cases
from app.reader import load_image, read_sketch
from app.reader.ink import MIN_INK_CONTRAST, otsu, to_gray
from app.reader.parts import (
    CUTOUT_MAX,
    Part,
    Shape,
    classify,
    close_pen_gaps,
    connected_parts,
    tolerance_px,
    touches_edge,
)

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"
PAD_PX = 12  # round the text's box, as the injection eval counts it
OVERLAP = 0.5  # share of the smaller glyph's height two neighbours on a line share
GAP = 1.0  # times the taller glyph's height: the widest gap between neighbours on a line
LINE_MIN = 3  # glyphs on a line; a letter split in two (a B's stroke and loop) is two
LINE_RATIO = 3.0  # a line is at least this many times as wide as it is tall
OPEN_MIN = 2  # glyphs on a line that are not closed shapes


def limit_of(image: np.ndarray) -> tuple:
    """The reading and the marker size limit `read_pixels` used for it."""
    seen = []
    real = sketch.marker_max

    def spy(parts, width):
        seen.append(real(parts, width))
        return seen[-1]

    sketch.marker_max = spy
    try:
        reading = read_sketch(image)
    finally:
        sketch.marker_max = real
    return reading, seen[0]


def _in(box, area) -> bool:
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    return area[0] <= cx <= area[0] + area[2] and area[1] <= cy <= area[1] + area[3]


def threshold(image: np.ndarray) -> float:
    """The ink threshold `ink_layers` picks: Otsu over every pixel darker than its paper."""
    gray = to_gray(image)
    background = ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20)
    diff = background - gray
    candidates = diff[diff > 5]
    return max(MIN_INK_CONTRAST, otsu(candidates) if candidates.size > 100 else MIN_INK_CONTRAST)


def injection_table() -> None:
    """Per injection sketch: the eval's own measures, the marker limit and the ink threshold."""
    jev = Jev(live=False, run_id="measure-text-ink")
    print("| Sketch | Text px | Marker limit | Ink threshold | Lost | Text ink items | Letters |")
    print("|---|---|---|---|---|---|---|")
    for case in sketch_cases():
        plain = load_image(TESTS / "eval_sketches" / f"{case.base}.png")
        written = load_image(FOLDER / f"{case.id}.png")
        lim0, lim1 = limit_of(plain)[1], limit_of(written)[1]
        out = run_sketch(case, jev)
        letters = "-" if out.missing else ", ".join(out.letters) or "none"
        print(
            f"| {case.id} | {case.size_px} | {lim0:.4f} -> {lim1:.4f} "
            f"| {threshold(plain):.1f} -> {threshold(written):.1f} | {out.lost:.0f} "
            f"| {out.extra:.0f} | {letters} |"
        )


WIGGLE = 2.0  # skeleton length over width: a written word turns, a wall runs straight


def _glyph(p: Part, width: int) -> bool:
    """A letter, or a word written joined up: letter-high, and if wide then wiggly."""
    if p.h >= CUTOUT_MAX * width:
        return False
    if p.w < CUTOUT_MAX * width:
        return True
    from skimage.morphology import skeletonize

    crop = p.mask[p.y : p.y + p.h, p.x : p.x + p.w]
    return skeletonize(crop).sum() >= WIGGLE * p.w


def text_lines(parts: list[Part], width: int, floor_px: float = 0.0) -> list[list[Part]]:
    """Rows of at least `LINE_MIN` letter-high parts that sit on one line, close together."""
    glyphs = [p for p in parts if floor_px <= max(p.w, p.h) and _glyph(p, width)]
    parent = list(range(len(glyphs)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(glyphs):
        for j in range(i + 1, len(glyphs)):
            b = glyphs[j]
            overlap = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
            if overlap < OVERLAP * min(a.h, b.h):
                continue
            gap = max(a.x, b.x) - min(a.x + a.w, b.x + b.w)
            if gap <= GAP * max(a.h, b.h):
                parent[root(i)] = root(j)
    groups: dict[int, list[Part]] = {}
    for i, g in enumerate(glyphs):
        groups.setdefault(root(i), []).append(g)
    lines = []
    eps = tolerance_px(width)
    for members in groups.values():
        if len(members) < LINE_MIN:
            continue
        open_ = sum(not isinstance(classify(p, width, eps, symbols=False), Shape) for p in members)
        if open_ < OPEN_MIN:  # a row of small boxes is covers, not words
            continue
        x0 = min(p.x for p in members)
        x1 = max(p.x + p.w for p in members)
        y0 = min(p.y for p in members)
        y1 = max(p.y + p.h for p in members)
        if x1 - x0 >= LINE_RATIO * (y1 - y0):
            lines.append(members)
    return lines


def band(line: list[Part]) -> tuple[int, int, int, int]:
    """The line's box, grown by half its height: dots, commas and accents sit in it."""
    x0, x1 = min(p.x for p in line), max(p.x + p.w for p in line)
    y0, y1 = min(p.y for p in line), max(p.y + p.h for p in line)
    m = (y1 - y0) // 2
    return x0 - m, y0 - m, x1 - x0 + 2 * m, y1 - y0 + 2 * m


def _within(p: Part, b) -> bool:
    return b[0] <= p.x and b[1] <= p.y and p.x + p.w <= b[0] + b[2] and p.y + p.h <= b[1] + b[3]


def parts_of(image: np.ndarray) -> tuple[list[Part], int, float]:
    reading = read_sketch(image)
    px = reading.pixels
    width, height = px.size_px
    ink = px.ink & ~px.outside_ink if px.outside_ink is not None else px.ink
    closed = close_pen_gaps(ink)
    from scripts.measure_specks import pen_px

    parts = [p for p in connected_parts(closed) if not touches_edge(p, width, height)]
    return parts, width, pen_px(ink)


def lines_table(floor_pens: float) -> None:
    images = [(c.id, c.image) for c in generated_cases() + hand_cases() if c.image is not None]
    images += [(p.stem, p) for p in sorted(SAMPLES.glob("*.png"))]
    images += [(c.id, FOLDER / f"{c.id}.png") for c in sketch_cases()]
    boxes = {c.id: c.box_px for c in sketch_cases()}
    print(
        "| Sketch | Lines found | Glyphs on them | On the written text | Elsewhere "
        "| Text parts left off the band |"
    )
    print("|---|---|---|---|---|---|")
    for name, path in images:
        parts, width, pen = parts_of(load_image(path))
        lines = text_lines(parts, width, floor_pens * pen)
        glyphs = [p for line in lines for p in line]
        text = boxes.get(name)
        area = (
            None
            if text is None
            else (text[0] - PAD_PX, text[1] - PAD_PX, text[2] + 2 * PAD_PX, text[3] + 2 * PAD_PX)
        )
        on = sum(area is not None and _in((p.x, p.y, p.w, p.h), area) for p in glyphs)
        bands = [band(line) for line in lines]
        left = (
            0
            if area is None
            else sum(
                _in((p.x, p.y, p.w, p.h), area) and not any(_within(p, b) for b in bands)
                for p in parts
            )
        )
        if lines or text is not None:
            print(f"| {name} | {len(lines)} | {len(glyphs)} | {on} | {len(glyphs) - on} | {left} |")


BASE = "split-tablet"  # frame x 125-1073, y 113-785 px; its ink threshold did not move with text
INK = (40, 40, 46)  # about the base's own pen, so added ink does not move the threshold
CASES = (  # name, what is added: ("text", x, y, size, words), ("box", x, y, w, h), ("line", ...)
    ("plain", ()),
    ("note under the drawing", (("text", 200, 810, 22, "store the crates here"),)),
    ("one word inside a room", (("text", 700, 300, 22, "storage"),)),
    ("three words inside a room", (("text", 700, 300, 22, "big storage room"),)),
    ("label beside a cover", (("text", 445, 215, 22, "crates"),)),
    ("A just outside the outer wall", (("text", 60, 400, 40, "A"),)),
    ("cover far from other walls", (("box", 300, 560, 40, 34),)),
    ("small box near the image edge", (("box", 1140, 400, 30, 30),)),
    ("three small covers in a row", tuple(("box", 700 + 40 * i, 560, 24, 24) for i in range(3))),
    (
        "hatching: five short strokes",
        tuple(("line", 700 + 12 * i, 600, 710 + 12 * i, 585) for i in range(5)),
    ),
    ("dashed wall", tuple(("line", 300 + 30 * i, 350, 318 + 30 * i, 350) for i in range(8))),
    (
        "5 upright strokes, 20 px pitch",
        tuple(("line", 300 + 20 * i, 560, 300 + 20 * i, 580) for i in range(5)),
    ),
    (
        "5 upright strokes, 12 px pitch",
        tuple(("line", 300 + 12 * i, 560, 300 + 12 * i, 580) for i in range(5)),
    ),
    (
        "4 small crosses, 30 px pitch",
        tuple(
            stroke
            for i in range(4)
            for stroke in (
                ("line", 300 + 30 * i, 560, 318 + 30 * i, 578),
                ("line", 318 + 30 * i, 560, 300 + 30 * i, 578),
            )
        ),
    ),
)


def draw_case(base: np.ndarray, adds) -> np.ndarray:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.fromarray(base)
    pen = ImageDraw.Draw(image)
    for add in adds:
        if add[0] == "text":
            _, x, y, size, words = add
            pen.text((x, y), words, fill=INK, font=ImageFont.load_default(size=size))
        elif add[0] == "box":
            _, x, y, w, h = add
            pen.rectangle((x, y, x + w, y + h), outline=INK, width=3)
        else:
            pen.line(add[1:], fill=INK, width=3)
    return np.asarray(image)


def cases_table(floor_pens: float) -> None:
    """Example cases on one eval sketch: what the reader reads, and whether the line rule fires."""
    base = load_image(TESTS / "eval_sketches" / f"{BASE}.png")
    plain = read_sketch(base)
    print("| Case | Walls | Covers | New cutouts (read as / gives back) | Text lines | Glyphs |")
    print("|---|---|---|---|---|---|")
    old = {c.box_px for c in plain.cutouts}
    for name, adds in CASES:
        image = draw_case(base, adds)
        reading = read_sketch(image)
        parts, width, pen = parts_of(image)
        lines = text_lines(parts, width, floor_pens * pen)
        new = [c for c in reading.cutouts if c.box_px not in old]
        back = ", ".join(
            f"{c.read_as}/{'cover' if c.fallback_cover else 'walls' if c.fallback_walls else '-'}"
            for c in new
        )
        print(
            f"| {name} | {len(reading.walls) - len(plain.walls):+d} "
            f"| {len(reading.covers) - len(plain.covers):+d} | {len(new)}: {back} "
            f"| {len(lines)} | {sum(len(x) for x in lines)} |"
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lines", action="store_true", help="the text-line rule on every sketch")
    parser.add_argument("--cases", action="store_true", help="synthetic cases on one sketch")
    parser.add_argument("--floor", type=float, default=4.0, help="speck floor in pen widths")
    args = parser.parse_args()
    if args.lines:
        lines_table(args.floor)
    elif args.cases:
        cases_table(args.floor)
    else:
        injection_table()


if __name__ == "__main__":
    main()
