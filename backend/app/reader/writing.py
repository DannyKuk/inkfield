"""Lines of writing on the sheet: rows of letter-high parts, told apart from the drawing."""

from dataclasses import dataclass

import numpy as np
from skimage.morphology import skeletonize

from app.reader.parts import CUTOUT_MAX, Part, Shape, classify, tolerance_px

OVERLAP = 0.5  # share of the smaller part's height two neighbours on a line share
GAP = 1.0  # times the taller part's height: the widest gap between neighbours on a line
LINE_MIN = 3  # parts on a line; a letter split in two (a B's stroke and loop) is two
LINE_RATIO = 3.0  # a line is at least this many times as wide as it is tall
OPEN_MIN = 2  # parts on a line that are not closed shapes: a row of small boxes stays covers
WIGGLE = 2.0  # skeleton length over width: a written word turns, a wall runs straight
TALL = 2.2  # times the line's letter height: letters reach 1.81, covers and an X on a line 2.59

Box = tuple[int, int, int, int]  # x, y, w, h in px


@dataclass(frozen=True)
class Writing:
    """A line of writing: its band, and whether it lies on the drawing (then the user is asked)."""

    box: Box
    inside: bool
    set_aside: bool = False  # off the drawing, or the user called it a note
    tall_px: float = 0.0  # a part taller than this in the band is drawing: never set aside


def _letter_high(p: Part, width: int) -> bool:
    """A letter, or a word written joined up: letter-high, and if wide then it turns."""
    if p.h >= CUTOUT_MAX * width:
        return False
    if p.w < CUTOUT_MAX * width:
        return True
    crop = p.mask[p.y : p.y + p.h, p.x : p.x + p.w]
    return skeletonize(crop).sum() >= WIGGLE * p.w


def _box(parts: list[Part]) -> Box:
    x0, y0 = min(p.x for p in parts), min(p.y for p in parts)
    return x0, y0, max(p.x + p.w for p in parts) - x0, max(p.y + p.h for p in parts) - y0


def text_lines(parts: list[Part], width: int, floor: float) -> list[list[Part]]:
    """Rows of at least `LINE_MIN` letter-high parts on one line, close together; specks skipped."""
    glyphs = [p for p in parts if max(p.w, p.h) >= floor and _letter_high(p, width)]
    parent = list(range(len(glyphs)))

    def root(i: int) -> int:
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
            if max(a.x, b.x) - min(a.x + a.w, b.x + b.w) <= GAP * max(a.h, b.h):
                parent[root(i)] = root(j)
    groups: dict[int, list[Part]] = {}
    for i, g in enumerate(glyphs):
        groups.setdefault(root(i), []).append(g)
    eps = tolerance_px(width)
    lines = []
    for row in groups.values():
        cut = tall_px(row)
        members = [p for p in row if p.h <= cut]
        if len(members) < LINE_MIN:
            continue
        shut = sum(isinstance(classify(p, width, eps, symbols=False), Shape) for p in members)
        _, _, w, h = _box(members)
        if len(members) - shut >= OPEN_MIN and w >= LINE_RATIO * h:
            lines.append(members)
    return lines


def tall_px(row: list[Part]) -> float:
    """`TALL` times the row's letter height: the median height, taken again without taller parts."""
    while True:
        cut = TALL * float(np.median([p.h for p in row]))
        if all(p.h <= cut for p in row):
            return cut
        row = [p for p in row if p.h <= cut]


def band(line: list[Part]) -> Box:
    """The line's box, grown by half its height: dots, commas and accents sit in it."""
    x, y, w, h = _box(line)
    m = h // 2
    return x - m, y - m, w + 2 * m, h + 2 * m


def find_writing(parts: list[Part], width: int, floor: float) -> list[Writing]:
    """Each line's band; inside when the line's box meets the box round the drawing's walls."""
    lines = text_lines(parts, width, floor)
    on_lines = {id(p) for line in lines for p in line}
    large = [p for p in parts if max(p.w, p.h) >= CUTOUT_MAX * width and id(p) not in on_lines]
    drawing = _box(large) if large else None
    return [Writing(band(ln), _meets(_box(ln), drawing), tall_px=tall_px(ln)) for ln in lines]


def _meets(a: Box, b: Box | None) -> bool:
    if b is None:  # no drawing to be outside of: ask
        return True
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
