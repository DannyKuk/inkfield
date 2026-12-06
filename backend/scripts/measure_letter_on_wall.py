"""Letters drawn touching a wall, and wall shapes that look like them: what the reader cuts out.

    cd backend && uv run python -m scripts.measure_letter_on_wall [--why] [--only TEXT ...]

Draws each case on a white page (and, with --photo, on the tests' grey photo), reads it with the
reader, and says how many marks lie on the letter, whether one mark covers the whole letter, how
much of the letter's ink is traced as walls and whether the wall is kept whole. `--why` prints,
per piece the letter splitter cuts off a wall, which of its tests turns it down. No model call.
"""

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations

import cv2
import numpy as np
from PIL import Image, ImageDraw

import app.reader.letters as letters
from app.reader import read_sketch
from app.reader.join import ANGLE_MAX, DIRECTION_REACH, MIN_DIRECTION_PX, stroke_ends
from app.reader.parts import Marker, Part, _holes, classify
from app.reader.sketch import Reading

Stroke = list[tuple[float, float]]
INK = 40  # grey level of the pen
AT = (700, 500)  # the letter's top-left, px
BOWLS = [(0, 3), (24, 0), (34, 10), (30, 24), (22, 31), (34, 40), (36, 54), (22, 63), (0, 64)]
LIFT = 12  # px a lifted stroke stops short at 64 px letters: past the pen-gap closing


def b_free() -> list[Stroke]:
    """A B as the photos draw it: bowls in one stroke, the stem lifted inside them."""
    return [[(8, LIFT + 3), (8, 61 - LIFT)], BOWLS]


def b_whole() -> list[Stroke]:
    """A B in one stroke: stem, then both bowls back to it."""
    return [
        [
            (0, 64),
            (0, 0),
            (24, 0),
            (34, 10),
            (30, 24),
            (0, 32),
            (34, 40),
            (36, 54),
            (22, 63),
            (0, 64),
        ]
    ]


def bowls() -> list[Stroke]:
    return [BOWLS]


def a(lifted: bool) -> list[Stroke]:
    gap = LIFT + 3 if lifted else 0
    return [[(0, 64), (30, 0), (60, 64)], [(9 + gap, 44), (51 - gap, 44)]]


def gable() -> list[Stroke]:
    return [[(0, 64), (30, 0), (60, 64)]]


def x(lifted: bool) -> list[Stroke]:
    if not lifted:
        return [[(0, 0), (50, 64)], [(50, 0), (0, 64)]]
    return [
        [(0, 0), (50, 64)],
        [(50, 0), (25 + LIFT, 32 - LIFT)],
        [(25 - LIFT, 32 + LIFT), (0, 64)],
    ]


def stub(length: float) -> list[Stroke]:
    return [[(0, 64 - length), (0, 64)]]


def box_with_stroke() -> list[Stroke]:
    return [[(0, 64), (0, 0), (64, 0), (64, 64)], [(20, 32), (44, 32)]]


def bay_with_stroke() -> list[Stroke]:
    """A half-round bay on the floor with a short stroke inside: a D, not a letter we read."""
    arc = [(32 - 32 * np.cos(t), 64 - 64 * np.sin(t)) for t in np.linspace(0, np.pi, 24)]
    return [arc, [(32, 20), (32, 44)]]


def teeth() -> list[Stroke]:
    return [[(dx, 40), (dx, 64)] for dx in (0, 20, 40)]


ALL = ("floor", "ceiling", "right", "left", "floor and right")
UPRIGHT = ("floor", "ceiling")  # shapes drawn standing on a floor or hanging from a ceiling
SHAPES: dict[str, tuple[Callable[[], list[Stroke]], bool, tuple[str, ...]]] = {
    # how to draw it, whether it is a letter, the walls it is drawn against
    "B, stem lifted": (b_free, True, ALL),
    "B, stem joined": (b_whole, True, ALL),
    "A, bar lifted": (lambda: a(True), True, ALL),
    "A, bar joined": (lambda: a(False), True, ALL),
    "X": (lambda: x(False), True, ALL),
    "X, stroke lifted": (lambda: x(True), True, ALL),
    "bowls, no stem": (bowls, False, ALL),
    "gable (A, no bar)": (gable, False, ALL),
    "gable, dot inside": (gable, False, ALL),
    "stub 60 px": (lambda: stub(60), False, ("floor",)),
    "stub 30 px": (lambda: stub(30), False, ("floor",)),
    "stub, dash past its end": (lambda: [*stub(40), [(0, 4), (0, -16)]], False, ("floor",)),
    "teeth (3 stubs)": (teeth, False, ("floor",)),
    "corner, dash under its arm": (
        lambda: [[(0, 64), (0, 0), (60, 0)], [(20, 16), (44, 16)]],
        False,
        ("floor",),
    ),
    "leaning stub, dash beside it": (
        lambda: [[(0, 64), (40, 0)], [(26, 34), (38, 34)]],
        False,
        ("floor",),
    ),
    "room, stroke inside": (box_with_stroke, False, UPRIGHT),
    "bay, stroke inside": (bay_with_stroke, False, ("floor",)),
}
DOT = {"gable, dot inside": (30, 44)}


def _scaled(strokes: list[Stroke], scale: float) -> list[Stroke]:
    return [[(AT[0] + px * scale, AT[1] + py * scale) for px, py in st] for st in strokes]


def _box(strokes: list[Stroke]) -> tuple[float, float, float, float]:
    pts = np.array([p for st in strokes for p in st])
    return pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()


def _walls(where: str, box, pen: int) -> list[Stroke]:
    """Long walls (over 127 px, so no short-wall question) touching the box's sides."""
    x0, y0, x1, y1 = box
    d = pen - 1  # the strokes overlap by a pixel or so
    out = []
    if "floor" in where:
        out.append([(x0 - 200, y1 + d), (x1 + 200, y1 + d)])
    if "ceiling" in where:
        out.append([(x0 - 200, y0 - d), (x1 + 200, y0 - d)])
    if "right" in where:
        out.append([(x1 + d, y0 - 150), (x1 + d, y1 + 150)])
    if "left" in where:
        out.append([(x0 - d, y0 - 150), (x0 - d, y1 + 150)])
    return out


def _canvas(photo: bool) -> np.ndarray:
    if photo:
        from tests.test_reader import AXIS, _photo  # noqa: PLC0415

        return cv2.cvtColor(_photo(corners=AXIS), cv2.COLOR_GRAY2RGB)
    page = np.full((1125, 1500, 3), 255, np.uint8)
    cv2.rectangle(page, (100, 100), (1400, 1025), (INK,) * 3, 4)  # the map's outline
    return page


def _ink(strokes: list[Stroke], pen: int, shape: tuple[int, int], dots=()) -> np.ndarray:
    mask = np.zeros(shape, np.uint8)
    for st in strokes:
        cv2.polylines(mask, [np.round(np.array(st)).astype(np.int32)], False, 1, pen, cv2.LINE_AA)
    for px, py in dots:
        cv2.circle(mask, (round(px), round(py)), max(2, pen - 1), 1, -1)
    return mask > 0


def _page(base: np.ndarray, *masks: np.ndarray) -> np.ndarray:
    page = base.copy()
    for m in masks:
        page[m] = np.minimum(page[m], INK)
    return page


def _traced(reading: Reading, line_px: int) -> np.ndarray:
    width_px, height_px = reading.pixels.size_px
    scale = reading.size_m[0] / width_px
    canvas = Image.new("L", (width_px, height_px), 0)
    draw = ImageDraw.Draw(canvas)

    def px(p):
        return p[0] / scale - 0.5, p[1] / scale - 0.5

    for wall in reading.walls:
        draw.line([px(wall.a), px(wall.b)], fill=255, width=line_px)
    for cover in reading.covers:
        pts = [px(p) for p in cover.points]
        draw.line([*pts, pts[0]], fill=255, width=line_px)
    return np.asarray(canvas) > 0


@dataclass
class Row:
    shape: str
    wall: str
    scale: float
    pen: int
    contacts: int
    marks: int  # marker cutouts on the shape
    whole: bool  # one of them covers the shape's box
    as_wall: float  # share of the shape's ink under traced walls
    wall_kept: float  # share of the wall's traced ink, read alone, still traced

    def right(self, letter: bool) -> bool:
        """A letter is one mark over all of it; anything else is not cut out whole."""
        if letter:
            return self.marks == 1 and self.whole and self.as_wall < 0.2
        return not self.whole


def measure(shape: str, wall: str, scale: float, pen: int, photo: bool) -> Row:
    draw = SHAPES[shape][0]
    strokes = _scaled(draw(), scale)
    box = _box(strokes)
    base = _canvas(photo)
    size = base.shape[:2]
    dots = [(AT[0] + DOT[shape][0] * scale, AT[1] + DOT[shape][1] * scale)] if shape in DOT else []
    letter_ink = _ink(strokes, pen, size, dots)
    wall_ink = _ink(_walls(wall, box, pen), pen, size)
    reading = read_sketch(_page(base, letter_ink, wall_ink))
    alone = _traced(read_sketch(_page(base, wall_ink)), pen + 4) & wall_ink
    grow = cv2.dilate(letter_ink.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    contacts = cv2.connectedComponents((grow & wall_ink).astype(np.uint8))[0] - 1
    x0, y0, x1, y1 = box
    on = [
        c
        for c in reading.cutouts
        if c.read_as == "marker"
        and c.box_px[0] < x1 + 10
        and c.box_px[0] + c.box_px[2] > x0 - 10
        and c.box_px[1] < y1 + 10
        and c.box_px[1] + c.box_px[3] > y0 - 10
    ]
    whole = any(
        c.box_px[0] <= x0 + pen + 2
        and c.box_px[0] + c.box_px[2] >= x1 - pen - 2
        and c.box_px[1] <= y0 + pen + 2
        and c.box_px[1] + c.box_px[3] >= y1 - pen - 2
        for c in on
    )
    traced = _traced(reading, pen + 4)
    own = letter_ink & ~cv2.dilate(wall_ink.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(
        bool
    )
    return Row(
        shape,
        wall,
        scale,
        pen,
        contacts,
        len(on),
        whole,
        float((traced & own).sum() / max(1, own.sum())),
        float((traced & alone).sum() / max(1, alone.sum())),
    )


# ------------------------------------------------------------------- why a piece is turned down
def why(piece, ink, runs, directions, half, width, eps, marker_limit, lifted=None) -> str:
    """`letters.letter`'s tests in order, with the one that turns the piece down."""
    lifted = np.zeros_like(piece) if lifted is None else lifted
    ink = ink | lifted
    wall = runs > 0
    core = letters._grow(wall, half) & ink
    near = letters._grow(wall, half + letters.CUT_PX + 2)
    contact = runs * letters._grow(piece, half + letters.CUT_PX + 2)
    py, px = (float(v.mean()) for v in np.nonzero(piece))
    sides = []
    for r in np.unique(contact[contact > 0]):
        ys, xs = np.nonzero(contact == r)
        v = np.array([ys.mean() - py, xs.mean() - px])
        sides.append((v / max(float(np.hypot(*v)), 1e-9), directions[r]))
    if any(u @ v < -0.5 for (u, _), (v, _) in combinations(sides, 2)):
        return "walls on opposite sides"
    grown = piece | (letters._grow(piece, letters.CUT_PX + 1) & ink & ~core)
    _, labels = cv2.connectedComponents(grown.astype(np.uint8), connectivity=8)
    foot = np.isin(labels, np.unique(labels[piece]))
    ys, xs = np.nonzero(foot | lifted)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    m = letters.CUT_PX + half + 1
    level = any(abs(u[1]) > abs(u[0]) for _, u in sides)
    upright = any(abs(u[0]) >= abs(u[1]) for _, u in sides)
    under = np.zeros_like(ink)
    rows = slice(max(0, y0 - m * level), y1 + m * level + 1)
    under[rows, max(0, x0 - m * upright) : x1 + m * upright + 1] = True
    closed = foot | lifted | (ink & near & under)
    ys, xs = np.nonzero(closed)
    box = np.pad(closed[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1], 2)
    size = Part(box, 2, 2, int(x1 - x0 + 1), int(y1 - y0 + 1))
    hole = max((cv2.contourArea(c) for c in _holes(size)), default=0.0) / (size.w * size.h)
    reach = max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width))
    free = [e for e in stroke_ends(foot | lifted, reach) if not near[e.y, e.x]]
    info = f"{size.w}x{size.h} px, loop {hole:.2f} of box, {len(free)} free ends"
    if lifted.any():
        info += ", with a lifted stroke"
        if max(size.w, size.h) >= marker_limit * width or hole > letters.LIFTED_ROOMY:
            return f"no marker blob with its wall ({info})"
    elif not isinstance(classify(size, width, eps, marker_limit=marker_limit), Marker):
        return f"no marker blob with its wall ({info})"
    cos_min = np.cos(np.radians(ANGLE_MAX))
    parallel = all(e.dx * f.dx + e.dy * f.dy >= cos_min for e, f in combinations(free, 2))
    if len(free) > letters.LETTER_ENDS[1] or (len(free) >= letters.LETTER_ENDS[0] and parallel):
        return f"hatching ({info})"
    if letters._holes(closed) or len(free) >= letters.LETTER_ENDS[0]:
        return f"letter ({info})"
    return f"no loop and under 3 free ends ({info})"


def explain(shape: str, wall: str, scale: float, pen: int) -> None:
    """Print each piece cut off a wall and the test that decides it."""
    seen: list[str] = []
    old_letter, old_at = letters.letter, letters._letters_at
    run = {"min": 0.0}

    def at(mask, others, found_runs, half, run_min, width, *rest):
        run["min"] = run_min
        walls = letters._wall_runs(found_runs, mask.shape, run_min)[0] > 0
        off = mask & ~letters._grow(walls, half + letters.CUT_PX)
        n, _, stats, _ = cv2.connectedComponentsWithStats(off.astype(np.uint8), connectivity=8)
        for i in range(1, n):
            w, h = stats[i][2:4]
            if 4 < max(w, h) < letters.LETTER_MIN * width:
                seen.append(f"  [{run_min:.0f} px walls] piece {w}x{h}: under the nick size")
        return old_at(mask, others, found_runs, half, run_min, width, *rest)

    def traced(piece, *args, **kwargs):
        ys, xs = np.nonzero(piece)
        w, h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
        said = why(piece, *args, **kwargs)
        seen.append(f"  [{run['min']:.0f} px walls] piece {w}x{h}: {said}")
        return old_letter(piece, *args, **kwargs)

    letters.letter, letters._letters_at = traced, at
    try:
        measure(shape, wall, scale, pen, False)
    finally:
        letters.letter, letters._letters_at = old_letter, old_at
    print(f"{shape} on the {wall} wall, scale {scale}, pen {pen}:")
    print("\n".join(dict.fromkeys(seen)) or "  no piece cut off a wall")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="*", help="shapes whose name contains one of these")
    parser.add_argument("--walls", nargs="*", help="only these walls, e.g. floor")
    parser.add_argument("--scales", nargs="*", type=float, default=[0.75, 1.0, 1.5])
    parser.add_argument("--pens", nargs="*", type=int, default=[2, 3, 5])
    parser.add_argument("--photo", action="store_true", help="on the tests' grey photo")
    parser.add_argument("--why", action="store_true")
    args = parser.parse_args()
    shapes = [s for s in SHAPES if not args.only or any(o in s for o in args.only)]
    print(
        "| Shape | Wall | Scale | Pen | Contacts | Marks on it | One mark covers it "
        "| Its ink as walls | Wall kept | Right |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")
    totals: dict[str, list[int]] = {}
    for shape in shapes:
        for wall in [w for w in SHAPES[shape][2] if not args.walls or w in args.walls]:
            for scale in args.scales:
                for pen in args.pens:
                    r = measure(shape, wall, scale, pen, args.photo)
                    ok = r.right(SHAPES[shape][1])
                    totals.setdefault(shape, [0, 0])[0] += ok
                    totals[shape][1] += 1
                    print(
                        f"| {shape} | {wall} | {scale} | {pen} | {r.contacts} | {r.marks} "
                        f"| {'yes' if r.whole else 'no'} | {r.as_wall:.2f} | {r.wall_kept:.2f} "
                        f"| {'yes' if ok else 'NO'} |"
                    )
                    if args.why and not ok:
                        explain(shape, wall, scale, pen)
    print("\n| Shape | Right |\n|---|---|")
    for shape, (ok, n) in totals.items():
        print(f"| {shape} | {ok} / {n} |")


if __name__ == "__main__":
    main()
