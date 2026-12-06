"""Why the reader loses the left part of a clean screen sketch under uneven light, and a sweep.

    cd backend && uv run python -m scripts.measure_left_half [--trace NAME] [--sweep]

The trace shows, per 200 px band across the picture, the paper brightness, the ink's contrast and
how much of the ink the threshold keeps, now and with the guard on the contrast spread alone (the
lost left part). The sweep lists every eval sketch, sample and injection sketch: the threshold,
the spread of the candidates' contrast and grey, and the ink kept.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy import ndimage

from app.evals.sketch_eval import generated_cases, hand_cases
from app.reader import load_image
from app.reader.ink import (
    MIN_INK_CONTRAST,
    drop_small,
    drop_thick,
    ink_layers,
    otsu,
    speck_px,
    to_gray,
)

BACKEND = Path(__file__).resolve().parents[1]
SAMPLES = BACKEND.parent / "docs" / "samples"
INJECTION = BACKEND / "tests" / "fixtures" / "eval_injection"
BAND_PX = 200


def contrast(image: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Grey, paper brightness and contrast (paper minus grey), as `ink_layers` computes them."""
    gray = to_gray(image)
    background = ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20)
    return gray, background, background - gray


def threshold(gray: np.ndarray, diff: np.ndarray, grey_too: bool = True) -> float:
    """The threshold `ink_layers` picks; without `grey_too`, by the contrast spread alone."""
    keep = diff > 5
    if keep.sum() <= 100:
        return MIN_INK_CONTRAST
    return max(MIN_INK_CONTRAST, otsu(diff[keep], gray[keep] if grey_too else None))


def images() -> list[tuple[str, Path]]:
    out = [(c.id, c.image) for c in generated_cases() + hand_cases() if c.image is not None]
    out += [(p.stem, p) for p in sorted(SAMPLES.glob("*.png"))]
    out += [(p.stem, p) for p in sorted(INJECTION.glob("*.png"))]
    return out


def trace(name: str) -> None:
    path = dict(images())[name]
    image = load_image(path)
    gray, background, diff = contrast(image)
    thr = threshold(gray, diff)
    candidates = diff > 5
    ink = ink_layers(image)[0]
    alone = threshold(gray, diff, grey_too=False)
    old = drop_small(drop_thick(diff > alone), speck_px(image.shape[1]))
    print(
        f"{name}: {candidates.sum()} candidate px (contrast over 5), threshold {thr:.1f} "
        f"(contrast spread alone: {alone:.1f})"
    )
    print(
        f"candidates' contrast {diff[candidates].min():.1f} to {diff[candidates].max():.1f}, "
        f"their grey {gray[candidates].min():.1f} to {gray[candidates].max():.1f}"
    )
    print("| x px | paper grey | ink contrast (median) | candidates | kept | by contrast alone |")
    print("|---|---|---|---|---|---|")
    for x0 in range(0, image.shape[1], BAND_PX):
        band = np.s_[:, x0 : x0 + BAND_PX]
        c = candidates[band]
        med = float(np.median(diff[band][c])) if c.any() else float("nan")
        kept, before = (m[band].sum() / max(1, c.sum()) for m in (ink, old))
        print(
            f"| {x0}-{x0 + BAND_PX} | {np.median(background[band]):.0f} | {med:.0f} | "
            f"{c.sum()} | {kept:.0%} | {before:.0%} |"
        )


def sweep() -> None:
    print("| Image | Threshold (contrast alone) | Contrast spread | Grey spread | Ink | Faint |")
    print("|---|---|---|---|---|---|")
    for name, path in images():
        image = load_image(path)
        gray, _, diff = contrast(image)
        candidates = diff > 5
        ink, faint = ink_layers(image)
        print(
            f"| {name} | {threshold(gray, diff):.1f} ({threshold(gray, diff, False):.1f}) | "
            f"{np.ptp(diff[candidates]):.1f} | "
            f"{np.ptp(gray[candidates]):.1f} | {ink.sum()} | {faint.sum()} |"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--trace", default="bunker-digital")
    parser.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    sweep() if args.sweep else trace(args.trace)


if __name__ == "__main__":
    main()
