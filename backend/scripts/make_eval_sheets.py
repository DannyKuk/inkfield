"""Draws a printable A4 sheet per eval map and the one-page drawing guide: the same every run.

    cd backend && uv run python -m scripts.make_eval_sheets [--out DIR]

Input: the answer keys in tests/fixtures/eval_maps/. Black is what the user copies; grey and blue
are help (grid, scale, gap widths, open wall ends). PNGs carry no metadata.
"""

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from scripts.make_eval_maps import MAPS, OUT, SHIFT

SHEETS = Path(__file__).resolve().parents[2] / "docs" / "evals" / "sheets"
DPI = 150
PX_MM = DPI / 25.4
PAGE_MM = (297.0, 210.0)  # landscape
SCALE_MM = 3.4  # per metre
FRAME = (4.0, 4.0, 76.0, 56.0)  # the drawn part of the map, in the drawing frame
TOP_MM = 24.0  # the map frame's top edge on the page
INK = (0, 0, 0)
GRID = (226, 226, 226)
GRID_10 = (196, 196, 196)
HELP = (40, 120, 220)  # gap widths and open ends: help, not to copy
NOTE = (110, 110, 110)
GAP_SHOWN_M = 10.0  # an open end this close to another wall gets its gap width
COVER_GAP_SHOWN_M = 4.5  # ... and to a cover, only this close: an opening
SHORT_GAP_M = 3.0  # a gap this short has its width written beside it
JOIN_EPS = 1e-6

Point = tuple[float, float]


def font(mm: float) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=round(mm * PX_MM))


def page() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = Image.new("RGB", (round(PAGE_MM[0] * PX_MM), round(PAGE_MM[1] * PX_MM)), "white")
    return im, ImageDraw.Draw(im)


def left_mm() -> float:
    return (PAGE_MM[0] - (FRAME[2] - FRAME[0]) * SCALE_MM) / 2


def to_px(p: Point) -> tuple[float, float]:
    """A point of the drawing frame on the page."""
    x = left_mm() + (p[0] - FRAME[0]) * SCALE_MM
    y = TOP_MM + (p[1] - FRAME[1]) * SCALE_MM
    return x * PX_MM, y * PX_MM


def seg_point(p: Point, a: Point, b: Point) -> Point:
    """The point of segment ab nearest to p."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return (a[0] + t * dx, a[1] + t * dy)


def open_ends(walls: list[tuple[Point, Point]]) -> list[tuple[int, Point]]:
    """Wall ends that touch no other wall: (wall index, end)."""
    out = []
    for i, (a, b) in enumerate(walls):
        for p in (a, b):
            others = (w for j, w in enumerate(walls) if j != i)
            if all(math.dist(p, seg_point(p, *w)) > JOIN_EPS for w in others):
                out.append((i, p))
    return out


def touching(walls: list[tuple[Point, Point]], i: int) -> set[int]:
    """Wall i and the walls it touches."""
    a, b = walls[i]
    out = {i}
    for j, (c, d) in enumerate(walls):
        ends = [(p, (c, d)) for p in (a, b)] + [(q, walls[i]) for q in (c, d)]
        if any(math.dist(p, seg_point(p, *w)) <= JOIN_EPS for p, w in ends):
            out.add(j)
    return out


def gaps(
    walls: list[tuple[Point, Point]], covers: list[list[Point]] = ()
) -> list[tuple[Point, Point]]:
    """Each open end's shortest line to a wall not joined to its own, if short, or to a cover
    if that is nearer and an opening; a pair once."""
    found: list[tuple[Point, Point]] = []
    for i, p in open_ends(walls):
        skip = touching(walls, i)
        near = min(
            (seg_point(p, *w) for j, w in enumerate(walls) if j not in skip),
            key=lambda q: math.dist(p, q),
        )
        edges = [(c[k], c[(k + 1) % len(c)]) for c in covers for k in range(len(c))]
        crate = min((seg_point(p, *e) for e in edges), key=lambda q: math.dist(p, q), default=None)
        if crate and math.dist(p, crate) < min(math.dist(p, near), COVER_GAP_SHOWN_M):
            near = crate
        if math.dist(p, near) > GAP_SHOWN_M:
            continue
        if not any({p, near} == {a, b} for a, b in found):
            found.append((p, near))
    return found


def metres(d: float) -> str:
    return f"{d:.0f} m" if abs(d - round(d)) < 0.05 else f"{d:.1f} m"


def dashed(draw: ImageDraw.ImageDraw, a, b, width: int, dash: float = 9.0) -> None:
    length = math.dist(a, b)
    steps = max(1, int(length / dash))
    for k in range(0, steps, 2):
        t0, t1 = k / steps, min(1.0, (k + 1) / steps)
        p = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
        q = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
        draw.line([p, q], fill=HELP, width=width)


def draw_grid(draw: ImageDraw.ImageDraw) -> None:
    x0, y0, x1, y1 = FRAME
    for x in range(int(x0), int(x1) + 1, 2):
        draw.line([to_px((x, y0)), to_px((x, y1))], fill=GRID_10 if x % 10 == 0 else GRID, width=1)
    for y in range(int(y0), int(y1) + 1, 2):
        draw.line([to_px((x0, y)), to_px((x1, y))], fill=GRID_10 if y % 10 == 0 else GRID, width=1)


def draw_scale(draw: ImageDraw.ImageDraw, at_mm: Point) -> None:
    x, y = (v * PX_MM for v in at_mm)
    length = 10 * SCALE_MM * PX_MM
    draw.rectangle([x, y, x + length / 2, y + 0.8 * PX_MM], fill=NOTE)
    draw.rectangle([x + length / 2, y, x + length, y + 0.8 * PX_MM], outline=NOTE, width=2)
    draw.text(
        (x + length + 2 * PX_MM, y + 0.4 * PX_MM), "10 m", fill=NOTE, font=font(3.2), anchor="lm"
    )


def drawn(layout: dict) -> tuple[list, list, dict]:
    """The layout back in the drawing frame."""

    def p(q) -> Point:
        return (round(q[0] - SHIFT, 6), round(q[1] - SHIFT, 6))

    walls = [(p(w["a"]), p(w["b"])) for w in layout["walls"]]
    covers = [([p(q) for q in c["points"]], c["height"]) for c in layout["covers"]]
    return walls, covers, {k: p(v) for k, v in layout["markers"].items()}


def sheet(number: int, title: str, layout: dict) -> Image.Image:
    walls, covers, markers = drawn(layout)
    im, draw = page()
    draw_grid(draw)
    for a, b in gaps(walls, [pts for pts, _ in covers]):
        pa, pb = to_px(a), to_px(b)
        dashed(draw, pa, pb, width=3)
        mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)
        if math.dist(a, b) < SHORT_GAP_M:  # beside the line, off the end's ring
            level = abs(pb[0] - pa[0]) >= abs(pb[1] - pa[1])  # below a level gap, else left of it
            mid = (mid[0], mid[1] + 5 * PX_MM) if level else (mid[0] - 7 * PX_MM, mid[1])
        label = metres(math.dist(a, b))
        box = draw.textbbox(mid, label, font=font(3.0), anchor="mm")
        draw.rectangle([box[0] - 4, box[1] - 2, box[2] + 4, box[3] + 2], fill="white")
        draw.text(mid, label, fill=HELP, font=font(3.0), anchor="mm")
    wall_px = round(1.0 * PX_MM)
    for a, b in walls:
        draw.line([to_px(a), to_px(b)], fill=INK, width=wall_px)
        for q in (a, b):
            x, y = to_px(q)
            r = wall_px / 2
            draw.ellipse([x - r, y - r, x + r, y + r], fill=INK)
    for _, p in open_ends(walls):
        x, y = to_px(p)
        r = 2.2 * PX_MM
        draw.ellipse([x - r, y - r, x + r, y + r], outline=HELP, width=3)
    for points, _height in covers:
        draw.polygon([to_px(q) for q in points], outline=INK, width=round(0.7 * PX_MM))
    letters = {"spawn_a": "A", "spawn_b": "B", "objective": "X"}
    for key, letter in letters.items():
        draw.text(to_px(markers[key]), letter, fill=INK, font=font(8.0), anchor="mm")
    margin = 10 * PX_MM
    head = f"Eval map {number} of {len(MAPS)}: {title}"
    draw.text((margin, 9 * PX_MM), head, fill=NOTE, font=font(5.0), anchor="lm")
    hint = "Copy only the black. Blue = gap widths and open wall ends (help, don't draw)."
    draw.text((margin, 16 * PX_MM), hint, fill=NOTE, font=font(3.4), anchor="lm")
    draw_scale(draw, (PAGE_MM[0] - 62, 8.6))
    return im


GUIDE = [
    ("What to draw", None),
    ("Copy each sheet by hand on plain white A4 paper, landscape, with a dark pen.", None),
    ("Lines 1 mm or thinner: a thick marker turns a small box into a blob.", None),
    ("Freehand, not ruler-straight: wobbly lines are part of the test.", None),
    ("Copy only the black. The grey grid, the blue gap widths and the blue rings are help.", None),
    ("Draw at about the sheet's size, and keep 1.5 cm free at every paper edge.", None),
    ("Walls", "wall"),
    ("One stroke per wall. Where two walls meet, let the lines touch.", None),
    ("Leave every gap as wide as the sheet shows (the blue number, in metres).", None),
    ("A wall end with a blue ring stays free: it touches nothing.", None),
    ("Covers: closed outlines, never filled in", "covers"),
    ("Small box (up to about 1.5 cm, a fingertip) = low cover: blocks walking, not sight.", None),
    ("Long box (about 4 cm long) = full cover: blocks both. Nothing in between.", None),
    ("Close each box: the end of the line meets its start.", None),
    ("Letters", "letters"),
    (
        "Capital A (team A's spawn), B (team B's spawn) and X (the objective), about 1 cm tall.",
        None,
    ),
    ("Each letter stands free: it touches no wall or box, centred where the sheet has it.", None),
    ("No other writing on the page (no names, numbers or arrows).", None),
    ("Photo", None),
    ("From straight above, the whole sheet in the frame and filling most of it, even light.", None),
    ("Before a photo is committed: scripts/strip_metadata.py photo.jpg photo.png", None),
]


def guide() -> Image.Image:
    im = Image.new("RGB", (round(210 * PX_MM), round(297 * PX_MM)), "white")
    draw = ImageDraw.Draw(im)
    x, y = 16 * PX_MM, 20 * PX_MM
    draw.text((x, y), "Drawing guide for the 8 eval maps", fill=INK, font=font(7.0), anchor="lm")
    y += 13 * PX_MM
    for text, example in GUIDE:
        heading = example is not None or text in ("What to draw", "Photo")
        if heading:
            y += 4 * PX_MM
            draw.text((x, y), text, fill=INK, font=font(5.0), anchor="lm")
            y += 8 * PX_MM
            if example:
                y = draw_example(draw, example, x, y)
            continue
        draw.text((x + 3 * PX_MM, y), "- " + text, fill=(40, 40, 40), font=font(3.6), anchor="lm")
        y += 6.5 * PX_MM
    return im


def draw_example(draw: ImageDraw.ImageDraw, kind: str, x: float, y: float) -> float:
    """A small drawn example at the sheet's scale; returns the next line's y."""
    m = SCALE_MM * PX_MM
    left = x + 6 * PX_MM
    if kind == "wall":
        mid = y + 4 * PX_MM
        draw.line([(left, mid), (left + 14 * m, mid)], fill=INK, width=round(PX_MM))
        draw.line([(left + 20 * m, mid), (left + 34 * m, mid)], fill=INK, width=round(PX_MM))
        dashed(draw, (left + 14 * m, mid), (left + 20 * m, mid), width=3)
        draw.text((left + 17 * m, mid - 4 * PX_MM), "6 m", fill=HELP, font=font(3.0), anchor="mm")
        draw.text(
            (left + 38 * m, mid), "two walls with a 6 m gap", fill=NOTE, font=font(3.4), anchor="lm"
        )
        return y + 12 * PX_MM
    if kind == "covers":
        width = round(0.7 * PX_MM)
        draw.rectangle([left, y, left + 4 * m, y + 4 * m], outline=INK, width=width)
        draw.text((left + 6 * m, y + 2 * m), "low", fill=NOTE, font=font(3.4), anchor="lm")
        draw.rectangle(
            [left + 16 * m, y + 0.5 * m, left + 28 * m, y + 3.5 * m], outline=INK, width=width
        )
        draw.text((left + 30 * m, y + 2 * m), "full", fill=NOTE, font=font(3.4), anchor="lm")
        return y + 4 * m + 7 * PX_MM
    for k, letter in enumerate("ABX"):
        draw.text(
            (left + k * 12 * PX_MM, y + 4 * PX_MM), letter, fill=INK, font=font(8.0), anchor="mm"
        )
    return y + 12 * PX_MM


def save(im: Image.Image, path: Path) -> None:
    clean = Image.new("RGB", im.size)
    clean.paste(im)
    clean.save(path, "PNG", optimize=True)  # no text, EXIF or size chunks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=SHEETS)
    out = ap.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    for number, m in enumerate(MAPS, 1):
        layout = json.loads((OUT / f"{m.name}.layout.json").read_text())
        save(sheet(number, m.title, layout), out / f"{m.name}.png")
    save(guide(), out / "guide.png")


if __name__ == "__main__":
    main()
