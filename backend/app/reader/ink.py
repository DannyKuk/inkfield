"""Which pixels are ink (pen strokes), as a boolean mask."""

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage
from skimage.morphology import skeletonize

MIN_INK_CONTRAST = 25.0  # grey levels a pixel must be darker than the paper around it
FAINT_RATIO = 0.75  # share of the ink threshold; paper noise stays below it
UNIFORM_INK = 20.0  # grey levels: candidates spread less than this are one ink, nothing to split
SPECK_PENS = 4.0  # long side in pen widths: pen dots measure at most 2.8, the smallest drawing 6.9
DARK_VALLEY = 0.5  # a darker ink's peak stands at least twice the valley before it (plain: 0.72)
DARK_SHARE = 0.0025  # and holds this share of the values (weakest pen measured: 0.52%)
DARK_BIN = 10.0  # grey levels per histogram step
DARK_EDGE_PX = 2  # a pen stroke's soft edge, left out with it
FAINT_MAJORITY = 0.5  # of the stroke middles on the sheet (pen over pencil: 0.63+, a shade: 0.33)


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


def otsu(values: np.ndarray, grey: np.ndarray | None = None) -> float:
    """Otsu's split of `values`; the contrast floor when they, or their `grey`, are one ink."""
    hist, edges = np.histogram(values, bins=256)
    p = hist / hist.sum()
    omega, mu = np.cumsum(p), np.cumsum(p * edges[:-1])
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mu[-1] * omega - mu) ** 2 / (omega * (1 - omega))
    uniform = np.ptp(values) < UNIFORM_INK or (grey is not None and np.ptp(grey) < UNIFORM_INK)
    if np.all(np.isnan(sb)) or uniform:  # clean digital drawing; uneven light spreads its contrast
        return MIN_INK_CONTRAST
    return float(edges[np.nanargmax(sb)])


def ink_threshold(
    diff: np.ndarray, keep: np.ndarray, grey: np.ndarray, sheet: np.ndarray | None = None
) -> float:
    """Otsu over the pixels in `keep`; a darker second ink (a pen over pencil) takes no part, so it
    cannot thin out the faint drawing. It stays ink."""
    values = diff[keep]
    if values.size <= 100:
        return MIN_INK_CONTRAST
    thr = otsu(values, grey[keep])
    middles = skeletonize((diff > max(thr, MIN_INK_CONTRAST)) & keep)
    cut = _dark_cut(diff[middles], thr)  # a thin pen's soft edge fills the valley over all pixels
    if cut is None:
        cut = _dark_cut(values, thr)  # a wide marker's middles are too few to make a peak
    if cut is None or not _mostly_faint(diff, middles, cut, sheet):
        return max(MIN_INK_CONTRAST, thr)
    rest = keep & ~ndimage.binary_dilation(diff > cut, iterations=DARK_EDGE_PX)
    return max(MIN_INK_CONTRAST, otsu(diff[rest], grey[rest]) if rest.sum() > 100 else thr)


def _mostly_faint(diff: np.ndarray, middles: np.ndarray, cut: float, sheet) -> bool:
    """Most of the drawing on the sheet is the fainter ink; the paper's edge against a dark desk
    is a fainter line too, but off the sheet."""
    on = middles if sheet is None else middles & sheet
    return bool(on.any()) and float((diff[on] <= cut).mean()) >= FAINT_MAJORITY


def _dark_cut(values: np.ndarray, thr: float) -> float | None:
    """The valley before a darker ink's peak, past the drawing's own ink peak; None if none."""
    ink = values[values > thr]
    if ink.size == 0:
        return None
    hist, edges = np.histogram(ink, bins=np.arange(thr, ink.max() + DARK_BIN, DARK_BIN))
    if hist.size < 3:
        return None
    hist = ndimage.uniform_filter1d(hist.astype(float), 3)
    top = int(hist.argmax())
    for i in range(top + 1, hist.size):
        low = top + int(hist[top : i + 1].argmin())
        if low < i and hist[i] >= DARK_SHARE * ink.size and hist[low] <= DARK_VALLEY * hist[i]:
            return float(edges[low])
    return None


def dilate(mask: np.ndarray, px: int) -> np.ndarray:
    """Grow a mask by `px` pixels in every direction (square neighbourhood)."""
    return ndimage.maximum_filter(mask, size=px * 2 + 1)


def drop_thick(mask: np.ndarray) -> np.ndarray:
    """Pen strokes are thin. Thick dark bands (paper edge on the desk, shadows) are not walls."""
    s = max(5, (mask.shape[1] // 100) | 1)
    thick = ndimage.maximum_filter(ndimage.minimum_filter(mask, size=s), size=s)
    return mask & ~dilate(thick, s // 2 + 4)


def speck_px(width: int) -> int:
    """Ink parts smaller than this are specks, not strokes."""
    return max(8, width // 150)


def drop_small(mask: np.ndarray, min_px: int) -> np.ndarray:
    """Remove specks: connected parts of fewer than `min_px` pixels."""
    labels, n = ndimage.label(mask, structure=np.ones((3, 3)))
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    keep = sizes >= min_px
    keep[0] = False
    return keep[labels]


def pen_px(ink: np.ndarray) -> float:
    """Typical stroke width: ink area over skeleton length; it follows the photo's zoom."""
    return float(ink.sum() / max(1, skeletonize(ink).sum()))


def ink_layers(
    image: np.ndarray, leave_out: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """The pen strokes, and the faint pencil (darker than `FAINT_RATIO` of the ink threshold).

    Pixels in `leave_out` (writing in another pen) take no part in choosing the threshold.
    """
    gray = to_gray(image)
    background = ndimage.gaussian_filter(ndimage.maximum_filter(gray, size=15), sigma=20)
    diff = background - gray
    keep = diff > 5 if leave_out is None else (diff > 5) & ~leave_out
    from app.reader.sheet import find_sheet  # the sheet module reads ink with this one

    sheet = find_sheet(image)
    thr = ink_threshold(diff, keep, gray, None if sheet is None else sheet.inside)
    mask = drop_thick(diff > thr)
    return drop_small(mask, speck_px(mask.shape[1])), diff > FAINT_RATIO * thr


def ink_mask(image: np.ndarray) -> np.ndarray:
    """Boolean mask of the pen strokes in an RGB or grey uint8 image."""
    return ink_layers(image)[0]
