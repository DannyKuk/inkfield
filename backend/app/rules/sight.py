"""Exact line of sight against the layout's geometry: walls and full covers block, low cover not."""

from functools import cached_property
from itertools import combinations

import numpy as np

from app.layout import Layout
from app.rules.grid import EDGE_TOLERANCE_M, WALL_THICKNESS_M, Grid, point_in_polygon

Point = tuple[float, float]

# a point touching a wall or full cover sees as one this far off it; a tinier step would leave
# grazing lines a hair clear, back in float noise
STAND_OFF_M = 1e-3


class StandOff:
    """Moves a point that touches a wall's face or a full cover's edge straight off it."""

    def __init__(self, walls: list[tuple[Point, Point]], full_covers: list[list[Point]], radius):
        segs = [(a, b, radius, (0.0, 0.0)) for a, b in walls]
        for poly in full_covers:
            # shoelace sign: which side of each edge is outside
            turn = sum(
                x0 * y1 - x1 * y0
                for (x0, y0), (x1, y1) in zip(poly[-1:] + poly[:-1], poly, strict=True)
            )
            for i, a in enumerate(poly):
                b = poly[i - 1]
                dx, dy = b[0] - a[0], b[1] - a[1]
                length = np.hypot(dx, dy)
                out = (0.0, 0.0) if length == 0 else (-dy / length, dx / length)
                segs.append((a, b, 0.0, tuple(np.copysign(1.0, turn) * v for v in out)))
        ends = np.array([(*a, *b) for a, b, *_ in segs], dtype=np.float64).reshape(-1, 4)
        self._c, self._d = ends[:, :2], ends[:, 2:]
        self._r = np.array([s[2] for s in segs], dtype=np.float64)
        self._out = np.array([s[3] for s in segs], dtype=np.float64).reshape(-1, 2)
        reach = (self._r + EDGE_TOLERANCE_M)[:, None]
        self._lo = np.minimum(self._c, self._d) - reach
        self._hi = np.maximum(self._c, self._d) + reach
        self._covers = full_covers
        self._cache: dict[Point, Point] = {}
        self._last: tuple[bytes, np.ndarray] = (b"", np.zeros((0, 2)))  # callers repeat targets

    def point(self, p: Point) -> Point:
        key = (p[0], p[1])
        if key not in self._cache:
            x, y = key
            lo, hi = self._lo, self._hi
            near = (lo[:, 0] <= x) & (x <= hi[:, 0]) & (lo[:, 1] <= y) & (y <= hi[:, 1])
            q = self.points(np.array([key]))[0] if near.any() else np.array(key)
            self._cache[key] = key if (q == key).all() else (float(q[0]), float(q[1]))
        return self._cache[key]

    def points(self, pts: np.ndarray) -> np.ndarray:
        """(n, 2): each point within 1e-9 m of a blocker's surface, outside or in, moved
        `STAND_OFF_M` along the sum of the touched surfaces' outward directions. Where that way
        is blocked (two blockers pressed together), along the one sum of fewer of them that is
        clear; a point with no way out, or two (a seam, a slit), stays."""
        pts = np.array(pts, dtype=np.float64).reshape(-1, 2)
        blob = pts.tobytes()
        if blob != self._last[0]:
            self._last = (blob, self._moved(pts))
        return self._last[1].copy()

    def _moved(self, pts: np.ndarray) -> np.ndarray:
        i, k = self._near(pts)
        gap, nx, ny = self._gap(pts[i], k)
        touch = np.abs(gap) <= EDGE_TOLERANCE_M
        if not touch.any():
            return pts
        i, nx, ny = i[touch], nx[touch], ny[touch]
        move = np.unique(i)
        way = np.stack([np.bincount(i, nx, len(pts)), np.bincount(i, ny, len(pts))], axis=1)[move]
        length = np.hypot(*way.T)
        moved = pts[move] + STAND_OFF_M * way / np.where(length > 1e-6, length, 1.0)[:, None]
        clear = (length > 1e-6) & self._clear(pts[move], moved)
        normals = np.stack([nx, ny], axis=1)
        for j in np.flatnonzero(~clear):
            out = self._way_out(pts[move[j]], normals[i == move[j]])
            if out is not None:
                moved[j], clear[j] = out, True
        pts[move[clear]] = moved[clear]
        return pts

    def _way_out(self, p: np.ndarray, normals: np.ndarray) -> np.ndarray | None:
        """The step along the one clear sum of the most touched surfaces' directions short of all;
        None when none is clear or two different ones are (pinched between two open sides)."""
        if len(normals) > 6:
            return None
        for size in range(len(normals) - 1, 0, -1):
            found: list[np.ndarray] = []
            for pick in combinations(range(len(normals)), size):
                way = normals[list(pick)].sum(axis=0)
                length = float(np.hypot(*way))
                if length <= 1e-6 or any(np.abs(way / length - f).max() < 1e-9 for f in found):
                    continue
                if self._clear(p[None], (p + STAND_OFF_M * way / length)[None])[0]:
                    found.append(way / length)
            if found:
                return p + STAND_OFF_M * found[0] if len(found) == 1 else None
        return None

    def _near(self, pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(point, blocker) index pairs whose point lies in the blocker's box grown by its reach."""
        order = np.argsort(pts[:, 0], kind="stable")
        xs = pts[order, 0]
        first = np.searchsorted(xs, self._lo[:, 0], "left")
        count = np.maximum(np.searchsorted(xs, self._hi[:, 0], "right") - first, 0)
        k = np.repeat(np.arange(len(count)), count)
        at = np.arange(count.sum()) + np.repeat(first - np.cumsum(count) + count, count)
        i = order[at]
        keep = (pts[i, 1] >= self._lo[k, 1]) & (pts[i, 1] <= self._hi[k, 1])
        return i[keep], k[keep]

    def _gap(self, pts: np.ndarray, k: np.ndarray):
        """Distance from each point to its blocker's surface (negative inside a wall), and the
        outward direction there."""
        c, d = self._c[k], self._d[k]
        dx, dy = d[:, 0] - c[:, 0], d[:, 1] - c[:, 1]
        length2 = dx * dx + dy * dy
        safe = np.where(length2 == 0, 1.0, length2)
        t = (pts[:, 0] - c[:, 0]) * dx + (pts[:, 1] - c[:, 1]) * dy
        t = np.where(length2 == 0, 0.0, np.clip(t / safe, 0, 1))
        ex, ey = pts[:, 0] - (c[:, 0] + t * dx), pts[:, 1] - (c[:, 1] + t * dy)
        dist = np.hypot(ex, ey)
        wall, safe = self._r[k] > 0, np.where(dist == 0, 1.0, dist)
        nx = np.where(wall, ex / safe, self._out[k, 0])
        ny = np.where(wall, ey / safe, self._out[k, 1])
        return dist - self._r[k], nx, ny

    def _clear(self, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
        """Does each step, from just past its start, keep clear of every blocker all the way?"""
        sx, sy = (starts + 1e-3 * (ends - starts)).T  # 1e-6 m out: past the surface it touches
        ex, ey = ends.T
        lo, hi = np.minimum(starts, ends).min(axis=0), np.maximum(starts, ends).max(axis=0)
        near = (self._hi[:, 0] >= lo[0]) & (self._lo[:, 0] <= hi[0])
        near &= (self._hi[:, 1] >= lo[1]) & (self._lo[:, 1] <= hi[1])
        bad = np.zeros(len(ends), bool)
        for k in np.flatnonzero(near):
            c, d = (float(v) for v in self._c[k]), (float(v) for v in self._d[k])
            bad |= _sight_hits((sx, sy), ex, ey, tuple(c), tuple(d), float(self._r[k]))  # type: ignore[arg-type]
        for poly in self._covers:
            bad |= point_in_polygon(ex, ey, poly)
        return ~bad


class Sight:
    """The sight blockers of one layout. Build it with `Sight.from_layout`."""

    def __init__(
        self,
        walls: list[tuple[Point, Point]],
        full_covers: list[list[Point]],
        wall_radius: float = WALL_THICKNESS_M / 2,
        grid: Grid | None = None,
    ):
        self.full_covers = full_covers
        self.grid = grid  # when set, points in blocked cells are snapped
        # every blocking segment with its radius: walls are thick, cover borders are lines
        self._segments = [(a, b, wall_radius) for a, b in walls]
        for poly in full_covers:
            self._segments += [(a, poly[i - 1], 0.0) for i, a in enumerate(poly)]
        self.stand_off = StandOff(walls, full_covers, wall_radius)

    @classmethod
    def from_layout(cls, layout: Layout, grid: Grid | None = None) -> Sight:
        """Sight with markers snapped like the walking code does (builds the grid if not given)."""
        return cls._build(layout, grid or Grid.from_layout(layout))

    @classmethod
    def exact(cls, layout: Layout) -> Sight:
        """Sight on the raw points, no snapping."""
        return cls._build(layout, None)

    @classmethod
    def _build(cls, layout: Layout, grid: Grid | None) -> Sight:
        return cls(
            [(w.a, w.b) for w in layout.walls],
            [c.points for c in layout.covers if c.height == "full"],
            grid=grid,
        )

    def _stand(self, point: Point) -> Point | None:
        point = point if self.grid is None else self.grid.standing_point(point)
        return None if point is None else self.stand_off.point(point)

    def visible(self, a: Point, b: Point) -> bool:
        """Can a and b see each other?"""
        a, b = self._stand(a), self._stand(b)
        if a is None or b is None:
            return False
        return bool(self._visible_from(a, np.array([b]))[0])

    def visible_from(self, origin: Point, targets: np.ndarray) -> np.ndarray:
        """(n,) bool: which of the (n, 2) target points the origin can see. Origin and targets are
        snapped and stood off blockers exactly like `visible` does."""
        targets = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        origin = self._stand(origin)
        if origin is None:
            return np.zeros(len(targets), bool)
        if self.grid is None:
            return self._visible_from(origin, self.stand_off.points(targets))
        targets, placed = self.grid.standing_points(targets)
        seen = np.zeros(len(targets), bool)
        seen[placed] = self._visible_from(origin, self.stand_off.points(targets[placed]))
        return seen

    def visible_pairs(self, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
        """(n,) bool: can starts[k] and ends[k] see each other? Same answer as `visible`."""
        starts, start_ok = self.lookouts(starts)
        ends, end_ok = self.lookouts(ends)
        seen = start_ok & end_ok
        seen[seen] = self.clear_pairs(starts[seen], ends[seen])
        return seen

    def lookouts(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(points, ok): snapped and stood off as `visible_from` does its targets; not ok where a
        point has no free cell near or sits inside a full cover (it sees nothing)."""
        points = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        ok = np.ones(len(points), bool)
        if self.grid is None:
            points = self.stand_off.points(points)
        else:
            points, ok = self.grid.standing_points(points)
            points[ok] = self.stand_off.points(points[ok])
        for poly in self.full_covers:
            ok &= ~point_in_polygon(points[:, 0], points[:, 1], poly)
        return points, ok

    def clear_pairs(self, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
        """`visible_pairs` for points that are ok `lookouts`: (n,) bool."""
        seen = np.ones(len(starts), bool)
        live = np.flatnonzero(seen)  # the lines still clear, packed so blocked ones cost nothing
        sx, sy, ex, ey = starts[live, 0], starts[live, 1], ends[live, 0], ends[live, 1]
        lo_x, hi_x = np.minimum(sx, ex), np.maximum(sx, ex)
        lo_y, hi_y = np.minimum(sy, ey), np.maximum(sy, ey)
        clear = np.ones(len(live), bool)
        for c, d, radius in self._longest_first:
            if len(live) and (~clear).sum() * 4 > len(live):
                live, sx, sy, ex, ey = (v[clear] for v in (live, sx, sy, ex, ey))
                lo_x, hi_x, lo_y, hi_y = (v[clear] for v in (lo_x, hi_x, lo_y, hi_y))
                clear = clear[clear]
            reach = radius + EDGE_TOLERANCE_M
            near = clear & (hi_x >= min(c[0], d[0]) - reach)
            near &= lo_x <= max(c[0], d[0]) + reach
            near &= hi_y >= min(c[1], d[1]) - reach
            near &= lo_y <= max(c[1], d[1]) + reach
            k = np.flatnonzero(near)
            if not k.size:
                continue
            # lines that neither cross c-d nor pass an end within reach of the other's line can't
            # hit it; a loose margin keeps this a pre-filter only
            vx, vy = ex[k] - sx[k], ey[k] - sy[k]
            to_c = vx * (c[1] - sy[k]) - vy * (c[0] - sx[k])
            to_d = vx * (d[1] - sy[k]) - vy * (d[0] - sx[k])
            dx, dy = d[0] - c[0], d[1] - c[1]
            at_s = dx * (sy[k] - c[1]) - dy * (sx[k] - c[0])
            at_e = dx * (ey[k] - c[1]) - dy * (ex[k] - c[0])
            loose = reach + 1e-6
            maybe = (to_c * to_d <= 0) & (at_s * at_e <= 0)
            maybe |= np.minimum(np.abs(to_c), np.abs(to_d)) <= loose * np.hypot(vx, vy)
            maybe |= np.minimum(np.abs(at_s), np.abs(at_e)) <= loose * np.hypot(dx, dy)
            k = k[maybe]
            if k.size:
                clear[k] = ~_sight_hits((sx[k], sy[k]), ex[k], ey[k], c, d, radius)
        seen[:] = False
        seen[live[clear]] = True
        return seen

    @cached_property
    def _longest_first(self) -> list[tuple[Point, Point, float]]:
        """The blocking segments, longest first: they block the most lines, so fewer stay."""
        return sorted(self._segments, key=lambda s: -np.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]))

    def _visible_from(self, origin: Point, targets: np.ndarray) -> np.ndarray:
        targets = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        tx, ty = targets[:, 0], targets[:, 1]
        blocked = np.zeros(len(targets), bool)
        for poly in self.full_covers:
            blocked |= point_in_polygon(tx, ty, poly)
            if point_in_polygon(np.array(origin[0]), np.array(origin[1]), poly):
                blocked[:] = True
        for c, d, radius in self._segments:
            todo = ~blocked
            if not todo.any():
                break
            blocked[todo] |= _sight_hits(origin, tx[todo], ty[todo], c, d, radius)
        return ~blocked

    def visible_cells(self, origin: Point, grid: Grid | None = None) -> np.ndarray:
        """(rows, cols) bool: grid cells whose centre the origin can see. The origin is snapped and
        stood off; the cell centres are used as they are (one on or in a blocker is never seen)."""
        grid = grid or self.grid
        if grid is None:
            raise ValueError("visible_cells needs a grid")
        origin = self._stand(origin)
        if origin is None:
            return np.zeros(grid.shape, bool)
        return self._visible_from(origin, grid.centres.reshape(-1, 2)).reshape(grid.shape)


def _sight_hits(a: Point, tx, ty, c: Point, d: Point, radius: float) -> np.ndarray:
    """Does segment a-(tx, ty) come within `radius` of segment c-d? Touching counts, also when
    float noise leaves a hair (`EDGE_TOLERANCE_M`) between them."""
    # Closed segment intersection: bounding boxes overlap and each segment straddles the other.
    o1 = _side(a, c, d)  # which side of c-d the origin is on
    o2 = _side_many(tx, ty, c, d)
    o3 = (tx - a[0]) * (c[1] - a[1]) - (ty - a[1]) * (c[0] - a[0])
    o4 = (tx - a[0]) * (d[1] - a[1]) - (ty - a[1]) * (d[0] - a[0])
    boxes = (
        (np.maximum(a[0], tx) >= min(c[0], d[0]))
        & (np.minimum(a[0], tx) <= max(c[0], d[0]))
        & (np.maximum(a[1], ty) >= min(c[1], d[1]))
        & (np.minimum(a[1], ty) <= max(c[1], d[1]))
    )
    hit = boxes & (o1 * o2 <= 0) & (o3 * o4 <= 0)
    reach = radius + EDGE_TOLERANCE_M
    ax, ay = np.broadcast_to(a[0], np.shape(tx)), np.broadcast_to(a[1], np.shape(ty))
    # only a line whose box comes within reach of c-d's box can come within reach of c-d
    todo = (
        ~hit
        & (np.maximum(ax, tx) >= min(c[0], d[0]) - reach)
        & (np.minimum(ax, tx) <= max(c[0], d[0]) + reach)
        & (np.maximum(ay, ty) >= min(c[1], d[1]) - reach)
        & (np.minimum(ay, ty) <= max(c[1], d[1]) + reach)
    )
    if todo.any():
        sx, sy, px, py = ax[todo], ay[todo], tx[todo], ty[todo]
        near = np.minimum(_point_segment(sx, sy, c, d), _point_segment(px, py, c, d))
        near = np.minimum(near, _point_to_many(c, (sx, sy), px, py))
        near = np.minimum(near, _point_to_many(d, (sx, sy), px, py))
        hit[todo] = near <= reach
    return hit


def _side(p: Point, c: Point, d: Point) -> float:
    return (d[0] - c[0]) * (p[1] - c[1]) - (d[1] - c[1]) * (p[0] - c[0])


def _side_many(px, py, c: Point, d: Point):
    return (d[0] - c[0]) * (py - c[1]) - (d[1] - c[1]) * (px - c[0])


def _point_segment(px, py, c: Point, d: Point):
    """Distance from point(s) to the fixed segment c-d."""
    dx, dy = d[0] - c[0], d[1] - c[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else np.clip(((px - c[0]) * dx + (py - c[1]) * dy) / length2, 0, 1)
    return np.hypot(px - (c[0] + t * dx), py - (c[1] + t * dy))


def _point_to_many(p: Point, a, tx, ty):
    """Distance from the fixed point p to each segment a-(tx, ty)."""
    dx, dy = tx - a[0], ty - a[1]
    length2 = dx * dx + dy * dy
    safe = np.where(length2 == 0, 1.0, length2)
    t = np.where(length2 == 0, 0.0, np.clip(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / safe, 0, 1))
    return np.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))
