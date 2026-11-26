"""Exact longest clear lines from a spot: rays against thick walls, full covers and the bounds."""

import numpy as np

from app.layout import Layout
from app.rules.grid import WALL_THICKNESS_M

Bounds = tuple[float, float, float, float]  # xmin, ymin, xmax, ymax
Point = tuple[float, float]

WALL_R = WALL_THICKNESS_M / 2
EPS = 1e-4  # radians: how far past a corner a grazing ray is aimed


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
        for i, (p, q) in enumerate(lines):  # where two blocking lines cross: a room corner
            for r, s in lines[i + 1 :]:
                hit = _crossing(p, q, r, s)
                if hit is not None:
                    corners.append((hit, (WALL_R, 1.5 * WALL_R)))
        self.sides = np.array(sides, float).reshape(-1, 2, 2)
        self.circles = np.array(circles, float).reshape(-1, 2)
        self.corners = corners


def _crossing(p, q, r, s) -> Point | None:
    d1, d2 = q - p, s - r
    denom = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(denom) < 1e-12:
        return None
    w = r - p
    t = (w[0] * d2[1] - w[1] * d2[0]) / denom
    u = (w[0] * d1[1] - w[1] * d1[0]) / denom
    if 0 < t < 1 and 0 < u < 1:
        hit = p + t * d1
        return float(hit[0]), float(hit[1])
    return None


def _angles(scene: Scene, origin: Point) -> np.ndarray:
    """Directions where the free run can peak: just either side of every corner."""
    out = []
    for (x, y), radii in scene.corners:
        dx, dy = x - origin[0], y - origin[1]
        dist = np.hypot(dx, dy)
        if dist < 1e-9:
            continue
        base = np.arctan2(dy, dx)
        out += [base - EPS, base + EPS]
        for r in radii:
            spread = np.arcsin(min(1.0, r / dist)) + EPS
            out += [base - spread, base + spread]
    return np.array(out)


def free_runs(scene: Scene, origin: Point) -> tuple[np.ndarray, np.ndarray]:
    """(lengths, unit directions) of the clear lines from origin along each candidate direction."""
    ang = _angles(scene, origin)
    dirs = np.stack([np.cos(ang), np.sin(ang)], axis=-1)
    dx, dy = dirs[:, :1], dirs[:, 1:]
    ox, oy = origin
    x0, y0, x1, y1 = scene.bounds
    with np.errstate(divide="ignore", invalid="ignore"):
        tx = np.where(dx > 0, (x1 - ox) / dx, np.where(dx < 0, (x0 - ox) / dx, np.inf))
        ty = np.where(dy > 0, (y1 - oy) / dy, np.where(dy < 0, (y0 - oy) / dy, np.inf))
        run = np.minimum(tx, ty)[:, 0]
        if len(scene.sides):
            p, e = scene.sides[:, 0], scene.sides[:, 1] - scene.sides[:, 0]
            wx, wy = p[:, 0] - ox, p[:, 1] - oy
            denom = dx * e[:, 1] - dy * e[:, 0]
            t = (wx * e[:, 1] - wy * e[:, 0]) / denom
            u = (wx * dy - wy * dx) / denom
            hit = (np.abs(denom) > 1e-12) & (t >= 0) & (u >= 0) & (u <= 1)
            run = np.minimum(run, np.where(hit, t, np.inf).min(axis=1))
        if len(scene.circles):
            ocx, ocy = ox - scene.circles[:, 0], oy - scene.circles[:, 1]
            b = dx * ocx + dy * ocy
            c = ocx**2 + ocy**2 - WALL_R**2
            disc = b * b - c
            t = -b - np.sqrt(disc)
            hit = (disc >= 0) & (t >= 0) & (c > 0)
            run = np.minimum(run, np.where(hit, t, np.inf).min(axis=1))
    return run, dirs


def longest_line(scene: Scene, origins: np.ndarray) -> tuple[float, Point, Point]:
    """The longest clear line from any origin: (length, from, to)."""
    best = (-1.0, (0.0, 0.0), (0.0, 0.0))
    for origin in origins:
        o = (float(origin[0]), float(origin[1]))
        run, dirs = free_runs(scene, o)
        if run.size == 0:
            continue
        i = int(np.argmax(run))
        if run[i] > best[0]:
            end = (o[0] + dirs[i, 0] * run[i], o[1] + dirs[i, 1] * run[i])
            best = (float(run[i]), o, (float(end[0]), float(end[1])))
    return best
