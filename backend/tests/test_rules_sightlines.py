"""Rule 8 on busy maps: same answers as the first (slow) algorithm, and fast."""

from pathlib import Path

import numpy as np
import pytest

from app.layout import MAX_WALLS, Layout
from app.rules.base import RuleContext, load_rules
from app.rules.grid import WALL_THICKNESS_M
from app.rules.rays import Scene, longest_line
from app.rules.rule_sightlines import map_bounds, sample_points
from app.rules.sight import Sight
from tests.timing import best_cpu_seconds, reference_seconds

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = ["digital-sketch", "paper-sketch"]
SIZE = (80.0, 60.0)


def random_map(n_walls: int, seed: int, covers: int = 0) -> Layout:
    """Seeded 80x60 map: walls 2-8 m long, mostly axis-aligned, plus boxes; X in the middle."""
    rng = np.random.default_rng(seed)
    walls = []
    for _ in range(n_walls):
        x, y = rng.uniform(2, SIZE[0] - 2), rng.uniform(2, SIZE[1] - 2)
        length = rng.uniform(2, 8)
        ang = rng.choice([0, np.pi / 2]) if rng.random() < 0.7 else rng.uniform(0, np.pi)
        bx = np.clip(x + length * np.cos(ang), 0.5, SIZE[0] - 0.5)
        by = np.clip(y + length * np.sin(ang), 0.5, SIZE[1] - 0.5)
        walls.append({"a": [round(x, 2), round(y, 2)], "b": [round(bx, 2), round(by, 2)]})
    boxes = []
    for _ in range(covers):
        x, y = rng.uniform(2, SIZE[0] - 5), rng.uniform(2, SIZE[1] - 5)
        w, h = rng.uniform(1, 4, size=2)
        pts = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
        boxes.append({"points": np.round(pts, 2).tolist(), "height": rng.choice(["full", "low"])})
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": list(SIZE),
            "walls": walls,
            "covers": boxes,
            "markers": {"spawn_a": [1.0, 30.0], "spawn_b": [79.0, 30.0], "objective": [40.0, 30.0]},
        }
    )


def sample(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())


# --- the first algorithm, kept as the reference ----------------------------------------------

WALL_R = WALL_THICKNESS_M / 2
EPS = 1e-4


class ReferenceScene:
    def __init__(self, layout, bounds):
        self.bounds = bounds
        sides, circles, lines, corners = [], [], [], []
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
        for i, (p, q) in enumerate(lines):
            for r, s in lines[i + 1 :]:
                hit = _crossing(p, q, r, s)
                if hit is not None:
                    corners.append((hit, (WALL_R, 1.5 * WALL_R)))
        self.sides = np.array(sides, float).reshape(-1, 2, 2)
        self.circles = np.array(circles, float).reshape(-1, 2)
        self.corners = corners


def _crossing(p, q, r, s):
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


def _angles(scene, origin):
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


def free_runs(scene, origin):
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


def reference_longest_line(scene, origins):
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


def reference_rule8(ctx: RuleContext) -> tuple[float, tuple, tuple]:
    """What rule 8 measured before: every origin, every direction, each route on its own."""
    scene = ReferenceScene(ctx.layout, map_bounds(ctx))
    worst = None
    for route in ctx.main_routes.values():
        found = reference_longest_line(scene, sample_points(route, 2.0))
        if worst is None or found[0] > worst[0]:
            worst = found
    return worst


def measured(layout: Layout):
    """(new rule result, reference line) for a layout whose routes can be walked, else None."""
    ctx = RuleContext(layout)
    result = load_rules()[8](ctx)
    if result.value is None:
        return None
    return result, reference_rule8(ctx)


# --- same results as before ------------------------------------------------------------------


def assert_same(layout: Layout):
    got = measured(layout)
    assert got is not None
    result, (length, start, end) = got
    assert result.value == round(length, 1)
    assert np.allclose(result.location, [start, end], atol=1e-9, rtol=0)
    assert all(type(v) is float for point in result.location for v in point)


@pytest.mark.parametrize("name", SAMPLES)
def test_rule8_on_the_samples_matches_the_first_algorithm(name):
    assert_same(sample(name))


@pytest.mark.parametrize("seed", range(20))
def test_rule8_on_random_maps_matches_the_first_algorithm(seed):
    n = [15, 40, 70][seed % 3]
    assert_same(random_map(n, seed, covers=seed % 5))


@pytest.mark.parametrize("n_walls", [100, MAX_WALLS])
def test_rule8_on_busy_maps_matches_the_first_algorithm(n_walls):
    assert_same(random_map(n_walls, 2, covers=4))


def test_random_maps_are_mostly_measurable():
    ok = [measured(random_map(40, s, covers=3)) is not None for s in range(10)]
    assert sum(ok) >= 8


@pytest.mark.parametrize("seed", range(6))
def test_rule8_random_lines_are_clear_per_the_exact_sight_code(seed):
    layout = random_map(50, seed, covers=4)
    result = load_rules()[8](RuleContext(layout))
    assert result.value is not None
    start, end = result.location
    along = np.subtract(end, start) / np.hypot(*np.subtract(end, start))
    assert Sight.exact(layout).visible(start, tuple(np.add(end, -0.05 * along)))


@pytest.mark.parametrize("seed", range(5))
def test_scene_corners_and_lines_match_the_first_algorithm(seed):
    layout = random_map(60, seed, covers=4)
    bounds = (0.0, 0.0, *SIZE)
    new, old = Scene(layout, bounds), ReferenceScene(layout, bounds)
    assert np.array_equal(new.points, [c[0] for c in old.corners])
    assert np.array_equal(np.nan_to_num(new.radii, nan=-1), _padded(old.corners))
    rng = np.random.default_rng(seed)
    origins = rng.uniform((0, 0), SIZE, size=(8, 2))
    got, ref = longest_line(new, origins), reference_longest_line(old, origins)
    assert got[0] == ref[0] and got[1] == ref[1] and np.allclose(got[2], ref[2], atol=1e-9)


def _padded(corners):
    return [[*radii, *([-1.0] * (2 - len(radii)))] for _, radii in corners]


def test_identical_walks_are_the_same_answer_and_the_first_route_wins_the_tie():
    layout = random_map(30, 3)
    layout.markers.spawn_b = layout.markers.spawn_a
    assert_same(layout)
    assert "spawn B" not in load_rules()[8](RuleContext(layout)).explanation


@pytest.mark.parametrize("nudge, first_wins", [(0.0, True), (1e-11, True), (1e-6, False)])
def test_rule8_a_mirrored_line_longer_only_by_float_noise_does_not_win(nudge, first_wins):
    scene = Scene(random_map(0, 0), (0.0, 0.0, *SIZE))
    first, mirrored = (20.0, 30.0), (60.0 + nudge, 30.0)
    length, start, _ = longest_line(scene, np.array([first, mirrored]))
    assert start == (first if first_wins else mirrored)
    assert length == longest_line(scene, np.array([start]))[0]


def test_rule8_on_the_mirrored_planted_map_reports_the_line_from_spawn_a():
    layout = Layout.model_validate_json((FIXTURES / "planted-no-cover-a.layout.json").read_text())
    result = load_rules()[8](RuleContext(layout))
    assert result.value == 56.6 and "spawn A" in result.explanation
    assert np.allclose(result.location, [(10.25, 27.75), (59.8, 0.3457)], atol=1e-4)


# --- speed -----------------------------------------------------------------------------------


@pytest.mark.parametrize("n_walls, limit", [(100, 8), (MAX_WALLS, 14)])
def test_rule8_is_fast_on_a_busy_map(n_walls, limit):
    layout = random_map(n_walls, 1)
    rule = load_rules()[8]
    ctx = RuleContext(layout)
    rule(ctx)  # the grid and routes are shared with the other rules: not part of the timing
    seconds, result = best_cpu_seconds(rule, lambda: ctx, runs=5)
    print(f"\nrule 8 on {n_walls} walls: {seconds * 1000:.0f} ms (longest line {result.value} m)")
    assert result.value is not None
    # idle, a fixed Python workload run just now: the long line about 2x (100 walls) and 4x
    # (150 walls), the duel check about 2.5x and 4.5x more
    assert seconds < limit * reference_seconds()
