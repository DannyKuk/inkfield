"""The arena bots play on: walk grid, sight, cover and the lanes each team walks."""

import copy
import math
from collections import Counter
from dataclasses import dataclass
from functools import cached_property, partial

import numpy as np
from scipy.sparse.csgraph import dijkstra

from app.bots import flank
from app.layout import Layout
from app.rules.config import Config
from app.rules.grid import CELL_M, EDGE_TOLERANCE_M, WALL_THICKNESS_M, Grid, point_in_polygon
from app.rules.map_area import map_area
from app.rules.sight import StandOff, _sight_hits

COVER_REACH_M = 1.2  # a cell this close to a low cover (or inside it) is "next to cover"
SHIELD_M = 1.5  # low cover on the line to the shooter within this distance shields a bot
COVER_STEP_M = 3.0  # a bot in a fight can use a shielded spot this far away (walking)
SPAWN_CLEAR_CELLS = 3  # cells cleared around spawns and the objective
HOLD_RANGE_M = (5.0, 15.0)  # an anchor holds a spot this far from the objective
HOLD_CANDIDATES = 400
HOLD_LANE_SAMPLES = 25
HOLD_SIGHT_RANGE_M = 45.0  # hold spots are scored by what they see within this range
_BOX_TABLE_MAX = 1_000_000  # targets x blockers up to which all box tests are made in one go
_SLACK = 1 - 1e-9  # filters before an exact test compare with this much room
_WIDE_CONE = 4.0  # no cone filter within twice a circle's radius (a half-angle of 30° or more)

Point = tuple[float, float]


@dataclass(frozen=True)
class Lane:
    """A route as cells: flat indices, cell-centre points and metres walked up to each cell."""

    cells: tuple[int, ...]
    xy: tuple[Point, ...]
    along_m: tuple[float, ...]

    @property
    def length_m(self) -> float:
        return self.along_m[-1]


class Arena:
    """Everything a round reads; build once per layout. Rounds only add to a sight cache.

    `counts` from a layout with mostly the same walls and covers make the openness map faster,
    with the same answers. `offset`: the layout is the drawing moved by it on a sheet a cell larger
    (see `placed`); ground and probes then follow the drawing's own sheet. `probes`: what each
    openness probe sees, shared by arenas of the same walls and covers that differ only in the
    markers; a probe on free ground sees the same there."""

    def __init__(
        self,
        layout: Layout,
        config: Config | None = None,
        counts: OpenCounts | None = None,
        offset: Point | None = None,
        probes: dict[Point, np.ndarray] | None = None,
    ):
        self.layout = layout
        self.offset = offset or (0.0, 0.0)
        self._counts = counts
        self._probes = probes
        base = Grid.from_layout(layout)
        self.rows, self.cols = base.shape
        self.drawn_shape = (self.rows - 1, self.cols - 1) if offset is not None else base.shape
        outside = ~map_area(layout, base, config)
        if offset is not None:
            outside |= ~on_drawn_sheet(base, self.offset)
        blocked = base.blocked | outside  # True = cannot stand there
        self.cover = _cover_mask(layout, base)  # True = next to low cover
        self.spawn = {
            "A": base.cell_of(layout.markers.spawn_a),
            "B": base.cell_of(layout.markers.spawn_b),
        }
        self.x = base.cell_of(layout.markers.objective)
        for r, c in (*self.spawn.values(), self.x):
            blocked[max(0, r - SPAWN_CLEAR_CELLS) : r + SPAWN_CLEAR_CELLS + 1,
                    max(0, c - SPAWN_CLEAR_CELLS) : c + SPAWN_CLEAR_CELLS + 1] = False  # fmt: skip
        blocked |= outside  # clearing never reopens ground off the map
        self.outside = outside
        self.grid = Grid(base.size_m, base.cell_m, blocked)
        self.blocked = blocked
        self.sight = PairSight(layout, self.grid)
        self.centres = self.grid.centres.reshape(-1, 2)
        self.x_xy = self.xy(self.x)
        self.x_index = self.index(self.x)
        self._los: dict[tuple[int, int], bool] = {}
        self.seen_cells = self._los  # read-only for the rounds: (lower, higher) cell -> sight
        self.near_x: dict[int, bool] = {}  # by cell: within capture reach of X and seeing it
        self._low = [
            np.asarray(c.points, dtype=np.float64) for c in layout.covers if c.height == "low"
        ]
        self._piece = _pieces(self._low)
        self._spots = np.flatnonzero((_cover_mask(layout, base, SHIELD_M) & ~blocked).ravel())
        self._cover_near: dict[int, np.ndarray] = {}
        self._in_cover: dict[tuple[int, int], bool] = {}
        self._prepare(_islands(layout, base, blocked, outside))
        self._probes = None  # only the build reads it

    def swapped(self) -> Arena:
        """The same ground with the teams' spawns swapped; shares the sight cache."""
        other = copy.copy(self)
        other.spawn = {"A": self.spawn["B"], "B": self.spawn["A"]}
        other.lanes = {"A": self.lanes["B"], "B": self.lanes["A"]}
        other.static_path_m = {"A": self.static_path_m["B"], "B": self.static_path_m["A"]}
        other.flank_mix = {"A": self.flank_mix["B"], "B": self.flank_mix["A"]}
        other.flank_apart = {"A": self.flank_apart["B"], "B": self.flank_apart["A"]}
        return other

    # cells and points
    def drawn(self, p: Point) -> Point:
        """A point of this arena where it lies on the drawing."""
        return p[0] - self.offset[0], p[1] - self.offset[1]

    def index(self, cell: tuple[int, int]) -> int:
        return cell[0] * self.cols + cell[1]

    def xy(self, cell: tuple[int, int] | int) -> Point:
        i = cell if isinstance(cell, int) else self.index(cell)
        return float(self.centres[i, 0]), float(self.centres[i, 1])

    def los(self, a: int, b: int) -> bool:
        """Can the cell centres a and b (flat indices) see each other? Cached, symmetric."""
        key = (a, b) if a <= b else (b, a)
        seen = self._los.get(key)
        if seen is None:
            seen = self._los[key] = self.sight.visible(self.xy(a), self.xy(b))
        return seen

    def in_cover(self, cell: int, shooter: int) -> bool:
        """Is low cover between the shooter and the bot, at its cell or a spot a short walk away?"""
        key = (cell, shooter)
        hit = self._in_cover.get(key)
        if hit is None:
            spots = self.cover_near(cell)
            shielded = spots[self._shielded(spots, shooter)] if len(spots) else spots
            hit = any(c == cell or self.los(int(c), shooter) for c in shielded)
            self._in_cover[key] = hit
        return hit

    def cover_near(self, cell: int) -> np.ndarray:
        """Cells (flat) near low cover within COVER_STEP_M walking of a cell; cached."""
        near = self._cover_near.get(cell)
        if near is None:
            spots = self._spots
            if len(spots):
                dist = dijkstra(self.grid.walk_graph, indices=cell, limit=COVER_STEP_M)
                spots = spots[dist[spots] <= COVER_STEP_M]
            near = self._cover_near[cell] = spots
        return near

    def _shielded(self, cells: np.ndarray, shooter: int) -> np.ndarray:
        """(n,) bool: does low cover cross the first SHIELD_M of each cell's line to the shooter?

        From a cell inside a low cover the whole line counts: that shape is between them.
        A piece of low cover the cell and the shooter both stand inside never counts."""
        p = self.centres[cells]
        far = np.asarray(self.xy(shooter))
        d = far - p
        length = np.hypot(d[:, 0], d[:, 1])
        q = p + d * np.minimum(1.0, SHIELD_M / np.maximum(length, 1e-9))[:, None]
        inside = [point_in_polygon(p[:, 0], p[:, 1], poly) for poly in self._low]
        gun = {
            k
            for poly, k in zip(self._low, self._piece, strict=True)
            if point_in_polygon(far[0], far[1], poly)
        }
        same = {k: np.zeros(len(cells), bool) for k in self._piece}  # both inside piece k
        for k, at in zip(self._piece, inside, strict=True):
            if k in gun:
                same[k] |= at
        hit = np.zeros(len(cells), bool)
        for poly, k, at in zip(self._low, self._piece, inside, strict=True):
            end = np.where(at[:, None], far, q)
            crossed = np.zeros(len(cells), bool)
            for a, b in zip(poly, np.roll(poly, 1, axis=0), strict=True):
                crossed |= _crosses(p, end, a, b)
            hit |= crossed & ~same[k]
        return hit

    # distance fields and routes
    def field(self, goal: tuple[int, int], cost: np.ndarray) -> np.ndarray:
        """Walking distance from goal to every cell; a step costs its metres times `cost` there."""
        graph = self.grid.walk_graph.copy()
        graph.data = graph.data * cost.ravel()[graph.indices]
        return dijkstra(graph, directed=True, indices=self.index(goal)).reshape(
            self.rows, self.cols
        )

    def descend(self, field: np.ndarray, start: tuple[int, int]) -> Lane:
        """Walk downhill on a field from start to its goal (or as far as it goes)."""
        cells, cell = [start], start
        for _ in range(self.rows * self.cols):
            if field[cell] == 0:
                break
            best = min(self._neighbours(cell), key=lambda n: field[n], default=cell)
            if not field[best] < field[cell]:
                break
            cells.append(best)
            cell = best
        return self._lane(cells)

    def _neighbours(self, cell: tuple[int, int]):
        r, c = cell
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                n = (r + dr, c + dc)
                if (dr or dc) and 0 <= n[0] < self.rows and 0 <= n[1] < self.cols:
                    if dr and dc and (self.blocked[r, c + dc] or self.blocked[r + dr, c]):
                        continue  # no corner cutting
                    yield n

    def _lane(self, cells: list[tuple[int, int]]) -> Lane:
        xy = tuple(self.xy(c) for c in cells)
        along = [0.0]
        for p, q in zip(xy, xy[1:], strict=False):
            along.append(along[-1] + math.dist(p, q))
        return Lane(tuple(self.index(c) for c in cells), xy, tuple(along))

    # lanes
    @cached_property
    def open(self) -> np.ndarray:
        """Share of a symmetric probe pattern each cell can see (0 = hidden, 1 = wide open).

        The pattern is the drawing's, moved with it: a placement moves the probes by its offset."""
        dx, dy = self.offset
        origins = [(x + dx, y + dy) for x, y in map(self.xy, _probes(*self.drawn_shape))]
        origins = [o for o in origins if not self.blocked[self.grid.cell_of(o)]]
        seen = self.sight.visible_cells
        if self._counts is not None and (diff := self._counts.diff(self.sight)) is not None:
            seen = lambda origin: self._counts.visible(origin, self.sight, diff)  # noqa: E731
        elif self._probes is not None:
            seen = partial(_seen_once, self._probes, seen)
        vis = np.zeros((self.rows, self.cols))
        for origin in origins:
            vis += seen(origin)
        return vis / max(1, len(origins))

    def _prepare(self, islands: list[flank.Island]) -> None:
        base = np.ones((self.rows, self.cols))
        careful = base + 2.0 * self.open
        f0 = self.field(self.x, base)
        f1 = self.field(self.x, careful)
        self.lanes: dict[str, dict] = {}
        self.static_path_m: dict[str, float] = {}
        flanks = {}
        for team in "AB":
            p0 = self.descend(f0, self.spawn[team])
            p1 = self.descend(f1, self.spawn[team])
            near0 = np.zeros(self.blocked.shape, bool)
            for i in p0.cells:
                y, x = divmod(i, self.cols)
                near0[max(0, y - 8) : y + 9, max(0, x - 8) : x + 9] = True
            flank_cost = base + 4.0 * near0 + 1.0 * self.open
            flanks[team] = flank_cost, self.field(self.x, flank_cost)
            p2 = self.descend(flanks[team][1], self.spawn[team])
            hold = self._hold_spot(team, p0, f0)
            ph = self.descend(self.field(hold, careful), self.spawn[team])
            ph_to_x = self.descend(f1, hold)
            self.lanes[team] = {0: p0, 1: p1, 2: p2, "hold": ph, "hold_to_x": ph_to_x}
            self.static_path_m[team] = round(float(f0[self.spawn[team]]), 1)
        # the flankers' second route; a team without one flanks as above
        searches = {team: flank.Search(self, team, *flanks[team]) for team in "AB"}
        self.flank_mix: dict[str, flank.FlankMix | None] = {
            team: flank.flank_mix(searches[team], islands) for team in "AB"
        }
        # per team: is (today's flank lane, the second route) a different way to X than rush's lane
        self.flank_apart: dict[str, tuple[bool, bool]] = {}
        for team in "AB":
            rush, today, mix = self.lanes[team][0], self.lanes[team][2], self.flank_mix[team]
            self.flank_apart[team] = (
                flank.distinct(searches[team], islands, rush, today),
                mix is not None and flank.distinct(searches[team], islands, rush, mix.alt),
            )

    def _hold_spot(self, team: str, own_lane: Lane, f0: np.ndarray) -> tuple[int, int]:
        enemy = "B" if team == "A" else "A"
        enemy_lane = self.descend(f0, self.spawn[enemy])
        mine, theirs, goal = (
            np.array(self.xy(c)) for c in (self.spawn[team], self.spawn[enemy], self.x)
        )
        free = np.argwhere(~self.blocked)
        pts = self.centres[free[:, 0] * self.cols + free[:, 1]]
        near_x = np.hypot(*(pts - goal).T)
        keep = (near_x >= HOLD_RANGE_M[0]) & (near_x <= HOLD_RANGE_M[1])
        keep &= np.hypot(*(pts - mine).T) < np.hypot(*(pts - theirs).T)
        cand = [(int(r), int(c)) for r, c in free[keep]]
        if not cand:
            return divmod(own_lane.cells[len(own_lane.cells) * 2 // 3], self.cols)
        cand = cand[:: max(1, len(cand) // HOLD_CANDIDATES)]  # deterministic thinning
        step = max(1, len(enemy_lane.cells) // HOLD_LANE_SAMPLES)
        sample = np.array(enemy_lane.xy[::step])
        spots = np.array([self.xy(c) for c in cand])
        near = np.stack([np.hypot(*(sample - p).T) < HOLD_SIGHT_RANGE_M for p in spots])
        views = self.sight.visible_pairs(spots, sample, near).sum(axis=1)

        def score(k: int) -> float:
            c = cand[k]
            return int(views[k]) + 3 * self.cover[c] - 4 * self.open[c]

        return cand[max(range(len(cand)), key=score)]


def _islands(
    layout: Layout, base: Grid, blocked: np.ndarray, outside: np.ndarray
) -> list[flank.Island]:
    """The arena's islands; only walls, full covers and ground off the map make them."""
    full = [c for c in layout.covers if c.height == "full"]
    walls_full = base.blocked
    if len(full) < len(layout.covers):
        walls_full = Grid.from_layout(layout.model_copy(update={"covers": full})).blocked
    return flank.islands(flank.sight_blockers(blocked, outside, walls_full), base.cell_m)


def _seen_once(kept: dict[Point, np.ndarray], see, origin: Point) -> np.ndarray:
    seen = kept.get(origin)
    if seen is None:
        seen = kept[origin] = see(origin)
    return seen


def on_drawn_sheet(grid: Grid, offset: Point) -> np.ndarray:
    """(rows, cols) bool: cells of a `placed` grid whose centres lie on the drawing's own sheet."""
    rows, cols = grid.shape[0] - 1, grid.shape[1] - 1
    x = grid.centres[..., 0] - offset[0]
    y = grid.centres[..., 1] - offset[1]
    return (x >= 0) & (x < cols * grid.cell_m) & (y >= 0) & (y < rows * grid.cell_m)


def placed(layout: Layout, offset: Point) -> Layout:
    """The drawing moved by `offset` (under a cell) on a sheet a cell larger: nothing leaves it.

    Not validated again: the sheet may pass the size cap by that cell."""
    dx, dy = offset

    def move(p: Point) -> Point:
        return p[0] + dx, p[1] + dy

    m = layout.markers
    return layout.model_copy(
        update={
            "size_m": (layout.size_m[0] + CELL_M, layout.size_m[1] + CELL_M),
            "walls": [w.model_copy(update={"a": move(w.a), "b": move(w.b)}) for w in layout.walls],
            "covers": [
                c.model_copy(update={"points": [move(p) for p in c.points]}) for c in layout.covers
            ],
            "markers": m.model_copy(
                update={k: move(getattr(m, k)) for k in ("spawn_a", "spawn_b", "objective")}
            ),
            "outside": [move(p) for p in layout.outside],
        }
    )


def _probes(rows: int, cols: int) -> list[tuple[int, int]]:
    """The openness map's probe cells: a symmetric pattern, sorted."""
    R, C = rows - 1, cols - 1
    base = [(round(R * fy), round(C * fx)) for fy in (0.15, 0.35) for fx in (0.08, 0.2, 0.32, 0.44)]
    return sorted(
        {(y, x) for y, x in base for y, x in ((y, x), (y, C - x), (R - y, x), (R - y, C - x))}
    )


_MAX_DIFF = 64  # walls and cover edges changed, beyond which counting them costs about as much


class OpenCounts:
    """For one layout, how many walls, cover edges and full covers hide each cell from each
    probe of the openness map. A layout with mostly the same blockers counts only those that
    differ: a cell is hidden when its count is above zero, as `PairSight` decides it."""

    def __init__(self, layout: Layout, counts: np.ndarray | None = None):
        """`counts`: `count_probes` of all the probes, if already counted."""
        grid = Grid.from_layout(layout)
        self.sight = PairSight(layout, grid)
        self.shape, self.cell_m = grid.shape, grid.cell_m
        probes = _probes(*grid.shape)
        if counts is None:
            counts = _count(self.sight, probes)
        self.counts = dict(zip(probes, counts, strict=True))

    def diff(self, sight: PairSight) -> tuple[list[int], list[int], list[int], list[int]] | None:
        """(blockers gone, covers gone) by index here and (new blockers, new covers) by index in
        `sight`; None when the grids differ or too much changed."""
        if (sight.grid.shape, sight.grid.cell_m) != (self.shape, self.cell_m):
            return None
        gone, new = _changed(self.sight._keys(), sight._keys())
        gone_covers, new_covers = _changed(self.sight._cover_keys(), sight._cover_keys())
        if len(gone) + len(new) > _MAX_DIFF:
            return None
        return gone, gone_covers, new, new_covers

    def visible(self, origin: Point, sight: PairSight, diff) -> np.ndarray:
        """`sight.visible_cells(origin)` for a probe's cell centre."""
        stand = sight.grid.standing_point(origin)
        probe = sight.grid.cell_of(origin)
        if stand != origin or probe not in self.counts:
            return sight.visible_cells(origin)
        if sight._in_full_cover(stand):
            return np.zeros(sight.grid.shape, bool)
        gone, gone_covers, new, new_covers = diff
        count = self.counts[probe] - self.sight.counts(stand, gone, gone_covers)
        return (count + sight.counts(stand, new, new_covers)) == 0


def probe_count(shape: tuple[int, int]) -> int:
    return len(_probes(*shape))


def count_probes(layout: Layout, first: int, last: int) -> np.ndarray:
    """`OpenCounts`' counts for probes `first` to `last`, so workers can share the counting."""
    grid = Grid.from_layout(layout)
    return _count(PairSight(layout, grid), _probes(*grid.shape)[first:last])


def _count(sight: PairSight, probes: list[tuple[int, int]]) -> np.ndarray:
    everything = range(len(sight._radius))
    out = np.zeros((len(probes), *sight.grid.shape), np.int16)
    for i, p in enumerate(probes):
        out[i] = sight.counts(sight.grid.centre_of(p), everything)
    return out


def _changed(before: list, after: list) -> tuple[list[int], list[int]]:
    """Indices of the items only `before` has and of those only `after` has, counting repeats."""

    def extra(items: list, other: list) -> list[int]:
        left = Counter(items)
        left.subtract(other)
        out = []
        for i, key in enumerate(items):
            if left[key] > 0:
                left[key] -= 1
                out.append(i)
        return out

    return extra(before, after), extra(after, before)


class PairSight:
    """`Sight`'s answers, faster: one pair against all blockers as arrays, and many targets
    against only the blockers their sight lines could reach.

    The arithmetic per blocker is `Sight`'s, term for term, so no float rounds differently."""

    def __init__(self, layout: Layout, grid: Grid):
        self.grid = grid
        full = [c.points for c in layout.covers if c.height == "full"]
        segs = [(w.a, w.b, WALL_THICKNESS_M / 2) for w in layout.walls]
        segs += [(a, poly[i - 1], 0.0) for poly in full for i, a in enumerate(poly)]
        ends = np.array([(*a, *b) for a, b, _ in segs], dtype=np.float64).reshape(-1, 4)
        self._c, self._d = ends[:, :2], ends[:, 2:]
        self._lo, self._hi = np.minimum(self._c, self._d), np.maximum(self._c, self._d)
        self._radius = np.array([r for *_, r in segs], dtype=np.float64)
        # a circle around each blocker, grown by its radius: what a sight line has to pass through
        self._mid = (self._c + self._d) / 2
        length = np.hypot(*(self._d - self._c).T)
        self._circle = length / 2 + self._radius + 1e-6
        # and each blocker's line: a sight line wholly on one side, beyond the radius, misses it
        along = (self._d - self._c) / np.where(length == 0, 1.0, length)[:, None]
        self._normal = np.stack([-along[:, 1], along[:, 0]], axis=1)
        self._covers = full
        boxes = [(np.min(p, axis=0), np.max(p, axis=0)) for p in map(np.asarray, full)]
        self._box_lo = np.array([lo for lo, _ in boxes], dtype=np.float64).reshape(-1, 2) - 1e-6
        self._box_hi = np.array([hi for _, hi in boxes], dtype=np.float64).reshape(-1, 2) + 1e-6
        self._off = StandOff([(w.a, w.b) for w in layout.walls], full, WALL_THICKNESS_M / 2)

    def _stand(self, p: Point) -> Point | None:
        p = self.grid.standing_point(p)
        return None if p is None else self._off.point(p)

    def visible(self, a: Point, b: Point) -> bool:
        a, b = self._stand(a), self._stand(b)
        if a is None or b is None:
            return False
        return not (self._in_full_cover(a) or self._in_full_cover(b) or self._blocked(a, b))

    def visible_cells(self, origin: Point) -> np.ndarray:
        """`Sight.visible_cells` on this grid."""
        stand = self._stand(origin)
        if stand is None or self._in_full_cover(stand):
            return np.zeros(self.grid.shape, bool)
        return ~self._blocked_cells(stand)

    def visible_from(self, origin: Point, targets: np.ndarray) -> np.ndarray:
        """`Sight.visible_from`, targets snapped the same way."""
        targets = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        stand = self._stand(origin)
        if stand is None:
            return np.zeros(len(targets), bool)
        targets, placed = self.grid.standing_points(targets)
        seen = np.zeros(len(targets), bool)
        seen[placed] = self._visible_from(stand, self._off.points(targets[placed]))
        return seen

    def visible_pairs(self, origins: np.ndarray, targets: np.ndarray, pairs: np.ndarray):
        """(m, n) bool: `visible_from(origins[i], targets)[j]` where `pairs[i, j]`, else False;
        all pairs against each blocker at once, with `visible_from`'s arithmetic."""
        targets, placed = self.grid.standing_points(targets)
        targets = self._off.points(targets)
        tx, ty = targets[:, 0], targets[:, 1]
        inside = np.zeros(len(targets), bool)
        for poly, lo, hi in zip(self._covers, self._box_lo, self._box_hi, strict=True):
            at = np.flatnonzero((tx >= lo[0]) & (tx <= hi[0]) & (ty >= lo[1]) & (ty <= hi[1]))
            inside[at] |= point_in_polygon(tx[at], ty[at], poly)
        ok = pairs & (placed & ~inside)[None, :]
        stands = np.zeros((len(origins), 2))
        for i, origin in enumerate(origins):
            stand = self._stand((float(origin[0]), float(origin[1])))
            if stand is None or self._in_full_cover(stand):
                ok[i] = False
            else:
                stands[i] = stand
        i, j = np.nonzero(ok)
        ox, oy, px, py = stands[i, 0], stands[i, 1], tx[j], ty[j]
        x_lo, x_hi = np.minimum(ox, px), np.maximum(ox, px)
        y_lo, y_hi = np.minimum(oy, py), np.maximum(oy, py)
        blocked = np.zeros(len(i), bool)
        for k, (lo, hi, radius) in enumerate(zip(self._lo, self._hi, self._radius, strict=True)):
            m = radius + 1e-6
            todo = ~blocked & (x_hi >= lo[0] - m) & (x_lo <= hi[0] + m)
            todo = np.flatnonzero(todo & (y_hi >= lo[1] - m) & (y_lo <= hi[1] + m))
            if len(todo):
                c, d = self._c[k], self._d[k]
                ends = (float(c[0]), float(c[1])), (float(d[0]), float(d[1]))
                origin = (ox[todo], oy[todo])
                hit = _sight_hits(origin, px[todo], py[todo], *ends, float(radius))  # type: ignore[arg-type]
                blocked[todo] |= hit
        seen = np.zeros(ok.shape, bool)
        seen[i, j] = ~blocked
        return seen

    def _visible_from(self, origin: Point, targets: np.ndarray) -> np.ndarray:
        tx, ty = targets[:, 0], targets[:, 1]
        if self._in_full_cover(origin):
            return np.zeros(len(targets), bool)
        blocked = np.zeros(len(targets), bool)
        for poly, lo, hi in zip(self._covers, self._box_lo, self._box_hi, strict=True):
            inside = np.flatnonzero((tx >= lo[0]) & (tx <= hi[0]) & (ty >= lo[1]) & (ty <= hi[1]))
            blocked[inside] |= point_in_polygon(tx[inside], ty[inside], poly)
        # a blocker can only touch a sight line whose box, grown by its radius, meets its own
        x_lo, x_hi = np.minimum(origin[0], tx), np.maximum(origin[0], tx)
        y_lo, y_hi = np.minimum(origin[1], ty), np.maximum(origin[1], ty)
        if len(targets) * len(self._radius) <= _BOX_TABLE_MAX:
            # all boxes at once, then only the blockers some line can reach
            m = (self._radius + 1e-6)[:, None]
            lo, hi = self._lo[:, :, None] - m[:, None], self._hi[:, :, None] + m[:, None]
            near = (x_hi >= lo[:, 0]) & (x_lo <= hi[:, 0]) & (y_hi >= lo[:, 1]) & (y_lo <= hi[:, 1])
            for k in np.flatnonzero(near.any(axis=1)):
                todo = np.flatnonzero(~blocked & near[k])
                if len(todo):
                    blocked[todo] |= self._hits(k, origin, tx[todo], ty[todo])
            return ~blocked
        for k, (lo, hi, radius) in enumerate(zip(self._lo, self._hi, self._radius, strict=True)):
            m = radius + 1e-6
            todo = ~blocked & (x_hi >= lo[0] - m) & (x_lo <= hi[0] + m)
            todo &= (y_hi >= lo[1] - m) & (y_lo <= hi[1] + m)
            todo = np.flatnonzero(todo)
            if len(todo):
                blocked[todo] |= self._hits(k, origin, tx[todo], ty[todo])
        return ~blocked

    def _blocked_cells(self, origin: Point) -> np.ndarray:
        """`_visible_from`'s blocked targets for every cell centre, as (rows, cols).

        A box test on the centres splits into one on columns and one on rows, so each blocker
        only looks at the rectangle of cells its box test keeps, and of those only the ones
        `_may_hit` keeps; the exact test on them is the same."""
        xs = self.grid.centres[0, :, 0]
        ys = self.grid.centres[:, 0, 1]
        blocked = self._inside > 0
        x_lo, x_hi = np.minimum(origin[0], xs), np.maximum(origin[0], xs)
        y_lo, y_hi = np.minimum(origin[1], ys), np.maximum(origin[1], ys)
        for k, (lo, hi, radius) in enumerate(zip(self._lo, self._hi, self._radius, strict=True)):
            m = radius + 1e-6
            cols = _span((x_hi >= lo[0] - m) & (x_lo <= hi[0] + m))
            rows = _span((y_hi >= lo[1] - m) & (y_lo <= hi[1] + m))
            if not (rows and cols):
                continue
            r, c = np.nonzero(~blocked[rows, cols])
            r, c = r + rows.start, c + cols.start
            if len(r) and (keep := self._may_hit(k, origin, xs[c], ys[r])) is not None:
                r, c = r[keep], c[keep]
            if len(r):
                blocked[r, c] = self._hits(k, origin, xs[c], ys[r])
        return blocked

    @cached_property
    def _inside(self) -> np.ndarray:
        """How many full covers each cell centre is inside: the same from every origin."""
        return self._inside_of(range(len(self._covers)))

    def _inside_of(self, covers) -> np.ndarray:
        xs = self.grid.centres[0, :, 0]
        ys = self.grid.centres[:, 0, 1]
        out = np.zeros(self.grid.shape, np.int16)
        for i in covers:
            poly, lo, hi = self._covers[i], self._box_lo[i], self._box_hi[i]
            rows, cols = _span((ys >= lo[1]) & (ys <= hi[1])), _span((xs >= lo[0]) & (xs <= hi[0]))
            if rows and cols:
                sub = self.grid.centres[rows, cols]
                out[rows, cols] += point_in_polygon(sub[..., 0], sub[..., 1], poly)
        return out

    def counts(self, origin: Point, blockers, covers=None) -> np.ndarray:
        """(rows, cols) int16: how many of these blockers and full covers (all of them if None)
        hide each cell centre from `origin`; `_blocked_cells` is where all count above zero."""
        xs = self.grid.centres[0, :, 0]
        ys = self.grid.centres[:, 0, 1]
        out = self._inside.copy() if covers is None else self._inside_of(covers)
        x_lo, x_hi = np.minimum(origin[0], xs), np.maximum(origin[0], xs)
        y_lo, y_hi = np.minimum(origin[1], ys), np.maximum(origin[1], ys)
        for k in blockers:
            lo, hi, m = self._lo[k], self._hi[k], self._radius[k] + 1e-6
            cols = _span((x_hi >= lo[0] - m) & (x_lo <= hi[0] + m))
            rows = _span((y_hi >= lo[1] - m) & (y_lo <= hi[1] + m))
            if not (rows and cols):
                continue
            r, c = (a.ravel() for a in np.mgrid[rows, cols])
            if (keep := self._may_hit(k, origin, xs[c], ys[r])) is not None:
                r, c = r[keep], c[keep]
            if len(r):
                out[r, c] += self._hits(k, origin, xs[c], ys[r])
        return out

    def _keys(self) -> list[tuple[float, ...]]:
        """Each wall and cover edge as its ends and radius, to tell two layouts' apart."""
        rows = np.column_stack([self._c, self._d, self._radius])
        return [tuple(row) for row in rows.tolist()]

    def _cover_keys(self) -> list[tuple]:
        return [tuple(map(tuple, poly)) for poly in self._covers]

    def _may_hit(self, k: int, origin: Point, tx: np.ndarray, ty: np.ndarray) -> np.ndarray | None:
        """Targets whose sight line may touch blocker k, with room for rounding; None keeps all.

        A line that touches it reaches its circle (its direction is within the circle's
        half-angle and it is long enough to get there) and is not wholly on one side of its
        line beyond its radius. Only a filter: `_hits` decides, so no target it hits is dropped."""
        keep = None
        ux, uy = self._mid[k, 0] - origin[0], self._mid[k, 1] - origin[1]
        reach2 = self._circle[k] ** 2
        far2 = ux * ux + uy * uy
        if far2 > _WIDE_CONE * reach2:  # a narrow cone: worth the filter
            vx, vy = tx - origin[0], ty - origin[1]
            dot, length2 = vx * ux + vy * uy, vx * vx + vy * vy
            short = (math.sqrt(far2) - self._circle[k]) ** 2
            keep = (dot >= 0) & (dot * dot >= length2 * (far2 - reach2) * _SLACK)
            keep &= length2 >= short * _SLACK
        (nx, ny), (cx, cy) = self._normal[k], self._c[k]
        side = nx * (origin[0] - cx) + ny * (origin[1] - cy)
        clear = self._radius[k] + 1e-6
        if (nx or ny) and abs(side) > clear:
            away = (nx * (tx - cx) + ny * (ty - cy)) * math.copysign(1.0, side) > clear
            keep = ~away if keep is None else keep & ~away
        return keep

    def _hits(self, k: int, origin: Point, tx: np.ndarray, ty: np.ndarray) -> np.ndarray:
        c, d = self._c[k], self._d[k]
        ends = (float(c[0]), float(c[1])), (float(d[0]), float(d[1]))
        return _sight_hits(origin, tx, ty, *ends, float(self._radius[k]))

    def _in_full_cover(self, p: Point) -> bool:
        near = np.flatnonzero(np.all((self._box_lo <= p) & (p <= self._box_hi), axis=1))
        x, y = np.array([p[0]]), np.array([p[1]])
        return any(point_in_polygon(x, y, self._covers[i])[0] for i in near)

    def _blocked(self, a: Point, t: Point) -> bool:
        (ax, ay), (tx, ty) = a, t
        c0, c1, d0, d1 = self._c[:, 0], self._c[:, 1], self._d[:, 0], self._d[:, 1]
        o1 = (d0 - c0) * (ay - c1) - (d1 - c1) * (ax - c0)
        o2 = (d0 - c0) * (ty - c1) - (d1 - c1) * (tx - c0)
        o3 = (tx - ax) * (c1 - ay) - (ty - ay) * (c0 - ax)
        o4 = (tx - ax) * (d1 - ay) - (ty - ay) * (d0 - ax)
        boxes = (
            (max(ax, tx) >= self._lo[:, 0])
            & (min(ax, tx) <= self._hi[:, 0])
            & (max(ay, ty) >= self._lo[:, 1])
            & (min(ay, ty) <= self._hi[:, 1])
        )
        if (boxes & (o1 * o2 <= 0) & (o3 * o4 <= 0)).any():
            return True
        if not len(self._radius):
            return False
        c0, c1, d0, d1 = self._c[:, 0], self._c[:, 1], self._d[:, 0], self._d[:, 1]
        near = _to_segments(ax, ay, c0, c1, d0, d1)
        near = np.minimum(near, _to_segments(tx, ty, c0, c1, d0, d1))
        near = np.minimum(near, _to_segment(c0, c1, ax, ay, tx, ty))
        near = np.minimum(near, _to_segment(d0, d1, ax, ay, tx, ty))
        return bool((near <= self._radius + EDGE_TOLERANCE_M).any())


def _to_segments(px: float, py: float, c0, c1, d0, d1) -> np.ndarray:
    """Distance from one point to each segment c-d."""
    dx, dy = d0 - c0, d1 - c1
    length2 = dx * dx + dy * dy
    safe = np.where(length2 == 0, 1.0, length2)
    t = np.where(length2 == 0, 0.0, np.clip(((px - c0) * dx + (py - c1) * dy) / safe, 0, 1))
    return np.hypot(px - (c0 + t * dx), py - (c1 + t * dy))


def _to_segment(px, py, ax: float, ay: float, tx: float, ty: float) -> np.ndarray:
    """Distance from each point to the one segment a-t."""
    dx, dy = tx - ax, ty - ay
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return np.hypot(px - ax, py - ay)
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / length2, 0, 1)
    return np.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _cover_mask(layout: Layout, grid: Grid, reach: float = COVER_REACH_M) -> np.ndarray:
    xs, ys = grid.centres[0, :, 0], grid.centres[:, 0, 1]
    out = np.zeros(grid.shape, bool)
    for cover in layout.covers:
        if cover.height != "low":
            continue
        # cells a cell or more beyond reach of the cover's box can't be inside it or near it
        lo, hi = np.min(cover.points, axis=0), np.max(cover.points, axis=0)
        m = reach + grid.cell_m
        rows = _span((ys >= lo[1] - m) & (ys <= hi[1] + m))
        cols = _span((xs >= lo[0] - m) & (xs <= hi[0] + m))
        if not (rows and cols):
            continue
        sub = grid.centres[rows, cols]
        px, py = sub[..., 0], sub[..., 1]
        near = point_in_polygon(px, py, cover.points)
        for i, a in enumerate(cover.points):
            near |= _segment_distance(px, py, a, cover.points[i - 1]) <= reach
        out[rows, cols] |= near
    return out


def _pieces(polys: list[np.ndarray]) -> list[int]:
    """One label per shape; shapes that overlap or touch, directly or through others, share it."""
    label = list(range(len(polys)))

    def root(i: int) -> int:
        while label[i] != i:
            i = label[i]
        return i

    for i, a in enumerate(polys):
        a_next = np.roll(a, 1, axis=0)
        for j in range(i):
            b = polys[j]
            b_edges = zip(b, np.roll(b, 1, axis=0), strict=True)
            joined = (
                point_in_polygon(a[:, 0], a[:, 1], b).any()
                or point_in_polygon(b[:, 0], b[:, 1], a).any()
                or any(_crosses(a, a_next, s, t).any() for s, t in b_edges)
            )
            if joined:
                label[root(i)] = root(j)
    return [root(i) for i in range(len(polys))]


def _span(keep: np.ndarray) -> slice | None:
    """The run of True in a 1-D mask that is True on one interval, or None."""
    at = np.flatnonzero(keep)
    return slice(int(at[0]), int(at[-1]) + 1) if len(at) else None


def _segment_distance(px, py, a: Point, b: Point) -> np.ndarray:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = np.clip(((px - a[0]) * dx + (py - a[1]) * dy) / length2, 0, 1) if length2 else 0.0
    return np.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))


def _crosses(p: np.ndarray, q: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(n,) bool: does segment p[i]-q[i] touch segment a-b?"""

    def side(o, u, v):  # cross product of (u - o) and (v - o)
        return (u[..., 0] - o[..., 0]) * (v[..., 1] - o[..., 1]) - (u[..., 1] - o[..., 1]) * (
            v[..., 0] - o[..., 0]
        )

    boxes = (
        (np.maximum(p[:, 0], q[:, 0]) >= min(a[0], b[0]))
        & (np.minimum(p[:, 0], q[:, 0]) <= max(a[0], b[0]))
        & (np.maximum(p[:, 1], q[:, 1]) >= min(a[1], b[1]))
        & (np.minimum(p[:, 1], q[:, 1]) <= max(a[1], b[1]))
    )
    return boxes & (side(a, b, p) * side(a, b, q) <= 0) & (side(p, q, a) * side(p, q, b) <= 0)
