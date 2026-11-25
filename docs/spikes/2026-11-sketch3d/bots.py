# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - bot playtest. Pure code, no model calls.

Game mode (fixed for the spike): 5v5, both teams spawn, objective X. A team wins by holding X
(alive member within 4 m, no enemy within 4 m) for 8 s in total, or by eliminating the other team.
90 s limit, then draw. Roles: rusher, support, flanker, anchor (holds an angle near X). Each round each
team picks a plan (default / rush / split). Fights: who sees first, reaction time, holding vs moving,
distance and low cover change the odds.
"""
from __future__ import annotations

import heapq
import json
import math
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

CELL = 0.5
DT = 0.25
SPEED = 5.0
HP = 3
ROLES = {
    "default": ["rush", "rush", "support", "flank", "anchor"],
    "rush": ["rush", "rush", "rush", "support", "flank"],
    "split": ["rush", "support", "flank", "flank", "anchor"],
}
LANE_OF = {"rush": 0, "support": 1, "flank": 2, "anchor": "hold"}
N8 = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0), (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]


# ------------------------------------------------------------------ map ----
class Map:
    def __init__(self, layout: dict, aspect: float):
        self.L = layout
        self.w_m = float(layout["map_width_m"]) or 60.0
        self.h_m = self.w_m * aspect
        self.cols, self.rows = round(self.w_m / CELL) | 1, round(self.h_m / CELL) | 1  # odd: a centre cell exists
        hull = self._hull()
        self.move = self._raster(0.2 + 0.35, solid_low=True) | ~hull   # True = can't stand there
        self.sight = self._raster(0.25, solid_low=False) | ~hull      # True = blocks sight (walls + full blocks)
        self.cover = self._cover()                                     # True = next to low cover
        mk = {m["kind"]: m for m in layout["markers"]}
        self.spawn = {"A": self.cell(mk["spawn_a"]), "B": self.cell(mk["spawn_b"])}
        self.x = self.cell(mk["objective"])
        for c in (*self.spawn.values(), self.x):
            self._clear(c, 3)
        self._los_cache: dict = {}
        self._prepare()

    # geometry helpers
    def cell(self, m) -> tuple[int, int]:
        return (round(m["y"] / 1000 * (self.rows - 1)), round(m["x"] / 1000 * (self.cols - 1)))

    def _px(self, x, y, s):
        return x / 1000 * ((self.cols - 1) * s) + s / 2, y / 1000 * ((self.rows - 1) * s) + s / 2

    # exact, mirror-symmetric rasterisation: test every cell centre against the geometry (in metres)
    def _centres(self):
        r, c = np.mgrid[0:self.rows, 0:self.cols]
        return c / (self.cols - 1) * self.w_m, r / (self.rows - 1) * self.h_m

    def _m(self, x, y):
        return x / 1000 * self.w_m, y / 1000 * self.h_m

    @staticmethod
    def _seg_dist(px, py, ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        t = np.clip(((px - ax) * dx + (py - ay) * dy) / L, 0, 1) if L else 0
        return np.hypot(px - (ax + t * dx), py - (ay + t * dy))

    @staticmethod
    def _inside(px, py, poly):
        inside = np.zeros(px.shape, bool)
        n = len(poly)
        for i in range(n):
            (xi, yi), (xj, yj) = poly[i], poly[i - 1]
            if yi == yj:
                continue
            cond = (yi > py) != (yj > py)
            xs = (xj - xi) * (py - yi) / (yj - yi) + xi
            inside ^= cond & (px < xs)
        return inside

    def _raster(self, half_m: float, solid_low: bool) -> np.ndarray:
        X, Y = self._centres()
        out = np.zeros(X.shape, bool)
        for w in self.L["walls"]:
            out |= self._seg_dist(X, Y, *self._m(w["x1"], w["y1"]), *self._m(w["x2"], w["y2"])) <= half_m
        for b in self.L["blocks"]:
            if b["height"] == "low" and not solid_low:
                continue
            poly = [self._m(x, y) for x, y in b["points"]]
            out |= self._inside(X, Y, poly)
            for i in range(len(poly)):
                out |= self._seg_dist(X, Y, *poly[i - 1], *poly[i]) <= (half_m if solid_low else 0.05)
        return out

    def _cover(self) -> np.ndarray:
        X, Y = self._centres()
        out = np.zeros(X.shape, bool)
        for b in self.L["blocks"]:
            if b["height"] == "low":
                poly = [self._m(x, y) for x, y in b["points"]]
                out |= self._inside(X, Y, poly)
                for i in range(len(poly)):
                    out |= self._seg_dist(X, Y, *poly[i - 1], *poly[i]) <= 1.2
        return out

    def _hull(self) -> np.ndarray:
        """Seal the map: everything outside the convex hull of the walls is out of bounds (outline gaps don't leak)."""
        pts = sorted({self._m(w[k1], w[k2]) for w in self.L["walls"] for k1, k2 in (("x1", "y1"), ("x2", "y2"))})

        def cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

        lower, upper = [], []
        for q in pts:
            while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
                lower.pop()
            lower.append(q)
        for q in reversed(pts):
            while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
                upper.pop()
            upper.append(q)
        hull = lower[:-1] + upper[:-1]
        X, Y = self._centres()
        out = self._inside(X, Y, hull)
        for i in range(len(hull)):
            out |= self._seg_dist(X, Y, *hull[i - 1], *hull[i]) <= 0.5
        return out

    def _clear(self, c, r):
        y, x = c
        self.move[max(0, y - r): y + r + 1, max(0, x - r): x + r + 1] = False

    def free(self, c) -> bool:
        return 0 <= c[0] < self.rows and 0 <= c[1] < self.cols and not self.move[c]

    def los(self, a, b) -> bool:
        key = (a, b) if a <= b else (b, a)
        hit = self._los_cache.get(key)
        if hit is None:
            n = 2 * max(abs(a[0] - b[0]), abs(a[1] - b[1])) + 1
            ys, xs = np.linspace(a[0], b[0], n), np.linspace(a[1], b[1], n)
            blocked = False
            for e in (-1e-6, 1e-6):
                rr = np.clip(np.floor(ys + 0.5 + e).astype(int), 0, self.rows - 1)
                cc = np.clip(np.floor(xs + 0.5 + e).astype(int), 0, self.cols - 1)
                blocked |= bool(self.sight[rr, cc].any())
            hit = not blocked
            self._los_cache[key] = hit
        return hit

    # path planning
    def field(self, goal, cost: np.ndarray) -> np.ndarray:
        dist = np.full((self.rows, self.cols), np.inf)
        dist[goal] = 0
        pq = [(0.0, goal)]
        while pq:
            d, (y, x) = heapq.heappop(pq)
            if d > dist[y, x]:
                continue
            for dy, dx, c in N8:
                ny, nx = y + dy, x + dx
                if 0 <= ny < self.rows and 0 <= nx < self.cols and not self.move[ny, nx]:
                    if dy and dx and (self.move[y, nx] or self.move[ny, x]):
                        continue
                    nd = d + c * cost[ny, nx]
                    if nd < dist[ny, nx]:
                        dist[ny, nx] = nd
                        heapq.heappush(pq, (nd, (ny, nx)))
        return dist

    def descend(self, field: np.ndarray, start) -> list:
        path, c = [start], start
        for _ in range(self.rows * self.cols):
            if field[c] == 0:
                break
            best = min(((c[0] + dy, c[1] + dx) for dy, dx, _ in N8
                        if 0 <= c[0] + dy < self.rows and 0 <= c[1] + dx < self.cols), key=lambda n: field[n])
            if field[best] >= field[c]:
                break
            path.append(best)
            c = best
        return path

    def _openness(self) -> np.ndarray:
        """Share of a symmetric probe pattern each cell can see (vectorised over all cells)."""
        R, C = self.rows - 1, self.cols - 1
        base = [(round(R * fy), round(C * fx)) for fy in (0.15, 0.35) for fx in (0.08, 0.2, 0.32, 0.44)]
        probes = {(y, x) for y, x in base for y, x in ((y, x), (y, C - x), (R - y, x), (R - y, C - x))}
        probes = [p for p in probes if not self.sight[p]]
        rr, cc = np.mgrid[0:self.rows, 0:self.cols]
        vis = np.zeros((self.rows, self.cols))
        n = 2 * max(self.rows, self.cols) + 1
        t = np.linspace(0, 1, n)[:, None, None]
        for py, px in probes:
            ys = py + (rr[None] - py) * t
            xs = px + (cc[None] - px) * t
            blocked = np.zeros((self.rows, self.cols), bool)
            for e in (-1e-6, 1e-6):
                yi = np.clip(np.floor(ys + 0.5 + e).astype(np.int32), 0, R)
                xi = np.clip(np.floor(xs + 0.5 + e).astype(np.int32), 0, C)
                blocked |= self.sight[yi, xi].any(axis=0)
            vis += ~blocked
        return vis / max(1, len(probes))

    def _prepare(self):
        self.open = self._openness()
        base = np.ones((self.rows, self.cols))
        careful = base + 2.0 * self.open
        f0 = self.field(self.x, base)
        f1 = self.field(self.x, careful)
        self.lanes = {}
        self.static_path_m = {}
        for team in "AB":
            p0 = self.descend(f0, self.spawn[team])
            p1 = self.descend(f1, self.spawn[team])
            near0 = np.zeros_like(self.move)
            for y, x in p0:
                near0[max(0, y - 8): y + 9, max(0, x - 8): x + 9] = True
            flank_cost = base + 4.0 * near0 + 1.0 * self.open
            p2 = self.descend(self.field(self.x, flank_cost), self.spawn[team])
            hold = self._hold_spot(team, p0)
            ph = self.descend(self.field(hold, careful), self.spawn[team])
            ph_to_x = self.descend(f1, hold)
            self.lanes[team] = {0: p0, 1: p1, 2: p2, "hold": ph, "hold_to_x": ph_to_x}
            self.static_path_m[team] = round(f0[self.spawn[team]] * CELL, 1)

    def _hold_spot(self, team, own_lane):
        enemy = "B" if team == "A" else "A"
        enemy_lane = self.descend(self.field(self.x, np.ones((self.rows, self.cols))), self.spawn[enemy])
        rng = np.random.default_rng(1)
        sy, sx = self.spawn[team]
        ey, ex = self.spawn[enemy]
        xy, xx = self.x
        cand = []
        for y, x in np.argwhere(~self.move):
            dx = math.hypot(y - xy, x - xx) * CELL
            if 5 <= dx <= 15 and math.hypot(y - sy, x - sx) < math.hypot(y - ey, x - ex):
                cand.append((int(y), int(x)))
        if not cand:
            return own_lane[len(own_lane) * 2 // 3]
        cand = cand[::max(1, len(cand) // 400)]  # deterministic thinning, no random sampling
        sample = enemy_lane[:: max(1, len(enemy_lane) // 25)]

        def score(c):
            view = sum(self.los(c, p) for p in sample if math.dist(c, p) * CELL < 45)
            return view + 3 * self.cover[c] - 4 * self.open[c]

        return max(cand, key=score)


# ---------------------------------------------------------------- round ----
class Bot:
    __slots__ = ("id", "team", "role", "path", "i", "hp", "seen", "react", "moving", "phase")

    def __init__(self, i, team, role, path):
        self.id, self.team, self.role, self.path = i, team, role, path
        self.i, self.hp, self.seen, self.react, self.moving, self.phase = 0, HP, {}, {}, True, "go"

    @property
    def pos(self):
        return self.path[min(self.i, len(self.path) - 1)]


def hit_chance(m: Map, shooter: Bot, target: Bot, d_m: float) -> float:
    p = max(0.12, 0.7 - d_m / 70)
    if m.cover[target.pos]:
        p *= 0.55
    if shooter.moving:
        p *= 0.6
    if target.moving:
        p *= 0.85
    return p


def play_round(m: Map, seed: int, record: bool = False) -> dict:
    rng = random.Random(seed)
    bots, plans = [], {}
    for team in "AB":
        plans[team] = rng.choice(list(ROLES))
        for role in ROLES[plans[team]]:
            lane = m.lanes[team][LANE_OF[role]]
            bots.append(Bot(len(bots), team, role, list(lane)))
            bots[-1].i = rng.randint(0, 3)  # small spawn spread
    kills, frames, hold, t = [], [], {"A": 0.0, "B": 0.0}, 0.0
    first_contact = None
    step_cells = SPEED * DT / CELL
    winner, how = None, "timeout"
    while t < 90:
        alive = [b for b in bots if b.hp > 0]
        # --- perception and shooting (simultaneous) ---
        dmg = []
        engaged = set()
        for b in alive:
            enemies = [e for e in alive if e.team != b.team]
            vis = []
            for e in enemies:
                d = math.dist(b.pos, e.pos) * CELL
                if d < 50 and m.los(b.pos, e.pos):
                    vis.append((d, e))
            if not vis:
                b.seen.clear()
                continue
            engaged.add(b.id)
            if first_contact is None:
                first_contact = t
            d, e = min(vis, key=lambda v: v[0])
            if e.id not in b.react:
                b.react[e.id] = max(0.1, rng.gauss(0.35, 0.1)) + (0.25 if b.moving else 0.0)
            b.seen[e.id] = b.seen.get(e.id, 0.0) + DT
            if b.seen[e.id] >= b.react[e.id] and rng.random() < hit_chance(m, b, e, d):
                dmg.append(e)
        for e in dmg:
            e.hp -= 1
        for e in {e.id: e for e in dmg}.values():
            if e.hp <= 0:
                kills.append({"t": t, "victim": e.team, "pos": e.pos, "role": e.role})
        # --- movement ---
        alive = [b for b in bots if b.hp > 0]
        contested = any(math.dist(b.pos, m.x) * CELL < 6 for b in alive)
        for b in alive:
            if b.id in engaged:
                b.moving = False
                continue
            if b.role == "anchor" and b.phase == "go" and b.i >= len(b.path) - 1:
                b.phase = "hold"
            if b.phase == "hold":
                mates = sum(1 for o in alive if o.team == b.team)
                if t > 45 or mates <= 2 or (contested and t > 20):
                    b.path, b.i, b.phase = list(m.lanes[b.team]["hold_to_x"]), 0, "push"
                else:
                    b.moving = False
                    continue
            before = b.i
            b.i = min(len(b.path) - 1, b.i + max(1, round(step_cells * rng.uniform(0.85, 1.15))))
            b.moving = b.i != before
        if record:
            frames.append([(b.team, b.pos, b.hp > 0, b.role) for b in bots])
        # --- objective / elimination ---
        alive_team = {k: [b for b in bots if b.hp > 0 and b.team == k] for k in "AB"}
        if not alive_team["A"] or not alive_team["B"]:
            winner = "A" if alive_team["A"] else ("B" if alive_team["B"] else None)
            how = "elimination"
            break
        near = {k: any(math.dist(b.pos, m.x) * CELL < 4 for b in alive_team[k]) for k in "AB"}
        for k, o in (("A", "B"), ("B", "A")):
            if near[k] and not near[o]:
                hold[k] += DT
        if hold["A"] >= 8 or hold["B"] >= 8:
            winner, how = ("A" if hold["A"] >= 8 else "B"), "capture"
            break
        t += DT
    out = {"winner": winner, "how": how, "t": round(t, 2), "first_contact": first_contact, "kills": kills, "plans": plans}
    if record:
        out["frames"] = frames
    return out


# --------------------------------------------------------------- batch -----
_M: Map | None = None


def _init(layout, aspect):
    global _M
    _M = Map(layout, aspect)


def _play(seed):
    return play_round(_M, seed)


def wilson(k, n, z=1.96):
    if n == 0:
        return (0, 0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (round(100 * (c - h), 1), round(100 * (c + h), 1))


def run(name: str, layout: dict, aspect: float, n: int = 400, seed: int = 0) -> dict:
    t0 = time.time()
    m = Map(layout, aspect)
    with Pool(8, initializer=_init, initargs=(layout, aspect)) as pool:
        rounds = pool.map(_play, range(seed, seed + n), chunksize=10)
    a = sum(r["winner"] == "A" for r in rounds)
    b = sum(r["winner"] == "B" for r in rounds)
    kills = [k for r in rounds for k in r["kills"]]
    near_x = sum(math.dist(k["pos"], m.x) * CELL < 8 for k in kills) / max(1, len(kills))
    heat = np.zeros((m.rows, m.cols))
    for k in kills:
        heat[k["pos"]] += 1
    res = {
        "name": name,
        "static_A_m": m.static_path_m["A"], "static_B_m": m.static_path_m["B"],
        "static_imbalance_pct": round(abs(m.static_path_m["A"] - m.static_path_m["B"]) / max(m.static_path_m.values()) * 100, 1),
        "A_win_pct": round(100 * a / max(1, a + b), 1), "ci95": wilson(a, a + b),
        "draws_pct": round(100 * (n - a - b) / n, 1),
        "capture_pct": round(100 * sum(r["how"] == "capture" for r in rounds) / n, 1),
        "avg_round_s": round(sum(r["t"] for r in rounds) / n, 1),
        "first_contact_s": round(np.mean([r["first_contact"] for r in rounds if r["first_contact"] is not None]), 1),
        "kills_near_X_pct": round(100 * near_x, 1),
        "secs": round(time.time() - t0, 1),
    }
    return res | {"_heat": heat, "_map": m}


# ------------------------------------------------------------- visuals -----
def draw_base(m: Map, s: int = 6) -> Image.Image:
    im = Image.new("RGB", (m.cols * s // 2, m.rows * s // 2), (245, 243, 238))
    arr = np.asarray(im).copy()
    small = lambda g: np.asarray(Image.fromarray(g.astype(np.uint8) * 255).resize(im.size, Image.Resampling.NEAREST)) > 0
    arr[small(m.cover)] = (214, 200, 170)
    arr[small(m.sight & ~m.move | m.sight)] = (60, 60, 70)
    arr[small(m.move & ~m.sight)] = (150, 120, 90)
    return Image.fromarray(arr)


def heat_png(res: dict, path: Path):
    m, heat = res["_map"], res["_heat"]
    base = draw_base(m)
    h = Image.fromarray((255 * heat / max(1, heat.max())).astype(np.uint8)).resize(base.size, Image.Resampling.BILINEAR)
    h = np.asarray(h.filter(ImageFilter.GaussianBlur(6)), dtype=np.float32)
    h = h / max(1, h.max())
    arr = np.asarray(base, dtype=np.float32)
    red = np.stack([np.full_like(h, 230), 40 + 0 * h, 40 + 0 * h], -1)
    a = (h ** 0.6)[..., None] * 0.75
    out = Image.fromarray((arr * (1 - a) + red * a).astype(np.uint8))
    d = ImageDraw.Draw(out)
    sc = base.size[0] / m.cols
    for lbl, c, col in (("A", m.spawn["A"], (40, 90, 255)), ("B", m.spawn["B"], (230, 30, 30)), ("X", m.x, (200, 150, 0))):
        y, x = c[0] * sc, c[1] * sc
        d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=col, width=3)
        d.text((x + 11, y - 8), lbl, fill=col)
    for team, col in (("A", (40, 90, 255)), ("B", (230, 30, 30))):
        for lane, dash in ((0, 1), (1, 2), (2, 3), ("hold", 4)):
            pts = [(x * sc, y * sc) for y, x in m.lanes[team][lane][::dash]]
            if len(pts) > 1:
                d.line(pts, fill=col + (0,), width=1)
    out.save(path)


def replay_gif(m: Map, seed: int, path: Path):
    r = play_round(m, seed, record=True)
    base = draw_base(m)
    sc = base.size[0] / m.cols
    frames = []
    for fr in r["frames"]:
        im = base.copy()
        d = ImageDraw.Draw(im)
        y, x = m.x[0] * sc, m.x[1] * sc
        d.ellipse([x - 4 / CELL * sc, y - 4 / CELL * sc, x + 4 / CELL * sc, y + 4 / CELL * sc], outline=(200, 150, 0), width=2)
        for team, (cy, cx), alive, role in fr:
            col = (40, 90, 255) if team == "A" else (230, 30, 30)
            px, py = cx * sc, cy * sc
            if alive:
                d.ellipse([px - 5, py - 5, px + 5, py + 5], fill=col)
                d.text((px + 6, py - 6), role[0].upper(), fill=col)
            else:
                d.line([px - 4, py - 4, px + 4, py + 4], fill=col, width=2)
                d.line([px - 4, py + 4, px + 4, py - 4], fill=col, width=2)
        frames.append(im)
    frames += [frames[-1]] * 8
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=int(DT * 1000 / 1.5), loop=0)
    return r


# ------------------------------------------------------------ test maps ----
def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def walls_of(*segs):
    return [{"x1": a, "y1": b, "x2": c, "y2": d} for a, b, c, d in segs]


def mirror(layout_half: dict) -> dict:
    walls = list(layout_half["walls"]) + [{"x1": 1000 - w["x1"], "y1": w["y1"], "x2": 1000 - w["x2"], "y2": w["y2"]} for w in layout_half["walls"]]
    blocks = list(layout_half["blocks"]) + [{"points": [[1000 - x, y] for x, y in b["points"]], "height": b["height"]} for b in layout_half["blocks"]]
    return {"walls": walls, "blocks": blocks, "markers": [], "map_width_m": 70}


def test_map(x_pos=500, a_side_cover=True) -> dict:
    outline = walls_of((40, 60, 960, 60), (960, 60, 960, 940), (960, 940, 40, 940), (40, 940, 40, 60))
    left = {
        "walls": walls_of((300, 150, 300, 400), (300, 600, 300, 850), (180, 300, 300, 300), (180, 700, 300, 700)),
        "blocks": [{"points": rect(380, 230, 420, 300), "height": "low"}, {"points": rect(370, 640, 410, 700), "height": "low"},
                   {"points": rect(400, 820, 440, 870), "height": "low"}],
    }
    half = mirror(left)
    if not a_side_cover:  # same paths, but A's half loses its cover and side walls
        half["walls"] = [w for w in half["walls"] if not (w["x1"] < 500 and w["x2"] < 500 and w["y1"] in (300, 700))]
        half["blocks"] = [b for b in half["blocks"] if b["points"][0][0] > 500]
    half["walls"] += outline
    half["blocks"].append({"points": rect(465, 330, 535, 640), "height": "full"})
    half["markers"] = [
        {"kind": "spawn_a", "text": "A", "x": 100, "y": 500, "r": 20},
        {"kind": "spawn_b", "text": "B", "x": 900, "y": 500, "r": 20},
        {"kind": "objective", "text": "X", "x": x_pos, "y": 760, "r": 15},
    ]
    return half


def swap(layout: dict) -> dict:
    lay = json.loads(json.dumps(layout))
    for m in lay["markers"]:
        m["kind"] = {"spawn_a": "spawn_b", "spawn_b": "spawn_a"}.get(m["kind"], m["kind"])
    return lay


def with_x(layout: dict, x: float, y: float | None = None) -> dict:
    lay = json.loads(json.dumps(layout))
    for m in lay["markers"]:
        if m["kind"] == "objective":
            m["x"] = x
            if y is not None:
                m["y"] = y
    return lay


# ---------------------------------------------------------------- main -----
def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    out = Path(__file__).parent / "out" / "bots"
    out.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).parent
    tua = json.loads((root / "out/tua-opus/layout.json").read_text())
    dig = json.loads((root / "out/map-opus/layout.json").read_text())
    exps = [
        ("1 mirrored", test_map(), 0.6),
        ("1 mirrored, A/B swapped", swap(test_map()), 0.6),
        ("2 X shifted +50 toward B", test_map(550), 0.6),
        ("2 X shifted +100", test_map(600), 0.6),
        ("2 X shifted +150", test_map(650), 0.6),
        ("3 equal paths, A side has no cover", test_map(a_side_cover=False), 0.6),
        ("3 same, A/B swapped", swap(test_map(a_side_cover=False)), 0.6),
        ("your digital sketch", dig, 384 / 683),
        ("your paper sketch (tua)", tua, 1125 / 1500),
        ("tua, A/B swapped", swap(tua), 1125 / 1500),
    ]
    rows = []
    for name, lay, asp in exps:
        r = run(name, lay, asp, n)
        rows.append(r)
        print(f"{name:38s} static A {r['static_A_m']:5} m / B {r['static_B_m']:5} m ({r['static_imbalance_pct']:4}%) | "
              f"A wins {r['A_win_pct']:5}% CI {r['ci95']} draws {r['draws_pct']}% | capture {r['capture_pct']}% "
              f"| round {r['avg_round_s']}s contact {r['first_contact_s']}s | kills near X {r['kills_near_X_pct']}% | {r['secs']}s", flush=True)
        slug = name.split(" ")[0] + "_" + "".join(ch for ch in name if ch.isalnum())[:24]
        heat_png(r, out / f"heat_{slug}.png")
    replay_gif(rows[8]["_map"], 7, out / "replay_tua.gif")
    replay_gif(rows[0]["_map"], 7, out / "replay_mirrored.gif")
    (out / "results.json").write_text(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows], indent=1))
    print(f"[out] {out}")


if __name__ == "__main__":
    main()
