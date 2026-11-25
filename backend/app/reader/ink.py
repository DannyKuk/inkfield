"""Step 1: which pixels are ink (pen strokes), as a boolean mask.

Port of `ink_mask` and helpers from docs/spikes/2026-11-sketch3d/spike.py. The spike used Pillow
filters and a Python flood fill; this uses scipy.ndimage (same idea, much faster).
"""

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage

MIN_INK_CONTRAST = 25.0  # grey levels a pixel must be darker than the paper around it
FAINT_RATIO = 0.75  # faint pencil: darker than this share of the ink threshold (paper noise is not)


def to_gray(image: np.ndarray) -> np.ndarray:
    """Grey image (float32, 0-255) from an RGB(A) or grey uint8 array."""
    if image.ndim == 2:
        return image.astype(np.float32)
    rgb = image[..., :3].astype(np.float32)
    if image.shape[-1] == 4:  # transparent background counts as white paper, not black
        alpha = image[..., 3:4].astype(np.float32) / 255.0
        rgb = rgb * alpha + 255.0 * (1.0 - alpha)
    return rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)  # same weights as Pillow "L"


def load_image(path, max_side: int = 1500) -> np.ndarray:
    """Read an image file as an RGB uint8 array, upright, longest side at most `max_side` px."""
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
        paper = Image.new("RGBA", im.size, (255, 255, 255, 255))  # transparent -> white, not black
        im = Image.alpha_composite(paper, im).convert("RGB")
        im.thumbnail((max_side, max_side))
        return np.asarray(im)


def otsu(values: np.ndarray) -> float:
    hist, edges = np.histogram(values, bins=256)
    p = hist / hist.sum()
    omega, mu = np.cumsum(p), np.cumsum(p * edges[:-1])
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mu[-1] * omega - mu) ** 2 / (omega * (1 - omega))
    if np.all(np.isnan(sb)) or np.ptp(values) < 20:  # clean digital drawing: ink is uniform
        return MIN_INK_CONTRAST
    return float(edges[np.nanargmax(sb)])


def dilate(mask: np.ndarray, px: int) -> np.ndarray:
    """Grow a mask by `px` pixels in every direction (square neighbourhood)."""
    return ndimage.maximum_filter(mask, size=px * 2 + 1)


def drop_thick(mask: np.ndarray) -> np.ndarray:
    """Pen strokes are thin. Thick dark bands (paper edge on the desk, shadows) are not walls."""
    s = max(5, (mask.shape[1] // 100) | 1)
    thick = ndimage.maximum_filter(ndimage.minimum_filter(mask, size=s), size=s)
    return mask & ~dilate(thick, s // 2 + 4)


def drop_small(mask: np.ndarray, min_px: int) -> np.ndarray:
    """Remove specks: connected parts of fewer than `min_px` pixels."""
    labels, n = ndimage.label(mask, structure=np.ones((3, 3)))
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    keep = sizes >= min_px
    keep[0] = False
    return keep[labels]


def ink_layers(image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The pen strokes and the faint pencil traces of an RGB or grey uint8 image, as two masks.

    Ink = darker than the local paper (a blurred local maximum), by an automatic threshold;
    then thick bands and specks are dropped. The faint mask is every pixel darker than
    `FAINT_RATIO` of that threshold (a superset of the ink, not cleaned up): evidence that a
    broken pencil line carries on across a gap, never geometry on its own (see `join.py`).
    """
    gray = to_gray(image)
    background = ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20)
    diff = background - gray
    candidates = diff[diff > 5]
    thr = max(MIN_INK_CONTRAST, otsu(candidates) if candidates.size > 100 else MIN_INK_CONTRAST)
    mask = drop_thick(diff > thr)
    return drop_small(mask, max(8, mask.shape[1] // 150)), diff > FAINT_RATIO * thr


def ink_mask(image: np.ndarray) -> np.ndarray:
    """Boolean mask of the pen strokes in an RGB or grey uint8 image."""
    return ink_layers(image)[0]
