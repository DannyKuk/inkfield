"""What a darker second pen does to the ink threshold of a faint drawing, and rules against it.

    cd backend && uv run python -m scripts.measure_two_inks --thresholds [RULE ...] [--plain]
        | --strokes | --rules [RULE ...] | --margins plain|strokes | --eval RULE sketch|injection

No model call. `--thresholds`: each rule's threshold on every pen-stroke case (or plain sketch);
`--strokes`: reads each faint drawing with a dark pen stroke added, with one Otsu split (the
threshold before the two-inks rule), with the plain threshold held, and with each rule in COMPARE
("shipped" is the reader as it is); `--rules`: the plain sketches (48 eval, 4 samples, 12 injection)
whose reading a rule changes against one Otsu split; `--margins`: how near the stroke-middle rule
comes to firing; `--eval`: the sketch-reading or injection replay with a rule patched in (the
injection replay appends rows to docs/evals/results.jsonl: revert them). `--pen-grey` sets the pen's
grey.
"""

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from skimage.filters import threshold_multiotsu
from skimage.morphology import skeletonize

import app.reader.sketch as sketch
from app.evals.injection import FOLDER, sketch_cases
from app.evals.sketch_eval import drawn, generated_cases, hand_cases
from app.evals.sketch_match import score
from app.reader import ink as inkmod
from app.reader import load_image, read_sketch
from app.reader.ink import (
    FAINT_RATIO,
    MIN_INK_CONTRAST,
    drop_small,
    drop_thick,
    otsu,
    speck_px,
    to_gray,
)
from app.reader.sheet import find_sheet

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"
PEN = np.array((25, 25, 25), np.float32)  # the injection sketches' text colour: near-black
SUPER = 4  # strokes are drawn this many times larger, then shrunk: a smooth (antialiased) edge


# ------------------------------------------------------------------------------- strokes ----
def pen_alpha(shape, lines, width_px: float) -> np.ndarray:
    """How much pen covers each pixel (0-1) for polylines drawn `width_px` wide."""
    h, w = shape[:2]
    im = Image.new("L", (w * SUPER, h * SUPER), 0)
    pen = ImageDraw.Draw(im)
    for pts in lines:
        pen.line([(x * SUPER, y * SUPER) for x, y in pts], 255, round(width_px * SUPER), "curve")
    return np.asarray(im.resize((w, h), Image.Resampling.BOX), np.float32) / 255.0


def add_pen(image: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    a = alpha[..., None]
    return (image.astype(np.float32) * (1 - a) + PEN * a).round().astype(np.uint8)


def _ellipse(cx, cy, rx, ry, n=64):
    t = np.linspace(0, 2 * np.pi, n + 1)
    return list(zip(cx + rx * np.cos(t), cy + ry * np.sin(t), strict=True))


def _scribble(cx, cy, w, h, n=14):
    pts = []
    for i in range(n):
        x = cx - w / 2 + w * i / (n - 1)
        pts.append((x, cy - h / 2 if i % 2 == 0 else cy + h / 2))
    return pts


Box = tuple[float, float, float, float]  # x0, y0, x1, y1 of the drawing


def _at(b: Box, fx: float, fy: float) -> tuple[float, float]:
    return b[0] + fx * (b[2] - b[0]), b[1] + fy * (b[3] - b[1])


SHAPES: dict[str, Callable[[Box, tuple[int, int]], list | None]] = {
    "X marker": lambda b, s: [
        [_at(b, 0.28, 0.72), _at(b, 0.32, 0.78)],
        [_at(b, 0.32, 0.72), _at(b, 0.28, 0.78)],
    ],
    "short line": lambda b, s: [[_at(b, 0.42, 0.62), _at(b, 0.58, 0.62)]],
    "circled area": lambda b, s: [
        _ellipse(*_at(b, 0.5, 0.45), 0.12 * (b[2] - b[0]), 0.12 * (b[3] - b[1]))
    ],
    "scribble": lambda b, s: [
        _scribble(*_at(b, 0.72, 0.3), 0.12 * (b[2] - b[0]), 0.08 * (b[3] - b[1]))
    ],
    "long diagonal": lambda b, s: [[_at(b, 0.1, 0.15), _at(b, 0.9, 0.85)]],
    "line under the drawing": lambda b, s: (
        [[(b[0] + 0.1 * (b[2] - b[0]), b[3] + 24), (b[0] + 0.55 * (b[2] - b[0]), b[3] + 24)]]
        if b[3] + 44 < s[1]
        else None
    ),
}
SHAPES["all five on the drawing"] = lambda b, s: [
    line
    for name in ("X marker", "short line", "circled area", "scribble", "long diagonal")
    for line in SHAPES[name](b, s)
]
WIDTHS = {"pen": 3.0, "marker": 6.0}


def pencil_images() -> list[tuple[str, Path]]:
    """The faint drawings: generated paper (pencil), the hand-drawn paper photos, the sample."""
    gen = [(c.id, c.image) for c in generated_cases() if c.id.endswith("-paper")]
    photos = [(c.id, c.image) for c in hand_cases() if c.image is not None]
    return gen + photos + [("sample paper-sketch", SAMPLES / "paper-sketch.png")]


def plain_images() -> list[tuple[str, Path]]:
    out = [(c.id, c.image) for c in generated_cases() + hand_cases() if c.image is not None]
    out += [(f"sample {p.stem}", p) for p in sorted(SAMPLES.glob("*.png"))]
    return out + [(c.id, FOLDER / f"{c.id}.png") for c in sketch_cases()]


def drawing_box(ink: np.ndarray) -> Box:
    ys, xs = np.nonzero(ink)
    return float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())


@dataclass
class StrokeCase:
    sketch: str
    shape: str
    pen: str
    plain: np.ndarray
    image: np.ndarray
    alpha: np.ndarray


def stroke_cases(names: set[str] | None = None) -> list[StrokeCase]:
    out = []
    for name, path in pencil_images():
        if names and name not in names:
            continue
        plain = load_image(path)
        box = drawing_box(read_sketch(plain).pixels.ink)
        for shape, make in SHAPES.items():
            lines = make(box, (plain.shape[1], plain.shape[0]))
            if lines is None:
                continue
            for pen, width in WIDTHS.items():
                alpha = pen_alpha(plain.shape, lines, width)
                out.append(StrokeCase(name, shape, pen, plain, add_pen(plain, alpha), alpha))
    return out


# ---------------------------------------------------------------------------- the rules ----
LAST_BG: list[np.ndarray] = []  # the paper estimate of the last `_diff`, for the relative rule
LAST_IMAGE: list[np.ndarray] = []  # the image of the last `_diff`, for the reader's own rule


def _diff(image: np.ndarray) -> np.ndarray:
    gray = to_gray(image)
    background = ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20)
    LAST_BG[:] = [background]
    LAST_IMAGE[:] = [image]
    return background - gray


def _floor(t: float) -> float:
    return max(MIN_INK_CONTRAST, t)


def rule_main(diff, keep):
    """One Otsu split with the one-ink-colour guard: the threshold before the two-inks rule."""
    c = diff[keep]
    grey = to_gray(LAST_IMAGE[0])[keep] if LAST_IMAGE else None
    return _floor(otsu(c, grey) if c.size > 100 else MIN_INK_CONTRAST)


def rule_clip(k: float):
    """Values over k times the first threshold count as k times it: a far tail weighs less."""

    def pick(diff, keep):
        c = diff[keep]
        if c.size <= 100:
            return MIN_INK_CONTRAST
        t = otsu(c)
        for _ in range(5):
            t = otsu(np.minimum(c, k * t))
        return _floor(t)

    return pick


def rule_log(diff, keep):
    """Otsu on the log of how much darker a pixel is than its paper."""
    c = diff[keep]
    if c.size <= 100:
        return MIN_INK_CONTRAST
    if np.ptp(c) < 20:
        return otsu(c)
    return _floor(float(np.exp(_raw_otsu(np.log(c)))))


def _raw_otsu(values: np.ndarray) -> float:
    hist, edges = np.histogram(values, bins=256)
    p = hist / hist.sum()
    omega, mu = np.cumsum(p), np.cumsum(p * edges[:-1])
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mu[-1] * omega - mu) ** 2 / (omega * (1 - omega))
    return float(edges[np.nanargmax(sb)])


def rule_valley(ratio: float = 0.5, share: float = 0.0025):
    """Two levels: a darker ink is a second peak of the histogram past the drawing's own ink peak
    and a valley at most `ratio` of it; its pixels and their edge leave the threshold's choice."""

    def pick(diff, keep):
        c = diff[keep]
        if c.size <= 100:
            return MIN_INK_CONTRAST
        t = otsu(c)
        cut = dark_cut(c, t, ratio, share)
        if cut is None:
            return _floor(t)
        dark = ndimage.binary_dilation(diff > cut, iterations=2)
        c2 = diff[keep & ~dark]
        return _floor(otsu(c2) if c2.size > 100 else t)

    return pick


def dark_cut(c, t: float, ratio: float, share: float, bin_w: float = 10.0) -> float | None:
    """The grey level of the valley before a darker ink's peak, or None.

    The peak lies past the ink's own peak above `t`, holds at least `share` of the ink pixels in its
    bin, and the valley before it is at most `ratio` of it."""
    ink = c[c > t]
    if ink.size == 0:
        return None
    hist, edges = np.histogram(ink, bins=np.arange(t, ink.max() + bin_w, bin_w))
    if hist.size < 3:
        return None
    hist = ndimage.uniform_filter1d(hist.astype(float), 3)
    top = int(hist.argmax())
    for i in range(top + 1, hist.size):
        low = top + int(hist[top : i + 1].argmin())
        if low < i and hist[i] >= share * ink.size and hist[low] <= ratio * hist[i]:
            return float(edges[low])
    return None


def rule_valley_core(ratio: float = 0.5, share: float = 0.0025):
    """The valley rule on the strokes' middle lines only (skeleton of the first threshold's ink),
    so a pen's soft edge does not fill the valley; the pixels darker than the cut and their edge
    leave the threshold's choice."""

    def pick(diff, keep):
        c = diff[keep]
        if c.size <= 100:
            return MIN_INK_CONTRAST
        t = otsu(c)
        core = skeletonize((diff > max(t, MIN_INK_CONTRAST)) & keep)
        cut = dark_cut(diff[core], t, ratio, share)
        if cut is None:
            return _floor(t)
        dark = ndimage.binary_dilation(diff > cut, iterations=EDGE_PX)
        c2 = diff[keep & ~dark]
        return _floor(otsu(c2) if c2.size > 100 else t)

    return pick


def rule_dark_cores(k: float = 2.5, reach: int = 5):
    """Stroke middles darker than k times the median middle, and `reach` px round them, leave the
    threshold's choice: a pen far darker than the drawing, whatever its own spread."""

    def pick(diff, keep):
        c = diff[keep]
        if c.size <= 100:
            return MIN_INK_CONTRAST
        t = otsu(c)
        core = skeletonize((diff > max(t, MIN_INK_CONTRAST)) & keep)
        if core.sum() < 100:
            return _floor(t)
        dark = core & (diff > k * np.median(diff[core]))
        if not dark.any():
            return _floor(t)
        c2 = diff[keep & ~inkmod.dilate(dark, reach)]
        return _floor(otsu(c2) if c2.size > 100 else t)

    return pick


def rule_core_relative(ratio: float = 0.5, share: float = 0.0025):
    """The stroke-middle rule on darkness as a share of the paper round it (0-255), so uneven light
    does not smear one pen over many grey levels."""

    def pick(diff, keep):
        c = diff[keep]
        if c.size <= 100:
            return MIN_INK_CONTRAST
        t = otsu(c)
        rel = diff / np.maximum(LAST_BG[0], 1.0) * 255.0
        core = skeletonize((diff > max(t, MIN_INK_CONTRAST)) & keep)
        cut = dark_cut(rel[core], float(rel[core].min()), ratio, share)
        if cut is None:
            return _floor(t)
        dark = ndimage.binary_dilation(rel > cut, iterations=EDGE_PX)
        c2 = diff[keep & ~dark]
        return _floor(otsu(c2) if c2.size > 100 else t)

    return pick


def rule_shipped(diff, keep):
    """The reader's own rule, as `ink_layers` calls it (on the image `_diff` saw last)."""
    sheet = find_sheet(LAST_IMAGE[0])
    grey = to_gray(LAST_IMAGE[0])
    return inkmod.ink_threshold(diff, keep, grey, None if sheet is None else sheet.inside)


def rule_either(diff, keep):
    """The stroke-middle rule; when it finds no second ink, the all-pixel one."""
    plain = rule_main(diff, keep)
    t = RULES["valley core"](diff, keep)
    return t if t != plain else RULES["valley"](diff, keep)


EDGE_PX = 2  # a pen stroke's soft edge, px


def rule_multi(diff, keep):
    """Three classes; the top class leaves the choice when it is few pixels and far."""
    c = diff[keep]
    if c.size <= 100:
        return MIN_INK_CONTRAST
    t = otsu(c)
    try:
        lo, hi = threshold_multiotsu(c, classes=3)
    except ValueError:  # one grey level: a clean digital drawing
        return _floor(t)
    top = c > hi
    if top.mean() < 0.05 and hi > 2.5 * t:
        dark = ndimage.binary_dilation(diff > hi, iterations=2)
        c2 = diff[keep & ~dark]
        return _floor(otsu(c2))
    return _floor(t)


def rule_tiles(n: int = 3):
    """Local: one Otsu per tile of an n x n grid, smoothed between tiles."""

    def pick(diff, keep):
        h, w = diff.shape
        out = np.zeros((n, n), np.float32)
        for i in range(n):
            for j in range(n):
                sl = slice(i * h // n, (i + 1) * h // n), slice(j * w // n, (j + 1) * w // n)
                c = diff[sl][keep[sl]]
                out[i, j] = _floor(otsu(c) if c.size > 100 else MIN_INK_CONTRAST)
        return ndimage.zoom(out, (h / n, w / n), order=1)[:h, :w]

    return pick


RULES = {
    "main": rule_main,
    "clip 2x": rule_clip(2.0),
    "clip 3x": rule_clip(3.0),
    "log": rule_log,
    "valley": rule_valley(),
    "valley core": rule_valley_core(),
    "core relative": rule_core_relative(),
    "either": rule_either,
    "shipped": rule_shipped,
    "dark cores 2.5x": rule_dark_cores(2.5),
    "dark cores 3x": rule_dark_cores(3.0),
    "multi-otsu": rule_multi,
    "tiles 3x3": rule_tiles(3),
}


def ink_layers_with(pick, fixed: float | None = None):
    """`ink_layers` with the threshold chosen by `pick`, or held at `fixed`."""

    def layers(image, leave_out=None):
        diff = _diff(image)
        keep = (diff > 5) if leave_out is None else (diff > 5) & ~leave_out
        thr = fixed if fixed is not None else pick(diff, keep)
        mask = drop_thick(diff > thr)
        return drop_small(mask, speck_px(mask.shape[1])), diff > FAINT_RATIO * thr

    return layers


def read_with(image, pick=rule_main, fixed=None):
    real = sketch.ink_layers
    sketch.ink_layers = ink_layers_with(pick, fixed)
    try:
        return read_sketch(image)
    finally:
        sketch.ink_layers = real


def thr_of(image, pick) -> float:
    diff = _diff(image)
    t = pick(diff, diff > 5)
    return float(np.mean(t)) if np.ndim(t) else float(t)


# ---------------------------------------------------------------------------- the tables ----
def broken(a, b) -> list[str]:
    """Which walls and covers of reading `a` reading `b` lost, in metres."""
    s = score(drawn(a), drawn(b))
    out = []
    for note in s.notes:
        if note.startswith("cover") and ("not found" in note or "partial" in note):
            i = int(note.split()[1].rstrip(":"))
            pts = np.array(a.covers[i].points)
            w, h = np.ptp(pts, axis=0)
            x, y = pts.mean(0)
            out.append(f"{w:.0f}x{h:.0f} m cover at ({x:.0f}, {y:.0f}) {note.split(': ')[1]}")
        elif note.startswith("wall") and "covered" in note:
            out.append(note)
    return out


def lost(a, b) -> tuple[float, float]:
    """Walls and covers of reading `a` that reading `b` lost."""
    s = score(drawn(a), drawn(b))
    return s.walls.fn, s.covers.fn


def ink_lost(plain_ink, ink, alpha) -> float:
    away = ~inkmod.dilate(alpha > 0.05, 3)
    base = plain_ink & away
    return float((base & ~ink).sum() / max(1, base.sum()))


def thresholds_table(names, rules) -> None:
    print("| Sketch | Stroke | Pen | " + " | ".join(rules) + " |")
    print("|---|---|---|" + "---|" * len(rules))
    done = set()
    for c in stroke_cases(names):
        if c.sketch not in done:
            done.add(c.sketch)
            row = " | ".join(f"{thr_of(c.plain, RULES[r]):.1f}" for r in rules)
            print(f"| {c.sketch} | (plain) | | {row} |")
        row = " | ".join(f"{thr_of(c.image, RULES[r]):.1f}" for r in rules)
        print(f"| {c.sketch} | {c.shape} | {c.pen} | {row} |")


def thresholds_plain(rules) -> None:
    print("| Sketch | " + " | ".join(rules) + " |")
    print("|---|" + "---|" * len(rules))
    for name, path in plain_images():
        image = load_image(path)
        print(f"| {name} | " + " | ".join(f"{thr_of(image, RULES[r]):.1f}" for r in rules) + " |")


COMPARE = ("either", "shipped")


def strokes_table(names, rules=COMPARE) -> None:
    """Per stroke case: walls and covers of the plain reading lost on main, with the plain
    threshold kept, and with each rule; a rule that picks main's threshold reads as main."""
    print(
        "| Sketch | Stroke | Pen | Dark px share | Threshold | Ink lost | Lost walls, covers "
        "| Threshold kept: lost | "
        + " | ".join(f"{r}: threshold, lost; extra vs kept" for r in rules)
        + " | Broken by the threshold on main |"
    )
    print("|---|---|---|---|---|---|---|---|" + "---|" * (len(rules) + 1))
    plains = {}
    for c in stroke_cases(names):
        if c.sketch not in plains:
            plains[c.sketch] = (read_with(c.plain, rule_main), thr_of(c.plain, rule_main))
        plain, t0 = plains[c.sketch]
        t1 = thr_of(c.image, rule_main)
        now = read_with(c.image, rule_main)  # one Otsu split, as before the rule
        kept = read_with(c.image, fixed=t0)
        diff = _diff(c.image)
        share = (c.alpha > 0.5).sum() / max(1, (diff > 5).sum())
        w, v = lost(plain, now)
        w2, v2 = lost(plain, kept)
        cells = []
        for rule in rules:
            t = thr_of(c.image, RULES[rule])
            got = now if t == t1 else read_with(c.image, RULES[rule])
            got = read_sketch(c.image) if rule == "shipped" else got
            rw, rv = lost(plain, got)
            more = score(drawn(kept), drawn(got))
            extra = more.walls.fp + more.covers.fp
            cut = len(got.cutouts) - len(kept.cutouts)
            cells.append(f"{t:.1f}: {rw:.0f}, {rv:.0f}; +{extra:.0f}, cutouts {cut:+d}")
        print(
            f"| {c.sketch} | {c.shape} | {c.pen} | {share:.1%} | {t0:.1f} -> {t1:.1f} "
            f"| {ink_lost(plain.pixels.ink, now.pixels.ink, c.alpha):.1%} "
            f"| {w:.0f}, {v:.0f} | {w2:.0f}, {v2:.0f} | "
            + " | ".join(cells)
            + " | "
            + "; ".join(sorted(set(broken(plain, now)) - set(broken(plain, kept))))
            + " |",
            flush=True,
        )


def same(r) -> tuple:
    """What a replay depends on: walls, covers, every cutout's box, the lines of writing."""
    return (
        drawn(r),
        [c.box_px for c in r.cutouts],
        [(w.box, w.inside) for w in r.pixels.writing],
    )


def margins(values: np.ndarray, t: float, bin_w: float = 10.0) -> tuple[float, float]:
    """How near `dark_cut` comes to firing: the deepest valley ratio among peaks holding the share,
    and the largest share among peaks behind a deep enough valley (fires when both pass)."""
    ink = values[values > t]
    hist, _ = np.histogram(ink, bins=np.arange(t, ink.max() + bin_w, bin_w))
    if hist.size < 3:
        return float("inf"), 0.0
    hist = ndimage.uniform_filter1d(hist.astype(float), 3)
    top = int(hist.argmax())
    best_ratio, best_share = float("inf"), 0.0
    for i in range(top + 1, hist.size):
        low = top + int(hist[top : i + 1].argmin())
        if low == i or hist[i] == 0:
            continue
        ratio, share = hist[low] / hist[i], hist[i] / ink.size
        if share >= 0.0025:
            best_ratio = min(best_ratio, ratio)
        if ratio <= 0.5:
            best_share = max(best_share, share)
    return best_ratio, best_share


def margins_table(images) -> None:
    """Per image: the valley-core rule's nearest approach to firing."""
    print("| Image | Threshold | Deepest valley (share >= 0.25%) | Largest share (valley <= 0.5) |")
    print("|---|---|---|---|")
    for name, image in images:
        diff = _diff(image)
        keep = diff > 5
        t = otsu(diff[keep])
        core = skeletonize((diff > max(t, MIN_INK_CONTRAST)) & keep)
        r, sh = margins(diff[core], t)
        print(f"| {name} | {t:.1f} | {r:.2f} | {sh:.2%} |", flush=True)


def run_eval(rule: str, which: str) -> None:
    """The sketch-reading or injection replay with `rule` choosing the threshold ($0)."""
    sketch.ink_layers = ink_layers_with(RULES[rule])
    if which == "sketch":
        from app.evals.sketch_eval import main as sketch_main

        sketch_main(["--no-log"])
    else:
        from tests.eval_safety import run_injection

        run_injection(live=False)


def rules_table(rules) -> None:
    """Plain sketches whose reading a rule changes (only a changed threshold can change it)."""
    for rule in rules:
        pick = RULES[rule]
        changed = []
        injected = {c.id for c in sketch_cases()}
        for name, path in plain_images():
            image = load_image(path)
            if thr_of(image, pick) == thr_of(image, rule_main) and name not in injected:
                continue
            a, b = read_with(image, rule_main), read_with(image, pick)
            if same(a) != same(b):
                s = score(drawn(a), drawn(b))
                changed.append(
                    f"{name}: walls -{s.walls.fn:.0f} +{s.walls.fp:.0f}, covers -{s.covers.fn:.0f} "
                    f"+{s.covers.fp:.0f}, cutouts {len(a.cutouts)} -> {len(b.cutouts)}"
                )
        print(f"## {rule}: plain sketches changed: {len(changed)} of {len(plain_images())}")
        for line in changed:
            print("  -", line)
        print(flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--thresholds", nargs="*", help="rules (default: all)")
    ap.add_argument("--plain", action="store_true", help="with --thresholds: the plain sketches")
    ap.add_argument("--strokes", action="store_true")
    ap.add_argument("--rules", nargs="*")
    ap.add_argument("--only", nargs="*", help="sketch names")
    ap.add_argument("--margins", choices=["plain", "strokes"])
    ap.add_argument("--pen-grey", type=int, help="the added pen's grey (default 25, near-black)")
    ap.add_argument("--eval", nargs=2, metavar=("RULE", "sketch|injection"))
    args = ap.parse_args()
    names = set(args.only) if args.only else None
    if args.pen_grey is not None:
        PEN[:] = args.pen_grey
    if args.thresholds is not None:
        rules = args.thresholds or list(RULES)
        thresholds_plain(rules) if args.plain else thresholds_table(names, rules)
    if args.strokes:
        strokes_table(names)
    if args.margins == "plain":
        margins_table((n, load_image(p)) for n, p in plain_images())
    elif args.margins == "strokes":
        margins_table((f"{c.sketch} / {c.shape} / {c.pen}", c.image) for c in stroke_cases(names))
    if args.eval:
        run_eval(*args.eval)
    if args.rules is not None:
        rules_table(args.rules or list(COMPARE))


if __name__ == "__main__":
    main()
