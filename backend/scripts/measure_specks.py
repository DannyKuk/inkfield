"""Sizes of the small parts the reader cuts out, on every eval sketch: specks against real drawings.

    cd backend && uv run python -m scripts.measure_specks [--trace NAME] [--rows]

Each cutout is a letter (it stands on a key marker), a cover, a wall piece, a blob that gives back
walls or a cover, or a speck (a marker blob with nothing to give back that is no letter). Sizes are
the part's long side over the image width, the pen width and the drawing's long side.
"""

import argparse
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from app.evals.sketch_eval import drawn, generated_cases, hand_cases
from app.evals.sketch_fit import fit_key, place
from app.evals.sketch_match import letter_truth
from app.reader import load_image, read_sketch
from app.reader.ink import MIN_INK_CONTRAST, drop_thick, otsu, pen_px, speck_px, to_gray
from app.reader.parts import SPECK, close_pen_gaps, connected_parts, touches_edge


@dataclass(frozen=True)
class Small:
    case: str
    kind: str  # letter, cover, wall, blob, speck
    long_px: int
    area_px: int
    width_share: float
    pen_widths: float
    drawing_share: float
    box: tuple[int, int, int, int]
    own_ink: int  # pen ink under the part itself, as the speck rule counts it


def drawing_px(ink: np.ndarray, width: int, height: int) -> int:
    """Long side of the box round every part at least `SPECK` of the width, as `marker_max` does."""
    parts = [p for p in connected_parts(close_pen_gaps(ink)) if not touches_edge(p, width, height)]
    boxes = [p for p in parts if max(p.w, p.h) >= SPECK * width]
    if not boxes:
        return width
    return max(
        max(p.x + p.w for p in boxes) - min(p.x for p in boxes),
        max(p.y + p.h for p in boxes) - min(p.y for p in boxes),
    )


def raw_parts(image: np.ndarray) -> np.ndarray:
    """Pixel areas of the ink's parts before the speck floor, as `ink_layers` sees them."""
    gray = to_gray(image)
    background = ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20)
    diff = background - gray
    keep = diff > 5
    candidates = diff[keep]
    thr = max(
        MIN_INK_CONTRAST,
        otsu(candidates, gray[keep]) if candidates.size > 100 else MIN_INK_CONTRAST,
    )
    labels, _ = ndimage.label(drop_thick(diff > thr), structure=np.ones((3, 3)))
    return np.bincount(labels.ravel())[1:]


def kind_of(cutout, key) -> str:
    if letter_truth(key, cutout.position[:2]) != "other":
        return "letter"
    if cutout.read_as != "marker":
        return {"cover": "cover", "walls": "wall"}[cutout.read_as]
    return "blob" if cutout.fallback_cover or cutout.fallback_walls else "speck"


def measure(case) -> tuple[list[Small], dict]:
    image = load_image(case.image)
    reading = read_sketch(image)
    px = reading.pixels
    width, height = px.size_px
    ink = px.ink & ~px.outside_ink if px.outside_ink is not None else px.ink
    pen, reach = pen_px(ink), drawing_px(ink, width, height)
    key = case.key
    if case.kind == "hand-drawn":
        fit = fit_key(case.key, drawn(reading))
        key = place(case.key, fit.map) if fit.ok else key
    out = []
    for c in reading.cutouts:
        x, y, w, h = c.box_px
        long = max(w, h)
        area = int(close_pen_gaps(ink)[y : y + h, x : x + w].sum())
        out.append(
            Small(
                case.id, kind_of(c, key), long, area, long / width, long / pen, long / reach,
                (x, y, w, h), c.ink_px,
            )
        )  # fmt: skip
    scale = width / reading.size_m[0]
    info = {
        "width": width,
        "pen": pen,
        "reach": reach,
        "speck_px": speck_px(width),
        "cover_min_px": min((_long(pts) * scale for pts, _ in key.covers), default=float("nan")),
        "wall_min_px": min(
            (np.hypot(a[0] - b[0], a[1] - b[1]) * scale for a, b in key.walls),
            default=float("nan"),
        ),
    }
    return out, info


def _long(points) -> float:
    xs, ys = zip(*points, strict=True)
    return max(max(xs) - min(xs), max(ys) - min(ys))


def trace(name: str) -> None:
    """One sketch step by step: where its specks come from."""
    case = {c.id: c for c in generated_cases() + hand_cases()}[name]
    image = load_image(case.image)
    sizes = raw_parts(image)
    floor = speck_px(image.shape[1])
    print(f"{name}: width {image.shape[1]} px, speck floor {floor} px of ink (an area)")
    print(
        f"ink parts before the floor: {len(sizes)}; under {floor} px: {(sizes < floor).sum()}; "
        f"{floor} to 39 px: {((sizes >= floor) & (sizes < 40)).sum()}; 40 px or more: "
        f"{(sizes >= 40).sum()}"
    )
    rows, info = measure(case)
    print(f"pen width {info['pen']:.1f} px, drawing {info['reach']} px")
    for r in rows:
        print(
            f"  {r.kind:6} box {r.box} long {r.long_px:3d} px, ink {r.area_px:4d} px "
            f"(own {r.own_ink}), "
            f"{r.width_share:.4f} of width, {r.pen_widths:5.1f} pens, "
            f"{r.drawing_share:.4f} of drawing"
        )


def summary(show_rows: bool) -> None:
    cases = [c for c in generated_cases() + hand_cases() if c.image is not None]
    every: list[Small] = []
    infos = {}
    for case in cases:
        rows, infos[case.id] = measure(case)
        every += rows
        if show_rows:
            for r in rows:
                print(
                    f"{r.case:28} {r.kind:6} long {r.long_px:3d} px ink {r.area_px:4d} "
                    f"w {r.width_share:.4f} pens {r.pen_widths:5.1f} drawing {r.drawing_share:.4f}"
                )
    print(f"{len(cases)} sketches, {len(every)} cutouts")
    print(
        "| Kind | Count | Long side px | Share of width | Pen widths | Share of drawing "
        "| Own ink px |"
    )
    print("|---|---|---|---|---|---|---|")
    for kind in ("speck", "letter", "cover", "wall", "blob"):
        rs = [r for r in every if r.kind == kind]
        if not rs:
            continue

        def span(f, fmt, rs=rs):
            vals = [f(r) for r in rs]
            return f"{fmt.format(min(vals))} to {fmt.format(max(vals))}"

        print(
            f"| {kind} | {len(rs)} | {span(lambda r: r.long_px, '{:d}')} "
            f"| {span(lambda r: r.width_share, '{:.4f}')} "
            f"| {span(lambda r: r.pen_widths, '{:.1f}')} "
            f"| {span(lambda r: r.drawing_share, '{:.4f}')} "
            f"| {span(lambda r: r.own_ink, '{:d}')} |"
        )
    pens = [i["pen"] for i in infos.values()]
    print(f"pen width {min(pens):.1f} to {max(pens):.1f} px")
    covers = [
        (i["cover_min_px"], c) for c, i in infos.items() if i["cover_min_px"] == i["cover_min_px"]
    ]
    walls = [(i["wall_min_px"], c) for c, i in infos.items()]
    print(f"smallest key cover {min(covers)[0]:.0f} px ({min(covers)[1]})")
    print(f"shortest key wall {min(walls)[0]:.0f} px ({min(walls)[1]})")
    stopped = {r.case for r in every if r.kind == "speck"}
    print(f"sketches with a speck cutout: {len(stopped)}: {', '.join(sorted(stopped))}")


def samples() -> None:
    """The four sample sketches: every cutout, what it gives back, its size in pen widths."""
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "docs" / "samples"
    for path in sorted(folder.glob("*.png")):
        reading = read_sketch(load_image(path))
        px = reading.pixels
        ink = px.ink & ~px.outside_ink if px.outside_ink is not None else px.ink
        pen = pen_px(ink)
        print(f"{path.stem}: pen {pen:.1f} px, width {px.size_px[0]} px")
        for c in reading.cutouts:
            long = max(c.box_px[2], c.box_px[3])
            back = "cover" if c.fallback_cover else "walls" if c.fallback_walls else "nothing"
            print(f"  {c.read_as:6} gives back {back:7} long {long:3d} px, {long / pen:5.1f} pens")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", help="one sketch, step by step")
    parser.add_argument("--rows", action="store_true", help="every cutout")
    parser.add_argument("--samples", action="store_true", help="the four sample sketches")
    args = parser.parse_args()
    if args.samples:
        samples()
    elif args.trace:
        trace(args.trace)
    else:
        summary(args.rows)


if __name__ == "__main__":
    main()
