"""Draws the whiteboard photo and the tablet sketch of one arena, seeded: the same files every run.

    cd backend && uv run python -m scripts.make_samples [--out DIR]

Input: tests/fixtures/arena.layout.json (the ground truth). Output: the two PNGs (no metadata) and,
next to the tests, what a reader should find in each image (the truth carried through the photo's
perspective). Nothing here is read by the app.
"""

import argparse
import io
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, gaussian_filter1d

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = BACKEND / "tests" / "fixtures"
SAMPLES = BACKEND.parent / "docs" / "samples"
TRUTH = FIXTURES / "arena.layout.json"

W, H = 1500, 1125  # both images; 80 m x 60 m in the reader's frame
SS = 3  # supersampling of the strokes
SEED = 2026

# The whiteboard's flat scene: the board's drawing surface sits in a larger canvas, then is warped
# to a slightly off-axis camera view.
SCENE = (1800, 1400)
BOARD = (240, 205, 1560, 1195)  # x0, y0, x1, y1 of the drawing surface in the scene (1320 x 990)
BOARD_PX_PER_M = (BOARD[2] - BOARD[0]) / 80
VIEW = np.float32([[92, 72], [1408, 50], [1424, 1068], [76, 1052]])  # board corners in the photo
FRAME_PX = 26


# ----- the truth, as strokes ---------------------------------------------------------------------


def chains(walls: list[dict]) -> list[list[tuple[float, float]]]:
    """Connected walls joined into drawn strokes (one pen path per L, corridor side or outline)."""
    left = [(tuple(w["a"]), tuple(w["b"])) for w in walls]
    out = []
    while left:
        a, b = left.pop(0)
        path = [a, b]
        grown = True
        while grown:
            grown = False
            for i, (p, q) in enumerate(left):
                if p == path[-1] and q != path[0]:
                    path.append(q)
                elif p == path[-1]:  # closes the loop
                    path.append(q)
                    left.pop(i)
                    grown = False
                    break
                else:
                    continue
                left.pop(i)
                grown = True
                break
        out.append(path)
    return out


GLYPHS = {  # strokes in a unit box, x right, y down
    "A": [[(0.05, 1.0), (0.48, 0.0), (0.95, 1.0)], [(0.24, 0.64), (0.78, 0.62)]],
    "B": [
        [(0.18, 0.0), (0.16, 0.52), (0.17, 1.0)],
        [(0.16, 0.02), (0.62, 0.0), (0.88, 0.14), (0.84, 0.36), (0.58, 0.5), (0.17, 0.52)],
        [(0.3, 0.5), (0.72, 0.52), (0.95, 0.72), (0.88, 0.92), (0.55, 1.0), (0.17, 0.98)],
    ],
    "X": [[(0.02, 0.0), (0.5, 0.5), (0.98, 1.0)], [(0.98, 0.0), (0.5, 0.5), (0.02, 1.0)]],
}
GLYPH_M = (3.3, 4.0)  # width, height of a letter in metres


# ----- the pen -----------------------------------------------------------------------------------


def soft_cap(d: np.ndarray, cap: float) -> np.ndarray:
    """Rows of `d` (vectors) shortened smoothly so none is longer than `cap`."""
    r = np.hypot(d[:, 0], d[:, 1])
    return d * (cap * np.tanh(r / cap) / np.maximum(r, 1e-9))[:, None]


class Pen:
    """Turns metre paths into a hand-drawn ink coverage image (value = ink density 0..255)."""

    def __init__(self, shape: tuple[int, int], px_per_m: float, rng: np.random.Generator):
        self.shape, self.k, self.rng = shape, px_per_m, rng
        self.canvas = np.zeros((shape[1] * SS, shape[0] * SS), np.uint8)

    def smooth(self, n: int, corr_px: float) -> np.ndarray:
        pad = 3 * int(corr_px)  # normalised over the padded run, so a short stroke keeps its drift
        noise = gaussian_filter1d(self.rng.standard_normal(n + 2 * pad), corr_px)
        return (noise / noise.std())[pad : pad + n]

    def path(self, pts, origin, wobble_m, tremor_m=0.0, step=1.0, cap_m=None) -> np.ndarray:
        """The dense pixel path of a polyline: resampled, then pushed around by hand drift.

        `cap_m` softly limits the total drift from the polyline (never more than that)."""
        p = np.array(pts, float) * self.k + np.array(origin, float)
        seg = np.hypot(*np.diff(p, axis=0).T)
        s = np.concatenate([[0], np.cumsum(seg)])
        t = np.arange(0, s[-1], step)
        t = np.append(t, s[-1])
        xy = np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1)
        n = len(t)
        base = xy
        for amp, corr in ((wobble_m, 7 * self.k), (tremor_m, 0.8 * self.k)):
            if amp > 0:
                d = np.stack([self.smooth(n, corr), self.smooth(n, corr)], 1) * amp * self.k
                xy = xy + d
        if cap_m is not None:
            xy = base + soft_cap(xy - base, cap_m * self.k)
        return xy

    def stroke(self, xy, width_m, dens=(1.0, 1.0), taper=0.0, pool=0.0, width_var=0.12):
        """Stamp discs along `xy`. Width wanders, taper thins the ends, pool darkens them."""
        n = len(xy)
        w = width_m * self.k * (1 + width_var * self.smooth(n, 0.9 * self.k) * 0.5)
        along = np.linspace(0, 1, n)
        if taper:
            end = np.minimum(along, 1 - along) * n / (taper * self.k)
            w = w * (0.45 + 0.55 * np.clip(end, 0, 1))
        lo, hi = dens
        d = lo + (hi - lo) * (0.5 + 0.5 * np.tanh(self.smooth(n, 1.6 * self.k)))
        if pool:
            ends = np.minimum(np.arange(n), n - 1 - np.arange(n)) / (0.5 * self.k)
            d = d + pool * np.clip(1 - ends, 0, 1)
        d = np.clip(d, 0, 1)
        shift = 4
        for (x, y), r, v in zip(xy, w, d, strict=True):
            c = (round(x * SS * (1 << shift)), round(y * SS * (1 << shift)))
            cv2.circle(
                self.canvas,
                c,
                round(r * SS * 0.5 * (1 << shift)),
                int(v * 255),
                -1,
                cv2.LINE_AA,
                shift,
            )

    def coverage(self) -> np.ndarray:
        """Ink density 0..1 at the image size."""
        small = cv2.resize(self.canvas, self.shape, interpolation=cv2.INTER_AREA)
        return small.astype(np.float32) / 255


def drawn(layout: dict) -> list[dict]:
    """Every pen stroke of the arena: walls, covers, letters (metres)."""
    out = [{"kind": "wall", "pts": c, "closed": False} for c in chains(layout["walls"])]
    for cover in layout["covers"]:
        pts = [tuple(p) for p in cover["points"]]
        out.append({"kind": "cover", "pts": pts + [pts[0]], "closed": True})
    for letter, key in (("A", "spawn_a"), ("B", "spawn_b"), ("X", "objective")):
        cx, cy = layout["markers"][key]
        for g in GLYPHS[letter]:
            pts = [(cx + (u - 0.5) * GLYPH_M[0], cy + (v - 0.5) * GLYPH_M[1]) for u, v in g]
            out.append({"kind": "letter", "pts": pts, "closed": False, "round": len(g) > 3})
    return out


def smooth_polyline(pts, per_segment=8):
    """Catmull-Rom through the points: handwriting is round where the sketch is a polyline."""
    p = np.array(pts, float)
    if len(p) < 3:
        return p
    q = np.vstack([p[0], p, p[-1]])
    out = []
    for i in range(1, len(q) - 2):
        for t in np.linspace(0, 1, per_segment, endpoint=False):
            out.append(
                0.5
                * (
                    2 * q[i]
                    + (-q[i - 1] + q[i + 1]) * t
                    + (2 * q[i - 1] - 5 * q[i] + 4 * q[i + 1] - q[i + 2]) * t**2
                    + (-q[i - 1] + 3 * q[i] - 3 * q[i + 1] + q[i + 2]) * t**3
                )
            )
    out.append(q[-2])
    return np.array(out)


def pen_strokes(
    pen: Pen,
    layout: dict,
    origin,
    *,
    width_m,
    letter_m,
    wobble,
    tremor,
    dens,
    taper,
    pool,
    jitter_m,
    rng,
    width_var=0.12,
) -> None:
    for s in drawn(layout):
        pts = [
            np.array(p) + rng.normal(0, jitter_m * (0.35 if s["kind"] == "letter" else 1), 2)
            for p in s["pts"]
        ]
        if s.get("round"):
            pts = smooth_polyline(pts, 10)
        elif s["closed"]:
            pts = list(pts[:-1]) + [pts[0] + (pts[1] - pts[0]) * 0.07]  # a small overshoot
            pts = np.array(pts)
        else:
            pts = np.array(pts)
        w = letter_m if s["kind"] == "letter" else width_m
        wob = wobble * (0.5 if s["kind"] == "letter" else 1.0)
        xy = pen.path(pts, origin, wob, tremor)
        pen.stroke(xy, w, dens, taper, pool, width_var)


# ----- the tablet sketch -------------------------------------------------------------------------


def tablet(layout: dict, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    pen = Pen((W, H), W / 80, rng)
    pen_strokes(
        pen,
        layout,
        (0, 0),
        width_m=0.2,
        letter_m=0.19,
        wobble=0.07,
        tremor=0.01,
        dens=(0.93, 1.0),
        taper=0.35,
        pool=0.0,
        jitter_m=0.08,
        rng=rng,
        width_var=0.3,
    )
    a = pen.coverage()[..., None]
    ink = np.array([34, 36, 44], np.float32)
    img = 255 * (1 - a) + ink * a
    return np.clip(img + 0.5, 0, 255).astype(np.uint8)


# ----- the whiteboard photo ----------------------------------------------------------------------


def blur_noise(rng, shape, sigma) -> np.ndarray:
    n = gaussian_filter(rng.standard_normal(shape).astype(np.float32), sigma)
    return n / (n.std() + 1e-9)


def ghost_marks(rng, shape) -> np.ndarray:
    """Faint earlier writing and doodles on the board, half wiped away: ink alpha, 3 colours."""
    ghosts = np.zeros((*shape[::-1], 3), np.float32)
    alpha = np.zeros(shape[::-1], np.float32)
    k = BOARD_PX_PER_M
    x0, y0 = BOARD[0], BOARD[1]

    def add(layer_pen: Pen, colour: tuple[int, int, int], level: float):
        cov = layer_pen.coverage() * level
        nonlocal alpha, ghosts
        weight = cov / np.maximum(alpha + cov, 1e-6)
        ghosts = ghosts * (1 - weight[..., None]) + np.array(colour, np.float32) * weight[..., None]
        alpha = np.clip(alpha + cov * (1 - alpha), 0, 1)

    # lines of scribbled handwriting
    lines = [
        ((9, 2.0), 3, (70, 90, 160)),
        ((52, 56.5), 4, (70, 90, 160)),
        ((9, 33), 2, (150, 70, 70)),
        ((22, 49.5), 3, (60, 120, 90)),
        ((58, 40), 3, (70, 90, 160)),
    ]
    for (lx, ly), words, colour in lines:
        pen = Pen(shape, k, rng)
        cursor = lx
        for _ in range(words):
            for _ in range(int(rng.integers(3, 7))):  # a word: round letters, some with stems
                rx, ry = rng.uniform(0.22, 0.5), rng.uniform(0.35, 0.8)
                start = rng.uniform(0, 2 * np.pi)
                t = np.linspace(start, start + 2 * np.pi * rng.uniform(0.6, 0.95), 14)
                arc = np.stack([cursor + rx * np.cos(t), ly + ry * np.sin(t)], 1)
                pen.stroke(pen.path(arc, (x0, y0), 0.04, 0.02), 0.38, (0.7, 1.0), 0.3, 0.0)
                if rng.random() < 0.45:
                    top = ly - rng.uniform(0.9, 1.7) if rng.random() < 0.6 else ly + 1.2
                    stem = [(cursor + rx, ly + 0.5 * ry), (cursor + rx + 0.05, top)]
                    pen.stroke(pen.path(stem, (x0, y0), 0.04, 0.02), 0.38, (0.7, 1.0), 0.3, 0.0)
                cursor += 2 * rx + rng.uniform(0.15, 0.4)
            xs = np.array([cursor])
            cursor = xs[-1] + rng.uniform(1.0, 2.0)
        add(pen, colour, float(rng.uniform(0.28, 0.4)))
    # a few boxes and arrows
    pen = Pen(shape, k, rng)
    for bx, by, bw, bh in ((3.0, 4.0, 7.0, 4.5), (70.0, 47.0, 6.5, 5.0), (46.0, 49.0, 9.0, 3.5)):
        pts = [(bx, by), (bx + bw, by), (bx + bw, by + bh), (bx, by + bh), (bx, by)]
        pen.stroke(pen.path(pts, (x0, y0), 0.12, 0.03), 0.42, (0.7, 1.0), 0.3, 0.0)
    pen.stroke(pen.path([(10.5, 6.2), (17.0, 8.5)], (x0, y0), 0.1, 0.02), 0.42, (0.7, 1.0), 0.3, 0)
    pen.stroke(pen.path([(31, 31), (38, 28)], (x0, y0), 0.1, 0.02), 0.42, (0.7, 1.0), 0.3, 0.0)
    add(pen, (70, 90, 160), 0.22)
    # an old circled word near the middle of the board
    pen = Pen(shape, k, rng)
    angles = np.linspace(0, 2 * np.pi * 1.08, 40)
    ring = [(28 + 4.2 * np.cos(a) + 0.2 * np.sin(3 * a), 19 + 2.4 * np.sin(a)) for a in angles]
    pen.stroke(pen.path(ring, (x0, y0), 0.1, 0.02), 0.45, (0.7, 1.0), 0.3, 0.0)
    add(pen, (150, 70, 70), 0.2)

    # wipes take most of it off, in a few swipes, and leave a grey haze
    wipe = np.zeros(shape[::-1], np.float32)
    swipes = [
        ((6, 5), (40, 30)),
        ((58, 34), (74, 52)),
        ((10, 50), (45, 52)),
        ((45, 12), (70, 4)),
        ((20, 30), (40, 40)),
    ]
    for (ax, ay), (bx, by) in swipes:
        pen = Pen(shape, k, rng)
        pts = [
            (ax, ay),
            ((ax + bx) / 2 + rng.normal(0, 2), (ay + by) / 2 + rng.normal(0, 2)),
            (bx, by),
        ]
        pen.stroke(
            pen.path(smooth_polyline(pts, 20), (x0, y0), 0.4, 0.0),
            float(rng.uniform(5, 8)),
            (0.8, 1.0),
            0.0,
            0.0,
            0.0,
        )
        wipe = np.maximum(wipe, gaussian_filter(pen.coverage(), 6))
    alpha = alpha * (1 - 0.85 * wipe)
    haze = gaussian_filter(wipe, 25) * 0.02 + wipe * 0.015
    return np.concatenate([ghosts, alpha[..., None], haze[..., None]], axis=2)


def board_scene(layout: dict, seed: int, draw=None) -> np.ndarray:
    """The flat scene: wall, aluminium frame, board with ghosts and the map in marker (RGB).

    `draw(pen, rng)` replaces the default marker strokes (the pen starts at the board corner)."""
    rng = np.random.default_rng(seed)
    sw, sh = SCENE
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    # painted wall, lit from the top left
    light = 1.0 - 0.08 * (xx / sw) - 0.06 * (yy / sh)
    wall_tex = blur_noise(rng, (sh, sw), 14) * 2.0 + blur_noise(rng, (sh, sw), 1.5) * 1.2
    scene = np.empty((sh, sw, 3), np.float32)
    for c, base in enumerate((216, 211, 199)):
        scene[..., c] = base * light + wall_tex
    x0, y0, x1, y1 = BOARD
    # soft shadow of the board on the wall, to the lower right
    shadow = np.zeros((sh, sw), np.float32)
    shadow[y0 - FRAME_PX + 16 : y1 + FRAME_PX + 18, x0 - FRAME_PX + 14 : x1 + FRAME_PX + 16] = 1
    shadow = gaussian_filter(shadow, 12)
    scene *= (1 - 0.22 * shadow)[..., None]
    # aluminium frame
    f = FRAME_PX
    frame = np.zeros((sh, sw), bool)
    frame[y0 - f : y1 + f, x0 - f : x1 + f] = True
    metal = np.empty((sh, sw, 3), np.float32)
    dist = np.minimum.reduce([xx - (x0 - f), (x1 + f) - xx, yy - (y0 - f), (y1 + f) - yy])
    band = np.clip(dist / f, 0, 1)
    profile = (
        168
        + 62 * np.exp(-(((band - 0.18) / 0.12) ** 2))
        - 28 * np.exp(-(((band - 0.9) / 0.1) ** 2))
    )
    streak = gaussian_filter(rng.standard_normal((sh, sw)).astype(np.float32), (0.6, 18)) * 3
    for c, tint in enumerate((0.99, 1.0, 1.02)):
        metal[..., c] = (profile + streak) * tint
    scene[frame] = metal[frame]
    # the board
    board = np.zeros((sh, sw), bool)
    board[y0:y1, x0:x1] = True
    surface = (
        214
        + 3 * blur_noise(rng, (sh, sw), 40)
        + 1.6 * gaussian_filter(rng.standard_normal((sh, sw)).astype(np.float32), (1.2, 22)) * 3
    )
    inner = np.minimum.reduce([xx - x0, x1 - xx, yy - y0, y1 - yy])
    surface = surface - 14 * np.exp(-np.maximum(inner, 0) / 9)  # edge shadow inside the frame
    tint = np.array([0.985, 1.0, 1.004], np.float32)
    for c in range(3):
        scene[..., c] = np.where(board, surface * tint[c], scene[..., c])
    # earlier writing, half wiped
    g = ghost_marks(rng, (sw, sh))
    ga, haze = g[..., 3], g[..., 4]
    for c in range(3):
        base = scene[..., c] * (1 - haze * board)
        scene[..., c] = np.where(board, base * (1 - ga) + g[..., c] * ga, scene[..., c])
    # the map, in dark blue marker
    pen = Pen((sw, sh), BOARD_PX_PER_M, rng)
    if draw is not None:
        draw(pen, rng)
    else:
        pen_strokes(
            pen,
            layout,
            (x0, y0),
            width_m=0.56,
            letter_m=0.42,
            wobble=0.2,
            tremor=0.04,
            dens=(0.82, 0.94),
            taper=0.0,
            pool=0.1,
            jitter_m=0.12,
            rng=rng,
        )
    a = np.clip(pen.coverage() * 1.04, 0, 1)
    a = np.clip(a + 0.3 * blur_noise(rng, (sh, sw), 0.9) * a * (1 - a) * 4, 0, 1)  # ragged edges
    ink = np.array([30, 42, 100], np.float32)
    scene = scene * (1 - a[..., None]) + ink * a[..., None]
    return scene


def photo(scene: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """The camera: perspective, vignette, glare, blur, noise. Returns the photo and the warp."""
    rng = np.random.default_rng(seed + 1)
    x0, y0, x1, y1 = BOARD
    src = np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
    warp = cv2.getPerspectiveTransform(src, VIEW)
    img = cv2.warpPerspective(
        scene, warp, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT101
    )
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # the lens: darker corners, a lit top left
    r = np.hypot((xx - W * 0.46) / (W * 0.75), (yy - H * 0.5) / (H * 0.75))
    img *= (1 - 0.2 * np.clip(r, 0, 1.2) ** 2)[..., None]
    # glare: a soft diagonal band from the window, with a hot spot
    ux, uy = np.cos(np.radians(62)), np.sin(np.radians(62))
    d = (xx - 1020) * uy - (yy - 330) * ux  # distance from the band's centre line
    band = np.exp(-((d / 150) ** 2)) * (0.8 + 0.2 * blur_noise(rng, (H, W), 60))
    along = np.exp(-((((xx - 1020) * ux + (yy - 330) * uy) / 700) ** 2))
    spot = np.exp(-(((xx - 1130) / 140) ** 2 + ((yy - 250) / 90) ** 2))
    # the window's reflection adds light to board and ink alike; the board clips to white first
    glare = 85 * band * along + 55 * spot
    img = img + glare[..., None] * np.array([1.0, 0.99, 0.94], np.float32)
    # a slight blur, then sensor noise
    img = cv2.GaussianBlur(img, (0, 0), 0.8)
    img += rng.normal(0, 2.2, img.shape[:2])[..., None] + rng.normal(0, 1.3, img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    buf = io.BytesIO()  # the phone saved a JPEG
    Image.fromarray(img).save(buf, "JPEG", quality=90, subsampling=0)
    return np.asarray(Image.open(io.BytesIO(buf.getvalue())).convert("RGB")), warp


def warp_layout(layout: dict, warp: np.ndarray) -> dict:
    """The truth as it lies in the photo: what a reader that sees only the image should find."""
    m = 80 / W  # the reader's metres per pixel, both axes

    def to_photo(p) -> list[float]:
        x = BOARD[0] + p[0] * BOARD_PX_PER_M
        y = BOARD[1] + p[1] * BOARD_PX_PER_M
        u, v, w = warp @ np.array([x, y, 1.0])
        return [round((u / w + 0.5) * m, 2), round((v / w + 0.5) * m, 2)]

    return {
        "version": 1,
        "size_m": layout["size_m"],
        "walls": [{"a": to_photo(w["a"]), "b": to_photo(w["b"])} for w in layout["walls"]],
        "covers": [
            {"points": [to_photo(p) for p in c["points"]], "height": c["height"]}
            for c in layout["covers"]
        ],
        "markers": {k: to_photo(v) for k, v in layout["markers"].items()},
    }


def save_png(img: np.ndarray, path: Path) -> None:
    clean = Image.new("RGB", (img.shape[1], img.shape[0]))
    clean.putdata([tuple(p) for p in img.reshape(-1, 3)])  # pixels only, like strip_metadata.py
    path.parent.mkdir(parents=True, exist_ok=True)
    clean.save(path, "PNG")


def make(layout: dict, seed: int = SEED) -> dict[str, np.ndarray | dict]:
    scene = board_scene(layout, seed)
    whiteboard, warp = photo(scene, seed)
    return {
        "whiteboard": whiteboard,
        "tablet": tablet(layout, seed + 2),
        "whiteboard_truth": warp_layout(layout, warp),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=SAMPLES, help="where the PNGs go")
    out = ap.parse_args().out
    layout = json.loads(TRUTH.read_text())
    made = make(layout)
    save_png(made["whiteboard"], out / "whiteboard-sketch.png")
    save_png(made["tablet"], out / "tablet-sketch.png")
    (FIXTURES / "whiteboard-sketch.layout.json").write_text(
        json.dumps(made["whiteboard_truth"], indent=1) + "\n"
    )
    print("wrote", out / "whiteboard-sketch.png", out / "tablet-sketch.png")


if __name__ == "__main__":
    main()
