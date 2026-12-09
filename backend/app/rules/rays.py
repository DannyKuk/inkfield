"""Exact longest clear lines from a spot: rays against thick walls, full covers and the bounds."""

import math

import numpy as np

from app.layout import Layout
from app.rules.grid import WALL_THICKNESS_M

Bounds = tuple[float, float, float, float]  # xmin, ymin, xmax, ymax
Point = tuple[float, float]

WALL_R = WALL_THICKNESS_M / 2
EPS = 1e-4  # radians: how far past a corner a grazing ray is aimed
FIRST_BLOCK = 16  # edges in the first block tested against every direction
# A line counts as longer only by more than this: CPUs differ in the last bits of sin and cos,
# so a mirrored map's equal lines would otherwise pick a different winner on another machine.
TIE_M = 1e-9


class Scene:
    """What blocks sight: segments, circles (wall ends) and the corners worth aiming rays at."""

    def __init__(self, layout: Layout, bounds: Bounds):
        self.bounds = bounds
        sides, circles, lines = [], [], []  # sides: blocking edges; lines: centre lines
        corners: list[tuple[Point, tuple[float, ...]]] = []  # (point, radii to graze it by)
        for wall in layout.walls:
            a, b = np.array(wall.a), np.array(wall.b)
            circles += [wall.a, wall.b]
            corners += [(wall.a, (WALL_R,)), (wall.b, (WALL_R,))]
            lines.append((a, b))
            length = np.hypot(*(b - a))
            if length > 0:
                n = np.array([-(b - a)[1], (b - a)[0]]) / length * WALL_R
                sides += [(a + n, b + n), (a - n, b - n)]
        for cover in layout.covers:
            if cover.height != "full":
                continue
            pts = [np.array(p) for p in cover.points]
            for i, p in enumerate(pts):
                sides.append((p, pts[i - 1]))
                lines.append((p, pts[i - 1]))
                corners.append((tuple(p), ()))
        x0, y0, x1, y1 = bounds
        corners += [((x, y), ()) for x in (x0, x1) for y in (y0, y1)]
        corners += _crossings(lines)
        self.sides = np.array(sides, float).reshape(-1, 2, 2)
        self.circles = np.array(circles, float).reshape(-1, 2)
        self.points = np.array([c[0] for c in corners], float).reshape(-1, 2)
        self.radii = np.full((len(corners), 2), np.nan)  # the radii to graze each corner by
        for i, (_, radii) in enumerate(corners):
            self.radii[i, : len(radii)] = radii


def _crossings(lines: list[tuple[np.ndarray, np.ndarray]]) -> list[tuple[Point, tuple[float, ...]]]:
    """Where two blocking lines cross (a room corner), in pair order."""
    if len(lines) < 2:
        return []
    p, q = (np.array([line[k] for line in lines], float) for k in (0, 1))
    d = q - p
    n = len(lines)
    found = []
    for lo in range(0, n - 1, 128):  # blocks of rows keep the pair arrays small
        rows = np.arange(lo, min(lo + 128, n - 1))
        d1, d2 = d[rows, None], d[None]  # (rows, 1, 2) and (1, n, 2)
        w = p[None] - p[rows, None]
        denom = d1[..., 0] * d2[..., 1] - d1[..., 1] * d2[..., 0]
        ok = (np.abs(denom) >= 1e-12) & (np.arange(n)[None] > rows[:, None])
        denom = np.where(ok, denom, 1.0)
        t = (w[..., 0] * d2[..., 1] - w[..., 1] * d2[..., 0]) / denom
        u = (w[..., 0] * d1[..., 1] - w[..., 1] * d1[..., 0]) / denom
        ok &= (t > 0) & (t < 1) & (u > 0) & (u < 1)
        i, j = np.nonzero(ok)
        hit = p[rows[i]] + t[i, j, None] * d[rows[i]]
        found += [((float(x), float(y)), (WALL_R, 1.5 * WALL_R)) for x, y in hit]
    return found


def _directions(scene: Scene, origin: Point) -> np.ndarray:
    """Unit directions where the free run can peak: just either side of every corner."""
    dx, dy = scene.points[:, 0] - origin[0], scene.points[:, 1] - origin[1]
    dist = np.hypot(dx, dy)
    near = dist < 1e-9
    safe = np.where(near, 1.0, dist)
    base = np.arctan2(dy, dx)[:, None]
    spread = np.arcsin(np.minimum(1.0, scene.radii / safe[:, None])) + EPS
    ang = np.concatenate([base - EPS, base + EPS, base - spread, base + spread], axis=1)
    has = ~np.isnan(spread)
    keep = np.concatenate([np.ones((len(dist), 2), bool), has, has], axis=1)
    keep &= ~near[:, None]
    # per corner: -EPS, +EPS, then -spread, +spread for each radius, as the rays were first made
    ang = ang[:, [0, 1, 2, 4, 3, 5]]
    keep = keep[:, [0, 1, 2, 4, 3, 5]]
    ang = ang[keep]
    return np.stack([np.cos(ang), np.sin(ang)], axis=-1)


def _run_to_bounds(scene: Scene, origin: Point, dirs: np.ndarray) -> np.ndarray:
    """How far each direction goes before it leaves the bounds: the most its free run can be."""
    dx, dy = dirs[:, 0], dirs[:, 1]
    ox, oy = origin
    x0, y0, x1, y1 = scene.bounds
    with np.errstate(divide="ignore", invalid="ignore"):
        tx = np.where(dx > 0, (x1 - ox) / dx, np.where(dx < 0, (x0 - ox) / dx, np.inf))
        ty = np.where(dy > 0, (y1 - oy) / dy, np.where(dy < 0, (y0 - oy) / dy, np.inf))
    return np.minimum(tx, ty)


def _side_hits(dirs: np.ndarray, origin: Point, sides: np.ndarray) -> np.ndarray:
    """Per direction, the distance to the nearest of these edges it crosses (inf if none)."""
    dx, dy = dirs[:, :1], dirs[:, 1:]
    p, e = sides[:, 0], sides[:, 1] - sides[:, 0]
    wx, wy = p[:, 0] - origin[0], p[:, 1] - origin[1]
    denom = dx * e[:, 1] - dy * e[:, 0]
    t = (wx * e[:, 1] - wy * e[:, 0]) / denom
    u = (wx * dy - wy * dx) / denom
    hit = (np.abs(denom) > 1e-12) & (t >= 0) & (u >= 0) & (u <= 1)
    return np.where(hit, t, np.inf).min(axis=1)


def _circle_hits(dirs: np.ndarray, origin: Point, circles: np.ndarray) -> np.ndarray:
    """Per direction, the distance to the nearest of these wall ends it hits (inf if none)."""
    dx, dy = dirs[:, :1], dirs[:, 1:]
    ocx, ocy = origin[0] - circles[:, 0], origin[1] - circles[:, 1]
    b = dx * ocx + dy * ocy
    c = ocx**2 + ocy**2 - WALL_R**2
    disc = b * b - c
    t = -b - np.sqrt(disc)
    hit = (disc >= 0) & (t >= 0) & (c > 0)
    return np.where(hit, t, np.inf).min(axis=1)


def _nearest_first(origin: Point, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Indices of the segments a[i]-b[i] by distance from origin, nearest first."""
    e = b - a
    length2 = np.maximum((e**2).sum(axis=1), 1e-18)
    t = np.clip(((np.asarray(origin) - a) * e).sum(axis=1) / length2, 0, 1)
    return np.argsort(np.hypot(*(a + t[:, None] * e - origin).T), kind="stable")


def _best_run(scene: Scene, origin: Point, floor: float) -> tuple[float, np.ndarray] | None:
    """(length, direction) of the longest clear line from origin if beyond `floor`."""
    dirs = _directions(scene, origin)
    run = _run_to_bounds(scene, origin, dirs)
    alive = np.nonzero(run > floor)[0]
    blocks = []
    if len(scene.sides):
        order = _nearest_first(origin, scene.sides[:, 0], scene.sides[:, 1])
        blocks += [(_side_hits, scene.sides[i]) for i in _split(order)]
    if len(scene.circles):
        order = _nearest_first(origin, scene.circles, scene.circles)
        blocks += [(_circle_hits, scene.circles[i]) for i in _split(order)]
    with np.errstate(divide="ignore", invalid="ignore"):
        for hits, items in blocks:
            if not alive.size:
                return None
            run[alive] = np.minimum(run[alive], hits(dirs[alive], origin, items))
            alive = alive[run[alive] > floor]
    if not alive.size:
        return None
    runs = run[alive]
    best = alive[np.argmax(runs >= runs.max() - TIE_M)]  # the first of the tied longest
    return float(run[best]), dirs[best]


def _split(order: np.ndarray) -> list[np.ndarray]:
    """Index blocks that double in size: the first few edges cut most directions at once."""
    out, lo, size = [], 0, FIRST_BLOCK
    while lo < len(order):
        out.append(order[lo : lo + size])
        lo, size = lo + size, size * 2
    return out


def longest_line(
    scene: Scene, origins: np.ndarray, beat: float = -math.inf
) -> tuple[float, Point, Point] | None:
    """The longest clear line from any origin (length, from, to), if beyond `beat`; the first
    origin wins a tie."""
    found = None
    for origin in origins:
        o = (float(origin[0]), float(origin[1]))
        best = _best_run(scene, o, beat + TIE_M)
        if best is not None:
            beat, direction = best
            end = (o[0] + direction[0] * beat, o[1] + direction[1] * beat)
            found = (beat, o, (float(end[0]), float(end[1])))
    return found
