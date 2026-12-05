"""Places a hand-drawn photo's answer key over the reading: scale, turn and offset, nothing else."""

from dataclasses import dataclass
from math import atan2, cos, degrees, hypot, sin

import numpy as np
from scipy.spatial import cKDTree

from app.evals.sketch_match import NEAR_M, STEP_M, Plan, Seg, _distances, _seg_array, outline

FIT_STEP_M = 0.25  # spacing of the points both sides are sampled at
PAIR_START_M = (
    3.0  # a reading point pairs with a key point at most this far, then half, down to NEAR_M
)
MOVE_M = 0.001  # a pass that moves the key's box corners less than this is the last
MAX_PASSES = 200
MIN_KEPT = 0.5  # share of the key's wall length that must lie within NEAR_M of a reading wall
MAX_TURN_DEG = 20.0  # photos are taken upright
PAIR_MIN = 3


@dataclass(frozen=True)
class Similarity:
    """p -> scale * R(turn) p + (x, y)."""

    scale: float = 1.0
    turn: float = 0.0  # radians
    x: float = 0.0
    y: float = 0.0

    def __call__(self, points: np.ndarray) -> np.ndarray:
        c, s = cos(self.turn) * self.scale, sin(self.turn) * self.scale
        px, py = points[:, 0], points[:, 1]
        return np.column_stack([c * px - s * py + self.x, s * px + c * py + self.y])


@dataclass(frozen=True)
class Fit:
    map: Similarity
    ok: bool
    reason: str  # "" when ok: "kept" (under half the key's wall within 0.8 m) or "turned"
    scale: float
    turn_deg: float
    kept: float  # share of the key's wall length within NEAR_M of a reading wall
    residual_mean: float = 0.0  # key wall points to the nearest reading wall (those within 3 m), m
    residual_p90: float = 0.0  # a keystone shows here: the far side lies further off


def _box(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return points.min(0), points.max(0)


def _outline_points(plan: Plan, step: float) -> np.ndarray:
    parts = [_wall_points(w, step) for w in plan.walls]
    parts += [outline(pts, step) for pts, _ in plan.covers]
    return np.vstack(parts) if parts else np.zeros((0, 2))


def _wall_points(wall: Seg, step: float) -> np.ndarray:
    (ax, ay), (bx, by) = wall
    n = max(1, int(np.ceil(hypot(bx - ax, by - ay) / step)))
    t = np.linspace(0.0, 1.0, n + 1)[:, None]
    return np.array([ax, ay]) + t * np.array([bx - ax, by - ay])


def _solve(src: np.ndarray, dst: np.ndarray) -> Similarity:
    """Least squares scale, turn and offset taking `src` onto `dst`; no mirror, one scale."""
    zs, zd = src[:, 0] + 1j * src[:, 1], dst[:, 0] + 1j * dst[:, 1]
    ms, md = zs.mean(), zd.mean()
    a = (np.conj(zs - ms) * (zd - md)).sum() / (np.abs(zs - ms) ** 2).sum()
    t = md - a * ms
    return Similarity(float(abs(a)), float(atan2(a.imag, a.real)), float(t.real), float(t.imag))


def _start(key: np.ndarray, reading: np.ndarray) -> Similarity:
    """The key's box on the reading's: same middle, scale from the long sides, no turn."""
    (klo, khi), (rlo, rhi) = _box(key), _box(reading)
    scale = float((rhi - rlo).max() / max((khi - klo).max(), 1e-9))
    middle_k, middle_r = (klo + khi) / 2, (rlo + rhi) / 2
    return Similarity(scale, 0.0, *(middle_r - scale * middle_k))


def fit_key(key: Plan, reading: Plan) -> Fit:
    """One fixed procedure, never a search for the best score; markers take no part."""
    key_pts, read_pts = _outline_points(key, FIT_STEP_M), _outline_points(reading, FIT_STEP_M)
    if len(key_pts) < PAIR_MIN or len(read_pts) < PAIR_MIN:
        return Fit(Similarity(), False, "kept", 1.0, 0.0, 0.0)
    corners = np.array([_box(key_pts)[0], _box(key_pts)[1]])
    corners = np.array([[x, y] for x in corners[:, 0] for y in corners[:, 1]])
    current = _start(key_pts, read_pts)
    reach = PAIR_START_M
    while True:
        for _ in range(MAX_PASSES):
            tree = cKDTree(current(key_pts))
            dist, nearest = tree.query(read_pts)
            take = dist <= reach
            if take.sum() < PAIR_MIN:
                break
            new = _solve(key_pts[nearest[take]], read_pts[take])
            moved = float(np.abs(new(corners) - current(corners)).max())
            current = new
            if moved < MOVE_M:
                break
        if reach <= NEAR_M:
            break
        reach = max(reach / 2, NEAR_M)
    return judged(key, reading, current)


def judged(key: Plan, reading: Plan, mapping: Similarity) -> Fit:
    """The fit's verdict: it stands unless it turned over 20 degrees or left the key's walls off."""
    walls = _seg_array(reading.walls)
    key_walls = [(a, b) for a, b in key.walls]
    total = near = 0.0
    gaps: list[np.ndarray] = []
    for a, b in key_walls:
        pts = _wall_points((a, b), STEP_M)
        moved = mapping(pts)
        length = hypot(b[0] - a[0], b[1] - a[1]) * mapping.scale
        total += length
        if len(walls):
            nearest = _distances(moved, walls).min(axis=1)
            near += length * float((nearest <= NEAR_M).mean())
            gaps.append(nearest[nearest <= PAIR_START_M])
    kept = near / total if total else 0.0
    turn = degrees(mapping.turn)
    turn = (turn + 180.0) % 360.0 - 180.0
    reason = "turned" if abs(turn) > MAX_TURN_DEG else "kept" if kept < MIN_KEPT else ""
    seen = np.concatenate(gaps) if gaps else np.zeros(0)
    mean, p90 = (float(seen.mean()), float(np.percentile(seen, 90))) if len(seen) else (0.0, 0.0)
    return Fit(mapping, not reason, reason, mapping.scale, turn, kept, mean, p90)


def place(key: Plan, mapping: Similarity) -> Plan:
    """The key in the reading's frame."""
    return key.moved(mapping)
