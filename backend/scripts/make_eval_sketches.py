"""Draws the eval sketch set (paper, whiteboard, tablet, digital) from known layouts, seeded.

    cd backend && uv run python -m scripts.make_eval_sketches [--out DIR] [--sheet PNG]

Each sketch is a PNG (no metadata) and a truth JSON: the layout it was drawn from, that layout
carried through rotation and camera into the image's own frame (80 m across, as the reader sees
it), the transform, and every distortion applied with its parameters. The app never reads these.
"""

import argparse
import io
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from math import cos, exp, hypot, pi, radians, sin, sqrt
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter

from app.layout import Layout
from scripts import make_samples as ms
from scripts.eval_sketch_layouts import (
    LETTER_BOX_M,
    LETTER_CLEAR_M,
    all_layouts,
    box_distance,
    cover_clearance,
    letter_clearance,
    narrowest_opening,
    stroke_points,
    wall_joints,
)

OUT = ms.FIXTURES / "eval_sketches"
W, H = 1200, 900  # every image; 80 m across, so a pixel is 1/15 m
FRAME_M = 80.0
SEED = 2026
MEDIA = ("paper", "whiteboard", "tablet", "digital")
# noise, gaps, rotation, light: every medium meets each pattern once across the layouts
PATTERNS = [
    (0, 0, 0, 0),
    (1, 0, 0, 0),
    (0, 1, 0, 0),
    (0, 0, 1, 0),
    (0, 0, 0, 1),
    (1, 1, 0, 0),
    (0, 0, 1, 1),
    (1, 1, 1, 1),
    (0, 1, 0, 1),
]
FLAGS = "NGRL"

# What each pen does with no distortion; `fit` is the map's share of the flat sheet's width.
STYLES = {
    "paper": dict(
        width_m=0.2,
        letter_m=0.19,
        wobble=0.1,
        tremor=0.02,
        dens=(0.7, 0.95),
        taper=0.3,
        pool=0.0,
        jitter_m=0.1,
        width_var=0.3,
        fit=0.9,
    ),
    "whiteboard": dict(
        width_m=0.56,
        letter_m=0.42,
        wobble=0.2,
        tremor=0.04,
        dens=(0.82, 0.94),
        taper=0.0,
        pool=0.1,
        jitter_m=0.12,
        width_var=0.12,
        fit=1.0,
    ),
    "tablet": dict(
        width_m=0.2,
        letter_m=0.19,
        wobble=0.07,
        tremor=0.01,
        dens=(0.93, 1.0),
        taper=0.35,
        pool=0.0,
        jitter_m=0.08,
        width_var=0.3,
        fit=0.93,
    ),
    "digital": dict(
        width_m=0.15,
        letter_m=0.14,
        wobble=0.1,
        tremor=0.05,
        dens=(1.0, 1.0),
        taper=0.0,
        pool=0.0,
        jitter_m=0.1,
        width_var=0.15,
        fit=0.93,
    ),
}
SENSOR_NOISE = (1.0, 0.5)  # grey and colour grain of the phone; low, so a PNG stays small
JPEG_QUALITY = 64
GAP_RATE_PER_M = 0.03  # skips per metre of wall
GAP_COVER_SHARE = 0.35  # of covers get one skip
GAP_VISIBLE_M = (0.15, 0.55)  # the empty stretch between inks, walls
GAP_COVER_VISIBLE_M = (0.1, 0.25)
GAP_EDGE_M = 1.2  # no skip centre this close to a corner, a joint, a stroke end or a letter
GAP_BRIDGE_M = 1.0  # a skip with its pen width stays under this in the image, so it reads as closed
GAP_SCALE_MAX = 1.05  # the most an image metre per map metre can be, for sizing a skip
DRIFT_CAP_M = 0.3  # hand drift never takes a stroke further than this from its line
JITTER_CAP_M = 0.2  # nor a corner of it; together under the match rule's 0.8 m with a margin
ROTATION_DEG = (4.0, 10.0)
SCALE_MIN = 0.75  # image metres per map metre, the smallest framing the keys are sized for
# What the reader's size rule needs in the image, with a margin (it cuts at 0.09 of the width).
LOW_MAX, FULL_MIN, FULL_MAX, LETTER_MAX = 0.08, 0.10, 0.24, 0.055
QUAD_GRID = 1024  # photo corners snap to 1/1024 px
CUBIC_A = -0.75  # the bicubic kernel cv2 uses


@dataclass(frozen=True)
class Spec:
    id: str
    layout: str
    medium: str
    pattern: tuple[int, int, int, int]
    seed: int


def specs() -> list[Spec]:
    out = []
    for j, name in enumerate(all_layouts()):
        for m, medium in enumerate(MEDIA):
            pattern = PATTERNS[(j + 2 * m) % len(PATTERNS)]
            seed = int(np.random.SeedSequence([SEED, j, m]).generate_state(1)[0])
            out.append(Spec(f"{name}-{medium}", name, medium, pattern, seed))
    return out


# ----- the pen with distortions -------------------------------------------------------------------


def gap_visible(kind, style) -> tuple[float, float]:
    """The empty stretch between inks a skip may leave, kept under the reader's bridge."""
    lo, hi = GAP_VISIBLE_M if kind == "wall" else GAP_COVER_VISIBLE_M
    return lo, min(hi, 0.95 * GAP_BRIDGE_M / GAP_SCALE_MAX - style["width_m"])


def cuts(xy, vertices, k, rng, visible_m, width_m, count, log, origin, kind, far) -> list:
    """The path split where the pen skipped: clear of corners, ends, joints, letters, each other."""
    n, edge, taken = len(xy), GAP_EDGE_M * k, []
    for _ in range(count):
        length = (rng.uniform(*visible_m) + width_m) * k
        for _try in range(20):
            c = (
                rng.uniform(edge + length / 2, n - edge - length / 2)
                if n > 2 * edge + length
                else -1
            )
            ok = c > 0 and all(abs(c - v) > edge + length / 2 for v in vertices)
            ok = ok and far((xy[int(c)] - np.array(origin)) / k, GAP_EDGE_M + length / k / 2)
            if ok and all(abs(c - t) > 2 * k + length for t, _ in taken):
                taken.append((c, length))
                break
    pieces, start = [], 0
    for c, length in sorted(taken):
        pieces.append(xy[start : int(c - length / 2)])
        start = int(c + length / 2)
        x, y = (xy[int(c)] - np.array(origin)) / k
        log.append(
            {
                "kind": kind,
                "at_m": [round(float(x), 2), round(float(y), 2)],
                "visible_m": round(length / k - width_m, 2),
            }
        )
    pieces.append(xy[start:])
    return [p for p in pieces if len(p) > 1]


def offset_from(xy, line, origin, k) -> float:
    """The furthest the drawn path lies from the intended polyline, in map metres."""
    p = (xy - np.array(origin)) / k
    a, b = np.asarray(line[:-1], float), np.asarray(line[1:], float)
    ab = b - a
    t = ((p[:, None, :] - a) * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-12)
    foot = a + np.clip(t, 0, 1)[..., None] * ab
    return float(np.hypot(*(p[:, None, :] - foot).transpose(2, 0, 1)).min(1).max())


def ink_strokes(pen, lay, origin, style, noise, gaps, rng, log) -> None:
    """The map's strokes in a medium's pen, pushed around by the noise level, with skips."""
    k = pen.k
    wobble = style["wobble"] * (1 + 0.8 * noise)
    tremor = style["tremor"] * (1 + 2 * noise)
    jitter = style["jitter_m"] + 0.08 * noise
    var = min(style["width_var"] + 0.3 * noise, 0.42)  # beyond this a width can go negative
    lo, hi = style["dens"]
    dens = (max(lo - 0.25 * noise, 0.35), hi)
    joints = np.array(wall_joints(lay))
    markers = list(lay["markers"].values())

    def far(p, margin) -> bool:
        return all(box_distance(p, m) >= margin for m in markers) and (
            np.hypot(*(joints - p).T).min() >= margin
        )

    worst = 0.0
    for s in ms.drawn(lay):
        letter = s["kind"] == "letter"
        pts = [np.array(p) + rng.normal(0, jitter * (0.35 if letter else 1), 2) for p in s["pts"]]
        pts = [
            np.array(p0) + ms.soft_cap((p - p0)[None], JITTER_CAP_M)[0]
            for p0, p in zip(s["pts"], pts, strict=True)
        ]
        if s.get("round"):
            pts = ms.smooth_polyline(pts, 10)
        elif s["closed"]:
            pts = np.array(list(pts[:-1]) + [pts[0], pts[0] + (pts[1] - pts[0]) * 0.07])
        else:
            pts = np.array(pts)
        w = style["letter_m"] if letter else style["width_m"]
        xy = pen.path(pts, origin, wobble * (0.5 if letter else 1.0), tremor, cap_m=DRIFT_CAP_M)
        if not letter:
            worst = max(worst, offset_from(xy, s["pts"], origin, k))
        pieces = [xy]
        if gaps and not letter:
            vertices = np.cumsum(np.r_[0, np.hypot(*np.diff(pts * k, axis=0).T)])
            vis = gap_visible(s["kind"], style)
            if s["kind"] == "wall":
                count = int(rng.poisson(GAP_RATE_PER_M * len(xy) / k))
            else:
                count = int(rng.random() < GAP_COVER_SHARE)
            pieces = cuts(xy, vertices, k, rng, vis, w, count, log, origin, s["kind"], far)
        for piece in pieces:
            pen.stroke(piece, w, dens, style["taper"], style["pool"], var)
    log.append({"kind": "offset", "max_m": round(worst, 3)})


def specks(pen, lay, origin, noise, rng, log) -> None:
    """Stray dots of pen on the page, away from every stroke."""
    near = np.array(stroke_points(lay) + [tuple(m) for m in lay["markers"].values()])
    placed = 0
    for _ in range(int(8 + 12 * noise) * 6):
        if placed >= int(8 + 12 * noise):
            break
        p = rng.uniform((2, 2), (78, 58))
        if np.hypot(*(near - p).T).min() < 3.0:
            continue
        d = rng.normal(0, 0.1, 2)
        pen.stroke(
            pen.path([p, p + d], origin, 0, 0), rng.uniform(0.2, 0.34), (0.6, 0.95), 0.0, 0.0, 0
        )
        placed += 1
    log.append({"kind": "specks", "count": placed})


# ----- the pages ----------------------------------------------------------------------------------


def paint(pen, bg, ink, grain=None, hard=False) -> np.ndarray:
    a = pen.coverage()
    if hard:
        a = (a > 0.45).astype(np.float32)
    if grain is not None:
        a = a * grain
    return bg * (1 - a[..., None]) + np.array(ink, np.float32) * a[..., None]


def flat_page(lay, spec, style, noise, gaps, rng, log) -> tuple[np.ndarray, float, tuple]:
    """The page seen straight on, W x H: paper, tablet or digital. Returns it, px per m, origin."""
    k = style["fit"] * W / FRAME_M
    origin = ((W - FRAME_M * k) / 2, (H - 60 * k) / 2)
    pen = ms.Pen((W, H), k, rng)
    ink_strokes(pen, lay, origin, style, noise, gaps, rng, log)
    if noise:
        specks(pen, lay, origin, noise, rng, log)
    if spec.medium == "paper":
        grain = 0.82 + 0.18 * ms.blur_noise(rng, (H, W), 0.7)
        sheet = np.empty((H, W, 3), np.float32)
        tex = ms.blur_noise(rng, (H, W), 9) * 1.5 + ms.blur_noise(rng, (H, W), 1.0) * 0.6
        for c, base in enumerate((237, 236, 231)):
            sheet[..., c] = base + tex
        return paint(pen, sheet, (58, 58, 66), grain), k, origin
    bg = np.full((H, W, 3), 255, np.float32)
    if spec.medium == "tablet":
        return paint(pen, bg, (34, 36, 44)), k, origin
    return paint(pen, bg, (0, 0, 0), hard=True), k, origin


def fit_quad(quad, deg, inner=1.0, margin=12.0) -> np.ndarray:
    """Turn a quad about its centre, shrink it so its middle `inner` share lies inside the image.

    The page edge outside that share may be cropped, as a photo crops a sheet's margin."""
    q = np.array(quad, float)
    c = q.mean(0)
    r = radians(deg)
    rot = np.array([[cos(r), -sin(r)], [sin(r), cos(r)]])
    q = (q - c) @ rot.T
    size = (q.max(0) - q.min(0)) * inner
    s = min(1.0, (W - 2 * margin) / size[0], (H - 2 * margin) / size[1])
    q = q * s
    q = q - (q.max(0) + q.min(0)) / 2 + np.array([W / 2, H / 2])
    return np.round(q * QUAD_GRID) / QUAD_GRID  # drops last-bit noise that differs by CPU


def shade_field(rng, level) -> np.ndarray:
    """Uneven light: a ramp across the picture and a soft shadow, as a multiplier."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)  # float32 pow and exp differ by CPU
    phi = rng.uniform(0, 2 * pi)
    u = ((xx - W / 2) * cos(phi) + (yy - H / 2) * sin(phi)) / (0.5 * hypot(W, H))
    out = 1 - level * 0.38 * (0.5 + 0.5 * u) ** 1.2
    cx, cy, sig = rng.uniform(0.2, 0.8) * W, rng.uniform(0.2, 0.8) * H, rng.uniform(0.18, 0.3) * W
    out = out * (1 - level * 0.25 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sig**2)))
    return np.clip(out, 0.5, 1.0).astype(np.float32)


def jpeg(img: np.ndarray, quality=JPEG_QUALITY) -> np.ndarray:
    buf = io.BytesIO()
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(
        buf, "JPEG", quality=quality, subsampling=2
    )
    return np.asarray(Image.open(io.BytesIO(buf.getvalue())).convert("RGB"))


def desk(rng) -> np.ndarray:
    tex = ms.blur_noise(rng, (H, W), 30) * 3 + ms.blur_noise(rng, (H, W), 1.2) * 1.5
    out = np.empty((H, W, 3), np.float32)
    for c, base in enumerate((62, 72, 74)):
        out[..., c] = base + tex
    return out


def homography(rect, quad) -> np.ndarray:
    """The 3x3 map from an axis-aligned rectangle's corners to a quad's, in plain float steps."""
    (x0, y0), (_, _), (rx, ry), _ = [[float(v) for v in p] for p in rect]
    (a0, b0), (a1, b1), (a2, b2), (a3, b3) = [[float(v) for v in p] for p in quad]
    dx1, dx2, dx3 = a1 - a2, a3 - a2, a0 - a1 + a2 - a3
    dy1, dy2, dy3 = b1 - b2, b3 - b2, b0 - b1 + b2 - b3
    det = dx1 * dy2 - dx2 * dy1
    g, h = (dx3 * dy2 - dx2 * dy3) / det, (dx1 * dy3 - dx3 * dy1) / det
    sq = [
        [a1 - a0 + g * a1, a3 - a0 + h * a3, a0],
        [b1 - b0 + g * b1, b3 - b0 + h * b3, b0],
        [g, h, 1.0],
    ]  # the unit square to the quad
    sw, sh = rx - x0, ry - y0
    return np.array([[r[0] / sw, r[1] / sh, r[2] - r[0] * x0 / sw - r[1] * y0 / sh] for r in sq])


def invert(m) -> list[list[float]]:
    (a, b, c), (d, e, f), (g, h, i) = m.tolist()
    co = [
        [e * i - f * h, c * h - b * i, b * f - c * e],
        [f * g - d * i, a * i - c * g, c * d - a * f],
    ]
    co.append([d * h - e * g, b * g - a * h, a * e - b * d])
    det = a * co[0][0] + b * co[1][0] + c * co[2][0]
    return [[v / det for v in row] for row in co]


def taps(t, cubic) -> list[np.ndarray]:
    """Interpolation weights for the 4 (cubic) or 2 (linear) source pixels around each point."""
    if not cubic:
        return [1 - t, t]
    a, s = CUBIC_A, t + 1
    w0 = ((a * s - 5 * a) * s + 8 * a) * s - 4 * a
    w1 = ((a + 2) * t - (a + 3)) * t * t + 1
    u = 1 - t
    w2 = ((a + 2) * u - (a + 3)) * u * u + 1
    return [w0, w1, w2, 1 - w0 - w1 - w2]


def warp_image(img, m, size, cubic=True, reflect=False, fill=255.0) -> np.ndarray:
    """cv2.warpPerspective in numpy: elementwise float64 steps, so every CPU gives the same bits."""
    inv, (w, h) = invert(m), size
    u, v = np.arange(w, dtype=np.float64)[None, :], np.arange(h, dtype=np.float64)[:, None]
    z = inv[2][0] * u + inv[2][1] * v + inv[2][2]
    x = (inv[0][0] * u + inv[0][1] * v + inv[0][2]) / z
    y = (inv[1][0] * u + inv[1][1] * v + inv[1][2]) / z
    fx, fy = np.floor(x), np.floor(y)
    first = -1 if cubic else 0
    src = img if img.ndim == 3 else img[..., None]
    out = np.zeros((h, w, src.shape[2]))

    def index(base, k, n):
        i = np.clip(base + k, 1 - n, 2 * n - 2).astype(np.int64)  # far-off points stay off it
        if reflect:
            i = np.abs(i)
            return np.where(i >= n, 2 * n - 2 - i, i), None
        return np.clip(i, 0, n - 1), (i >= 0) & (i < n)

    n_taps = 4 if cubic else 2
    cols = [index(fx, first + k, src.shape[1]) for k in range(n_taps)]
    rows = [index(fy, first + k, src.shape[0]) for k in range(n_taps)]
    for wy, (iy, oky) in zip(taps(y - fy, cubic), rows, strict=True):
        row = np.zeros_like(out)
        for wx, (ix, okx) in zip(taps(x - fx, cubic), cols, strict=True):
            val = src[iy, ix].astype(np.float64)
            if not reflect:
                val = np.where((oky & okx)[..., None], val, fill)
            row = row + wx[..., None] * val
        out = out + wy[..., None] * row
    out = out.astype(np.float32)
    return out if img.ndim == 3 else out[..., 0]


def warp(scene, src, dst, size, border) -> tuple[np.ndarray, np.ndarray]:
    m = homography(src, dst)
    return warp_image(scene, m, size, reflect=border == cv2.BORDER_REFLECT101), m


def render(spec: Spec) -> tuple[np.ndarray, dict]:
    """The picture and its truth file's content."""
    lay = all_layouts()[spec.layout]
    style = STYLES[spec.medium]
    rng = np.random.default_rng(spec.seed)
    has_noise, has_gaps, has_rot, has_light = spec.pattern
    noise = float(rng.uniform(0.6, 1.0)) if has_noise else 0.0
    deg = float(rng.choice([-1, 1]) * rng.uniform(*ROTATION_DEG)) if has_rot else 0.0
    base_tilt = 0.0 if spec.medium in ("tablet", "digital") else float(rng.uniform(-1, 1))
    light = float(rng.uniform(0.6, 1.0)) if has_light else 0.0
    log: list[dict] = []
    if spec.medium == "whiteboard":
        k, origin = ms.BOARD_PX_PER_M, ms.BOARD[:2]
        scene = ms.board_scene(
            lay,
            spec.seed,
            lambda pen, r: (
                ink_strokes(pen, lay, origin, style, noise, has_gaps, r, log),
                specks(pen, lay, origin, noise, r, log) if noise else None,
            ),
        )
        x0, y0, x1, y1 = ms.BOARD
        src = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        dst = fit_quad(ms.VIEW * (W / 1500), deg + base_tilt)
        img, m = warp(scene, src, dst, (W, H), cv2.BORDER_REFLECT101)
        img = lens(img, rng, light, strength=1.0, glare=True)
    else:
        page, k, origin = flat_page(lay, spec, style, noise, has_gaps, rng, log)
        src = [[0, 0], [W, 0], [W, H], [0, H]]
        if spec.medium == "paper":
            jit = rng.uniform(-0.012, 0.012, (4, 2)) * W
            quad = (
                np.array(
                    [
                        [0.045 * W, 0.05 * H],
                        [0.955 * W, 0.05 * H],
                        [0.955 * W, 0.95 * H],
                        [0.045 * W, 0.95 * H],
                    ]
                )
                + jit
            )
            dst = fit_quad(quad, deg + base_tilt, style["fit"])
            sheet, m = warp(page, src, dst, (W, H), cv2.BORDER_CONSTANT)
            mask = warp_image(np.ones((H, W), np.float32), m, (W, H), cubic=False, fill=0.0)
            table = desk(rng)
            shadow = gaussian_filter(np.roll(mask, (10, 8), (0, 1)), 9)
            table *= (1 - 0.35 * shadow)[..., None]
            img = table * (1 - mask[..., None]) + sheet * mask[..., None]
            img = lens(img, rng, light, strength=0.5, glare=False)
        else:
            dst = fit_quad(src, deg, style["fit"])
            img, m = warp(page, src, dst, (W, H), cv2.BORDER_CONSTANT)
            if light:
                img = img * shade_field(rng, light)[..., None]
        origin = tuple(origin)
    a = np.array([[k, 0, origin[0]], [0, k, origin[1]], [0, 0, 1]])
    shift = np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1]])
    to_px = m @ shift @ a  # map metres to image pixels (cv2 centres)
    img = np.clip(img + 0.5, 0, 255).astype(np.uint8)
    truth = describe(
        spec,
        lay,
        style,
        to_px,
        k,
        dict(noise=noise, deg=deg, base_tilt=base_tilt, light=light, log=log, has=spec.pattern),
    )
    return img, truth


def blur(img, sigma) -> np.ndarray:
    """cv2.GaussianBlur in float64 steps (mirrored edge): cv2's own result varies by CPU."""
    r = max(1, round(sigma * 4))
    k = [exp(-(i * i) / (2 * sigma * sigma)) for i in range(-r, r + 1)]
    k = [round(v / sum(k) * 2**40) / 2**40 for v in k]  # drops libm's last-bit differences
    out = np.pad(img.astype(np.float64), ((r, r), (r, r), (0, 0)), mode="reflect")
    rows = sum(k[i] * out[i : i + img.shape[0]] for i in range(2 * r + 1))
    cols = sum(k[i] * rows[:, i : i + img.shape[1]] for i in range(2 * r + 1))
    return cols.astype(np.float32)


def lens(img, rng, light, strength, glare) -> np.ndarray:
    """The phone: darker corners, window glare, uneven light, blur, sensor noise, JPEG."""
    f = W / 1500
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)  # fields in float64, then float32: CPU-proof
    r = np.hypot((xx - W * 0.46) / (W * 0.75), (yy - H * 0.5) / (H * 0.75))
    img = img * (1 - 0.2 * strength * np.clip(r, 0, 1.2) ** 2).astype(np.float32)[..., None]
    if glare:
        ux, uy = cos(radians(62)), sin(radians(62))
        d = (xx - 1020 * f) * uy - (yy - 330 * f) * ux
        band = np.exp(-((d / (150 * f)) ** 2)) * (0.8 + 0.2 * ms.blur_noise(rng, (H, W), 60 * f))
        along = np.exp(-((((xx - 1020 * f) * ux + (yy - 330 * f) * uy) / (700 * f)) ** 2))
        spot = np.exp(-(((xx - 1130 * f) / (140 * f)) ** 2 + ((yy - 250 * f) / (90 * f)) ** 2))
        g = (85 * band * along + 55 * spot) * (1 + 0.7 * light)
        img = img + g.astype(np.float32)[..., None] * np.array([1.0, 0.99, 0.94], np.float32)
    if light:
        img = img * shade_field(rng, light)[..., None]
    img = blur(img, 0.7)
    img = (
        img
        + rng.normal(0, SENSOR_NOISE[0], img.shape[:2])[..., None]
        + rng.normal(0, SENSOR_NOISE[1], img.shape)
    )
    return jpeg(img).astype(np.float32)


# ----- the truth ----------------------------------------------------------------------------------


def describe(spec, lay, style, to_px, k, d) -> dict:
    sc = float(np.sqrt(abs(np.linalg.det(to_px[:2, :2]))))  # image px per metre of the map

    def px(p) -> np.ndarray:
        u, v, w = to_px @ np.array([p[0], p[1], 1.0])
        return np.array([u / w, v / w])

    def metres(p) -> list[float]:
        q = (px(p) + 0.5) * FRAME_M / W
        return [round(float(q[0]), 3), round(float(q[1]), 3)]

    image = {
        "version": 1,
        "size_m": [FRAME_M, round(FRAME_M * H / W, 3)],
        "walls": [{"a": metres(w["a"]), "b": metres(w["b"])} for w in lay["walls"]],
        "covers": [
            {"points": [metres(p) for p in c["points"]], "height": c["height"]}
            for c in lay["covers"]
        ],
        "markers": {key: metres(v) for key, v in lay["markers"].items()},
    }
    Layout.model_validate(image)
    lo, hi = scale_range(px)
    assert lo >= SCALE_MIN, f"{spec.id} is framed at {lo:.3f} of the map's scale"
    legible(lay, style, to_px, px, sc)
    pen_offset = next(x["max_m"] for x in d["log"] if x["kind"] == "offset")
    assert pen_offset * hi <= 0.5, f"{spec.id} drifts {pen_offset} m from its lines"
    names = dict(zip(("noise", "gaps", "rotation", "light"), d["has"], strict=True))
    skips = [x for x in d["log"] if x["kind"] in ("wall", "cover")]
    walls_vis, covers_vis = gap_visible("wall", style), gap_visible("cover", style)
    distortions = {
        "noise": {
            "level": round(d["noise"], 3),
            "specks": next((x["count"] for x in d["log"] if x["kind"] == "specks"), 0),
        }
        if names["noise"]
        else None,
        "gaps": {
            "skips": skips,
            "rate_per_m_of_wall": GAP_RATE_PER_M,
            "visible_m_walls": [round(v, 3) for v in walls_vis],
            "visible_m_covers": [round(v, 3) for v in covers_vis],
            "edge_clear_m": GAP_EDGE_M,
            "narrowest_real_opening_m": narrowest_opening(lay),
        }
        if names["gaps"]
        else None,
        "rotation": {"degrees": round(d["deg"], 2)} if names["rotation"] else None,
        "light": {"level": round(d["light"], 3)} if names["light"] else None,
    }
    return {
        "id": spec.id,
        "layout_name": spec.layout,
        "medium": spec.medium,
        "seed": spec.seed,
        "image": f"{spec.id}.png",
        "size_px": [W, H],
        "distortions": distortions,
        "base_tilt_deg": round(d["base_tilt"], 2),
        "scale": {"min": round(lo, 3), "max": round(hi, 3), "unit": "image m per map m"},
        "pen": {"max_offset_m": pen_offset, "cap_m": DRIFT_CAP_M + JITTER_CAP_M},
        "transform": {
            "map_to_image_px": [[round(float(v), 6) for v in row] for row in (to_px)],
            "note": "homogeneous, cv2 pixel centres; image metres = (px + 0.5) * 80 / width",
        },
        "truth_map": lay,
        "truth_image": image,
    }


def scale_range(px) -> tuple[float, float]:
    """The least and most image metres per map metre over the map's frame (the photo's framing)."""
    xs, ys = np.linspace(0, FRAME_M, 9), np.linspace(0, 60.0, 7)
    out, e = [], 0.01
    for x in xs:
        for y in ys:
            j = np.stack([(px((x + e, y)) - px((x - e, y))), px((x, y + e)) - px((x, y - e))], 1)
            out.append(sqrt(abs(np.linalg.det(j / (2 * e)))) * FRAME_M / W)
    return min(out), max(out)


def legible(lay, style, to_px, px, sc) -> None:
    """Fail if the image breaks what the reader's size rule needs: covers, letters, openings."""
    ink = style["width_m"] * sc
    for c in lay["covers"]:
        pts = np.array([px(p) for p in c["points"]])
        side = (np.ptp(pts, axis=0).max() + ink) / W
        if c["height"] == "low":
            assert side < LOW_MAX, f"low cover reads {side:.3f} of the width"
        else:
            assert FULL_MIN < side < FULL_MAX, f"full cover reads {side:.3f} of the width"
    hw, hh = LETTER_BOX_M[0] / 2, LETTER_BOX_M[1] / 2
    for cx, cy in lay["markers"].values():
        pts = np.array([px((cx + a, cy + b)) for a in (-hw, hw) for b in (-hh, hh)])
        assert (np.ptp(pts, axis=0).max() + style["letter_m"] * sc) / W < LETTER_MAX, (
            "letter too big"
        )
    assert letter_clearance(lay) >= LETTER_CLEAR_M, "a letter touches a stroke"
    assert cover_clearance(lay) >= LETTER_CLEAR_M, "a cover touches a wall or a cover"


def png_bytes(img: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "PNG", compress_level=9)  # pixels only: no text or EXIF chunks
    return buf.getvalue()


def make_one(spec: Spec) -> tuple[str, bytes, str]:
    img, truth = render(spec)
    return spec.id, png_bytes(img), json.dumps(truth, indent=1) + "\n"


def generate(out: Path, only=None, workers: int = 0) -> list[str]:
    chosen = [s for s in specs() if not only or s.id in only]
    out.mkdir(parents=True, exist_ok=True)
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            results = list(pool.map(make_one, chosen))
    else:
        results = [make_one(s) for s in chosen]
    for sid, data, truth in results:
        (out / f"{sid}.png").write_bytes(data)
        (out / f"{sid}.truth.json").write_text(truth)
    return [r[0] for r in results]


# ----- the contact sheet --------------------------------------------------------------------------


def contact_sheet(src: Path, dest: Path, cols: int = 6, thumb=(400, 300)) -> None:
    ids = sorted(p.name[: -len(".truth.json")] for p in src.glob("*.truth.json"))
    label_h = 24
    rows = -(-len(ids) // cols)
    sheet = Image.new("RGB", (cols * thumb[0], rows * (thumb[1] + label_h)), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=16)
    for i, sid in enumerate(ids):
        truth = json.loads((src / f"{sid}.truth.json").read_text())
        flags = "".join(
            f
            for f, key in zip(FLAGS, ("noise", "gaps", "rotation", "light"), strict=True)
            if truth["distortions"][key]
        )
        x, y = (i % cols) * thumb[0], (i // cols) * (thumb[1] + label_h)
        im = Image.open(src / f"{sid}.png").convert("RGB").resize(thumb, Image.LANCZOS)
        sheet.paste(im, (x, y))
        draw.rectangle([x, y + thumb[1], x + thumb[0], y + thumb[1] + label_h], fill=(30, 30, 30))
        draw.text(
            (x + 6, y + thumb[1] + 3),
            f"{sid}  [{flags or 'clean'}]",
            fill=(255, 255, 255),
            font=font,
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, "PNG")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--sheet", type=Path, help="also write a contact sheet PNG here")
    ap.add_argument("--only", nargs="*", help="sketch ids")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    ids = generate(args.out, args.only, args.workers)
    print("wrote", len(ids), "sketches to", args.out)
    if args.sheet:
        contact_sheet(args.out, args.sheet)
        print("wrote", args.sheet)


if __name__ == "__main__":
    main()
