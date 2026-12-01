"""Rule 9: passages wide enough (a way you must pass through is wide enough or closed)."""

from math import ceil, floor, hypot

import numpy as np
from scipy import ndimage
from scipy.spatial import ConvexHull

from app.layout import Cover, Layout, Point, Wall
from app.rules.base import RuleContext, RuleResult, rule
from app.rules.border import barrier_lines
from app.rules.gaps import TOUCH_M, Gap, build_index, find_gaps, obstacles, to_edge
from app.rules.grid import (
    EDGE_TOLERANCE_M,
    WALL_THICKNESS_M,
    Grid,
    _mark_capsule,
    _mark_polygon,
    end_cell,
    first_cell,
)
from app.rules.map_area import map_area
from app.rules.passages import across_lanes, at_bends, closed_up, cover_slots, one_per_passage
from app.rules.paths import distance_field

NAME = "Passages wide enough"
UNIT = "narrow gaps"
FINE_M = 0.1  # the walk test's cell: a 0.5 m passage at any angle still has floor on it
SIDE_M = 0.25  # the floor this close beside a gap says which side it is on (not past a wall)
DEEP_M = 0.5  # and the floor this close is where the walk round starts
SHUT_M = 0.05  # half the thickness of the line that shuts a gap
ROUND_M = 2.0  # a walk round a cluster of covers stays this close to it
TOL = EDGE_TOLERANCE_M
NEAR_M = 0.4  # a pocket this close to `min_width_m` on the grid is measured exactly
ON_LINE_M = 0.01  # a fence's middle line this close to a barrier line lies on it
PAST_END_M = WALL_THICKNESS_M / 2 + ON_LINE_M  # a border fence runs on past a corner


@rule(9)
def passage_width(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    # Widths are rounded to 0.1 m first so the shown numbers always match the verdict.
    layout, grid, on_map = _held(ctx)
    index = build_index(obstacles(layout))
    gaps = find_gaps(ctx, min_m, index)
    narrow = [g for g in gaps if shut_m <= round(g.width, 1) < min_m]
    quiet: frozenset[int] = frozenset()
    if narrow:
        seams = [g for g in gaps if round(g.width, 1) < shut_m]
        test = WalkTest(grid, on_map, index, narrow, seams, cfg)
        test.drop_clusters(narrow, index, min_m, shut_m)
        lanes = across_lanes(narrow, index, min_m, shut_m)
        narrow = sorted(
            (g for g, lane in zip(narrow, lanes, strict=True) if test.way_through(g, lane)),
            key=lambda g: g.width,
        )
        bends = [k for k, g in enumerate(narrow) if at_bends(index, g)]
        if bends:  # a shallow bend beside floor nobody walks to is no passage on its own
            reach = Reach(layout)
            quiet = frozenset(k for k in bends if not reach.walked(narrow[k]))
    passages = one_per_passage(narrow, index, min_m, shut_m, quiet)
    where = [(round(g.where[0], 1), round(g.where[1], 1)) for g in passages]
    if not passages:
        text = f"Every passage is at least {min_m:.1f} m wide, or closed."
        return RuleResult(9, NAME, cfg["type"], True, 0.0, 0.0, UNIT, text, where)
    first = passages[0]
    if len(passages) == 1:
        text = f"A passage near ({where[0][0]}, {where[0][1]}) is only {first.width:.1f} m wide; "
    else:
        text = (
            f"{len(passages)} passages are narrower than {min_m:.1f} m; the narrowest, "
            f"near ({where[0][0]}, {where[0][1]}), is only {first.width:.1f} m wide; "
        )
    text += f"widen it to at least {min_m:.1f} m or close it with a wall."
    return RuleResult(9, NAME, cfg["type"], False, float(len(passages)), 0.0, UNIT, text, where)


def held(ctx: RuleContext) -> Layout:
    """The layout with a wall on every line the invisible barrier holds, so a slit against an open
    edge counts like one against a wall. A fence on such a line is that line: two faces a few cm
    apart would read as a gap of their own."""
    return _held(ctx)[0]


def _held(ctx: RuleContext) -> tuple[Layout, Grid, np.ndarray]:
    """`held`, with the walk grid and map area of the layout less the fence parts on the lines.
    The lines are found without fences first: a border fence moves the map area by a few cells
    and can add a closing. A fence part left off the lines is read as drawn."""
    base, grid, on_map = ctx.layout, ctx.grid, ctx.on_map
    if any(c.fence for c in base.covers):
        base = base.model_copy(update={"covers": [c for c in base.covers if not c.fence]})
        grid, on_map = _grid_and_map(base, ctx)
    lines = barrier_lines(base, grid, on_map, ctx.config)
    if not lines:
        return ctx.layout, ctx.grid, ctx.on_map
    covers = [part for c in ctx.layout.covers for part in _off_lines(c, lines)]
    if any(c.fence for c in covers):
        base = ctx.layout.model_copy(update={"covers": covers})
        grid, on_map = _grid_and_map(base, ctx)
        lines = barrier_lines(base, grid, on_map, ctx.config)
    walls = [*base.walls, *(Wall(a=a, b=b) for a, b in lines)]
    return base.model_copy(update={"walls": walls}), grid, on_map


def _grid_and_map(layout: Layout, ctx: RuleContext) -> tuple[Grid, np.ndarray]:
    grid = Grid.from_layout(layout)
    return grid, map_area(layout, grid, ctx.config)


def _off_lines(cover: Cover, lines: list[tuple[Point, Point]]) -> list[Cover]:
    """The fence's parts off the barrier lines, each a fence of its own; any other cover as it is.
    On a line means its middle line within `ON_LINE_M` across and `PAST_END_M` past an end."""
    if not cover.fence or len(cover.points) != 4:
        return [cover]
    p0, p1, p2, p3 = cover.points
    a, b = ((p0[0] + p3[0]) / 2, (p0[1] + p3[1]) / 2), ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
    side = ((p3[0] - p0[0]) / 2, (p3[1] - p0[1]) / 2)
    on = []
    for p, q in lines:
        length = hypot(q[0] - p[0], q[1] - p[1])
        if length < 1e-9:
            continue
        vx, vy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
        across = [abs((e[0] - p[0]) * vy - (e[1] - p[1]) * vx) for e in (a, b)]
        if max(across) > ON_LINE_M:
            continue
        sa, sb = ((e[0] - p[0]) * vx + (e[1] - p[1]) * vy for e in (a, b))
        if abs(sb - sa) < 1e-9:
            if -PAST_END_M <= sa <= length + PAST_END_M:
                on.append((0.0, 1.0))
            continue
        t0, t1 = sorted(((-PAST_END_M - sa) / (sb - sa), (length + PAST_END_M - sa) / (sb - sa)))
        if max(t0, 0.0) < min(t1, 1.0):
            on.append((max(t0, 0.0), min(t1, 1.0)))
    if not on:
        return [cover]
    kept, at = [], 0.0
    for t0, t1 in sorted(on):
        if t0 > at:
            kept.append((at, t0))
        at = max(at, t1)
    kept.append((at, 1.0))
    along = hypot(b[0] - a[0], b[1] - a[1])
    out = []
    for t0, t1 in kept:
        if (t1 - t0) * along <= ON_LINE_M:
            continue
        ends = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in (t0, t1)]
        (ax, ay), (bx, by) = ends
        points = [
            (ax - side[0], ay - side[1]),
            (bx - side[0], by - side[1]),
            (bx + side[0], by + side[1]),
            (ax + side[0], ay + side[1]),
        ]
        out.append(cover.model_copy(update={"points": points}))
    return out


class Reach:
    """The floor a spawn can walk to, on a fine grid of the walls alone (covers never seal floor
    off): an opening of any width the grid leaves open lets them through."""

    def __init__(self, layout: Layout):
        self.grid = Grid.from_layout(layout.model_copy(update={"covers": []}), FINE_M)
        self.labels, _ = ndimage.label(self.grid.walkable)
        m = layout.markers
        cells = [self.grid.nearest_walkable(p) for p in (m.spawn_a, m.spawn_b)]
        self.reached = {int(self.labels[c]) for c in cells if c is not None}

    def walked(self, gap: Gap) -> bool:
        """Does a spawn walk to the floor across the gap? Yes when neither spawn stands anywhere,
        or the grid has no floor on the gap (it can't tell)."""
        if not self.reached:
            return True
        steps = max(ceil(gap.width / (FINE_M / 2)), 1)
        labels = set()
        for k in range(steps + 1):
            t = k / steps
            cell = self.grid.cell_of(
                (gap.a[0] + (gap.b[0] - gap.a[0]) * t, gap.a[1] + (gap.b[1] - gap.a[1]) * t)
            )
            if not self.grid.blocked[cell]:
                labels.add(int(self.labels[cell]))
        return not labels or bool(labels & self.reached)


# --- is it a way you must go through ---------------------------------------------------------


class WalkTest:
    """Would shutting every narrow gap cut ground off, or force a walk of more than `detour_m`
    extra around a gap? All are shut together so two narrow doors don't vouch for each other.
    Walked on a fine grid of the exact walls and covers, cut to the map, with seams shut."""

    def __init__(
        self, grid: Grid, on_map: np.ndarray, index, narrow: list[Gap], seams: list[Gap], cfg: dict
    ):
        self.detour_m, self.nook_m = cfg["detour_m"], cfg["nook_m"]
        self.reach = self.detour_m / 2 + DEEP_M + 1.0  # a walk round a gap stays this close
        coarse = grid.cell_m
        step = round(coarse / FINE_M)
        xs = [g.middle[0] for g in narrow]
        ys = [g.middle[1] for g in narrow]
        rows, cols = grid.shape
        # the area the tests can reach, on whole coarse cells so the map's outline lines up
        cr0 = max(first_cell(min(ys) - self.reach, coarse), 0)
        cr1 = min(end_cell(max(ys) + self.reach, coarse), rows)
        cc0 = max(first_cell(min(xs) - self.reach, coarse), 0)
        cc1 = min(end_cell(max(xs) + self.reach, coarse), cols)
        self.origin = (cc0 * coarse, cr0 * coarse)
        on_map, blocked = on_map[cr0:cr1, cc0:cc1], grid.blocked[cr0:cr1, cc0:cc1]
        up = lambda m: np.repeat(np.repeat(m, step, axis=0), step, axis=1)  # noqa: E731
        base = up(~on_map & ~blocked)
        # open floor away from the map's edge: a free cell with the map all round it
        whole = ndimage.binary_erosion(np.pad(on_map, 1, constant_values=True), np.ones((3, 3)))
        open_floor = up(whole[1:-1, 1:-1] & ~blocked)
        self.walls = up(~on_map)  # walls and off the map: floor near them is not between covers
        edge = np.zeros(base.shape, bool)  # the sheet's own edge is outside too
        edge[0, :], edge[-1, :] = cr0 == 0, cr1 == rows
        edge[:, 0], edge[:, -1] = edge[:, 0] | (cc0 == 0), edge[:, -1] | (cc1 == cols)
        outside = base.copy()
        ox, oy = self.origin
        box = (
            ox - 0.4,
            oy - 0.4,
            ox + base.shape[1] * FINE_M + 0.4,
            oy + base.shape[0] * FINE_M + 0.4,
        )
        for n in sorted(index.near_box(box)):
            item = index.items[n]
            if item.polygon is None:
                for e in item.edges:
                    for sheet in (base, self.walls):
                        _mark_capsule(
                            sheet, FINE_M, self._local(e[:2]), self._local(e[2:]), item.radius
                        )
            else:
                _mark_polygon(base, FINE_M, [self._local(p) for p in item.polygon])
        for gap in seams:
            self._shut(base, gap)
        self.base = base
        self.shut = base.copy()
        for gap in narrow:
            self._shut(self.shut, gap)
        self.labels, _ = ndimage.label(~self.shut)
        # floor left past a wall on the map's edge (its 0.5 m cells straddle the wall) is outside
        touches = np.unique(self.labels[(ndimage.binary_dilation(outside) | edge) & ~self.shut])
        inside = np.unique(self.labels[open_floor & ~self.shut])
        past = np.isin(self.labels, np.setdiff1d(touches, inside))
        self.base |= past
        self.shut |= past
        self.labels[past] = 0

    def drop_clusters(self, narrow: list[Gap], index, min_m: float, shut_m: float) -> None:
        """Floor cut off only between covers counts as part of them, so its gaps lead nowhere, when
        no wall is near it, it holds no slot 2 m or longer, it is nowhere `min_m` across, it opens
        onto one region only and walking round the covers instead of through adds at most
        `detour_m`."""
        touching = [self._touching(g) for g in narrow]
        boxes = ndimage.find_objects(self.labels)
        near_wall = ndimage.distance_transform_edt(~self.walls) * FINE_M <= shut_m
        slots = cover_slots(index, min_m, shut_m)
        near_wall |= self._slots(slots)  # lanes are never cleared
        clear = ndimage.distance_transform_edt(~self.base) * FINE_M  # room to the nearest obstacle
        middles: dict[int, list] = {}
        lane: set[int] = set()  # regions a gap across a lane, or along one cover, opens onto
        joined = closed_up(index, shut_m)
        for gap, found in zip(narrow, touching, strict=True):
            ends = [{joined[n] for n in _under(index, p)} for p in (gap.a, gap.b)]
            if any(_on_slot(gap.middle, slot) for slot in slots) or ends[0] & ends[1]:
                lane |= found
            for n in found:
                middles.setdefault(n, []).append(self._local(gap.middle))
        pocket = {
            n
            for n in sorted(set(middles) - lane)
            if self._pocket(
                self.labels[boxes[n - 1]] == n,
                boxes[n - 1],
                np.array(middles[n]),
                (near_wall, clear),
                index,
                min_m,
            )
        }
        group = {n: n for n in pocket}

        def root(n: int) -> int:
            while group[n] != n:
                n = group[n]
            return n

        for found in touching:
            mine = sorted(found & pocket)
            for n in mine[1:]:
                group[root(n)] = root(mine[0])
        for top in sorted({root(n) for n in pocket}):
            members = {n for n in pocket if root(n) == top}
            gaps = [g for g, found in zip(narrow, touching, strict=True) if found & members]
            beyond = set().union(*(found for found in touching if found & members)) - members
            if len(beyond) != 1:
                continue  # it leads on to other floor (a ring round real floor)
            ground = beyond.pop()
            entries = [
                g
                for g, found in zip(narrow, touching, strict=True)
                if ground in found and found & members
            ]
            cells = np.isin(self.labels, sorted(members))
            # rounded to 0.1 m like widths: the grid reads a few cm either way
            if round(self._round_adds(cells, gaps, entries, index), 1) <= self.detour_m:
                self.base |= cells
                self.shut |= cells
                self.labels[cells] = 0

    def _touching(self, gap: Gap) -> set[int]:
        """The regions right beside the gap on either side, once every narrow gap is shut."""
        mx, my = self._local(gap.middle)
        half = gap.width / 2 + SIDE_M + FINE_M
        rows, cols = self.labels.shape
        r0, c0 = max(floor((my - half) / FINE_M), 0), max(floor((mx - half) / FINE_M), 0)
        r1, c1 = min(ceil((my + half) / FINE_M), rows), min(ceil((mx + half) / FINE_M), cols)
        rr, cc = np.mgrid[r0:r1, c0:c1]
        x, y = (cc + 0.5) * FINE_M - mx, (rr + 0.5) * FINE_M - my
        length = hypot(gap.b[0] - gap.a[0], gap.b[1] - gap.a[1])
        dx, dy = (gap.b[0] - gap.a[0]) / length, (gap.b[1] - gap.a[1]) / length
        beside = (np.abs(x * dx + y * dy) <= gap.width / 2) & (np.abs(x * -dy + y * dx) <= SIDE_M)
        found = self.labels[r0:r1, c0:c1][beside]
        return {int(n) for n in np.unique(found[found > 0])}

    def _pocket(self, region: np.ndarray, box, middles, sheets, index, min_m: float) -> bool:
        """Floor no wall or lane bounds, near its own gaps, nowhere `min_m` across."""
        near_wall, clear = sheets
        if (near_wall[box] & region).any():
            return False
        # within `reach` of its gaps, like the sheet: what lies further never decides
        (x0, y0), (x1, y1) = middles.min(axis=0), middles.max(axis=0)
        limit = self.reach - FINE_M
        if (
            box[1].start * FINE_M < x0 - limit
            or box[1].stop * FINE_M > x1 + limit
            or box[0].start * FINE_M < y0 - limit
            or box[0].stop * FINE_M > y1 + limit
        ):
            return False
        room = np.where(region, clear[box], 0.0)
        if round(2 * room.max(), 1) < min_m - NEAR_M:
            return True
        # near the limit: the widest place exactly, round the best cells
        rr, cc = np.nonzero(room >= room.max() - FINE_M)
        best = 0.0
        for r, c in sorted(zip(rr.tolist(), cc.tolist(), strict=True), key=lambda k: -room[k])[:5]:
            x = (box[1].start + c + 0.5) * FINE_M + self.origin[0]
            y = (box[0].start + r + 0.5) * FINE_M + self.origin[1]
            for dx in np.arange(-FINE_M, FINE_M + 1e-9, FINE_M / 5):
                for dy in np.arange(-FINE_M, FINE_M + 1e-9, FINE_M / 5):
                    best = max(best, _clearance(index, (x + dx, y + dy), min_m))
        return round(2 * best, 1) < min_m

    def _slots(self, slots) -> np.ndarray:
        """The cells whose middles lie on a slot's floor."""
        mask = np.zeros(self.base.shape, bool)
        rows, cols = mask.shape
        for slot in slots:
            xs, ys = zip(*(self._local(p) for p in slot.corners()), strict=True)
            r0, c0 = max(floor(min(ys) / FINE_M), 0), max(floor(min(xs) / FINE_M), 0)
            r1, c1 = min(ceil(max(ys) / FINE_M), rows), min(ceil(max(xs) / FINE_M), cols)
            if r1 <= r0 or c1 <= c0:
                continue
            rr, cc = np.mgrid[r0:r1, c0:c1]
            x = (cc + 0.5) * FINE_M + self.origin[0]
            y = (rr + 0.5) * FINE_M + self.origin[1]
            s = x * slot.u[0] + y * slot.u[1]
            t = x * slot.v[0] + y * slot.v[1]
            on = (s >= slot.s0) & (s <= slot.s1)
            mask[r0:r1, c0:c1] |= on & (t >= slot.lo) & (t <= slot.hi)
        return mask

    def _round_adds(self, cells, gaps: list[Gap], entries: list[Gap], index) -> float:
        """How much longer walking round the cluster is than walking through it, at worst, between
        the places on its outline (convex hull) nearest two of its entries. Round its outline is
        measured exactly, plus what other walls and covers add on the grid; through on the grid."""
        rows, cols = np.nonzero(cells)
        parts = [np.column_stack([(cols + 0.5) * FINE_M, (rows + 0.5) * FINE_M])]
        for p in sorted({q for g in gaps for q in (g.a, g.b)}):  # the covers its gaps end on
            near = index.near_box((p[0] - TOUCH_M, p[1] - TOUCH_M, p[0] + TOUCH_M, p[1] + TOUCH_M))
            for item in (index.items[n] for n in sorted(near)):
                if item.polygon is not None and any(
                    to_edge(*p, e)[0] <= TOUCH_M for e in item.edges
                ):
                    parts.append(np.array([self._local(q) for q in item.polygon]))
        xy = np.concatenate(parts)
        hull = ConvexHull(xy)
        (x0, y0), (x1, y1) = xy.min(axis=0) - ROUND_M, xy.max(axis=0) + ROUND_M
        r0, c0, r1, c1 = self._cells(x0, y0, x1, y1)
        rr, cc = np.mgrid[r0:r1, c0:c1]
        at = np.stack([(cc - c0 + 0.5) * FINE_M, (rr - r0 + 0.5) * FINE_M], axis=-1)
        corner = np.array([c0 * FINE_M, r0 * FINE_M])
        outline = xy[hull.vertices] - corner
        # every cell a cover inside the outline touches is solid
        edge = hull.equations[:, 2] + hull.equations[:, :2] @ corner
        inside = (at @ hull.equations[:, :2].T + edge <= FINE_M * 0.71).all(axis=-1)
        size = ((c1 - c0) * FINE_M, (r1 - r0) * FINE_M)
        alone = Grid(size, FINE_M, inside)
        solid = Grid(size, FINE_M, self.shut[r0:r1, c0:c1] | inside)
        open_ = Grid(size, FINE_M, self.base[r0:r1, c0:c1])
        starts = sorted({_on_outline(outline, self._local(g.middle) - corner) for g in entries})
        perimeter = _on_outline(outline, None)[0]
        worst = 0.0
        for i, (s, p) in enumerate(starts[:-1]):
            fields = [distance_field(g, p) for g in (alone, solid, open_)]
            for t, q in starts[i + 1 :]:
                stand = [g.nearest_walkable(q) for g in (alone, solid, open_)]
                if None in stand:
                    return np.inf
                bare, real, through = (float(f[c]) for f, c in zip(fields, stand, strict=True))
                round_ = min(abs(t - s), perimeter - abs(t - s)) + max(real - bare, 0.0)
                step = (open_.centres[stand[2]] - q, open_.centres[open_.nearest_walkable(p)] - p)
                worst = max(worst, round_ - through - sum(float(np.hypot(*v)) for v in step))
                if round(worst, 1) > self.detour_m:
                    return worst
        return worst

    def way_through(self, gap: Gap, lane: bool = False) -> bool:
        """`lane`: the gap runs across a lane 2 m or longer, whose end is no nook."""
        sides = self._sides(gap, lane)
        if sides is None:
            return False
        (plus, plus_label), (minus, minus_label) = sides
        if plus_label != minus_label:
            return True  # shutting the narrow gaps cuts ground off
        return self._walk(gap, plus, minus) > self.detour_m

    def _cells(self, x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
        """r0, c0, r1, c1 of the fine cells a window takes in. Its edge is labelled and walked to,
        so an edge on a cell line, give or take float noise, takes in what the exact one does."""
        rows, cols = self.base.shape
        r0, c0 = max(first_cell(y0, FINE_M), 0), max(first_cell(x0, FINE_M), 0)
        return r0, c0, min(end_cell(y1, FINE_M), rows), min(end_cell(x1, FINE_M), cols)

    def _local(self, p) -> tuple[float, float]:
        return p[0] - self.origin[0], p[1] - self.origin[1]

    def _shut(self, blocked: np.ndarray, gap: Gap, at: tuple[float, float] = (0.0, 0.0)) -> None:
        (ax, ay), (bx, by) = self._local(gap.a), self._local(gap.b)
        _mark_capsule(blocked, FINE_M, (ax - at[0], ay - at[1]), (bx - at[0], by - at[1]), SHUT_M)

    def _sides(self, gap: Gap, lane: bool = False):
        """For each side, the floor beside the gap (up to `DEEP_M`, past other shut gaps but not
        past a wall) and the region most of it is in once every narrow gap is shut. None when one
        side has no floor or is a nook: with this gap alone shut (and the seams), floor that lies
        within half its width plus `nook_m` of its middle (a corner of hand-drawn pieces)."""
        reach = gap.width / 2 + self.nook_m
        half = max(reach, gap.width / 2 + DEEP_M) + 3 * FINE_M
        mx, my = self._local(gap.middle)
        r0, c0, r1, c1 = self._cells(mx - half, my - half, mx + half, my + half)
        alone = self.base[r0:r1, c0:c1].copy()
        self._shut(alone, gap, (c0 * FINE_M, r0 * FINE_M))
        regions, _ = ndimage.label(~alone)
        rr, cc = np.mgrid[r0:r1, c0:c1]
        x, y = (cc + 0.5) * FINE_M - mx, (rr + 0.5) * FINE_M - my
        near = np.hypot(x, y)
        far = near > reach + TOL
        far[0, :] = far[-1, :] = far[:, 0] = far[:, -1] = True
        length = hypot(gap.b[0] - gap.a[0], gap.b[1] - gap.a[1])
        dx, dy = (gap.b[0] - gap.a[0]) / length, (gap.b[1] - gap.a[1]) / length
        span = np.abs(x * dx + y * dy) <= gap.width / 2 + FINE_M + TOL
        across = x * -dy + y * dx
        out = []
        for sign in (1, -1):
            out_m = sign * across
            # a centre on the gap's line, give or take float noise, is on neither side
            band = span & (out_m > TOL) & (out_m <= SIDE_M + TOL) & (regions > 0)
            if not band.any():
                return None  # no floor on that side: nothing is passed through
            mine = regions == _dominant(regions[band], near[band])
            if not lane and not (mine & far).any():
                return None  # a nook
            deep = span & (out_m > TOL) & (out_m <= DEEP_M + TOL) & mine & ~self.shut[r0:r1, c0:c1]
            if not deep.any():
                return None
            labels = self.labels[rr[deep], cc[deep]]
            out.append(((rr[deep], cc[deep]), _dominant(labels, near[deep])))
        return out

    def _walk(self, gap: Gap, plus, minus) -> float:
        """The walk from beside the gap's middle on one side to beside it on the other, less the
        step across: the same points whatever the gap's width."""
        mx, my = self._local(gap.middle)
        r0, c0, r1, c1 = self._cells(
            mx - self.reach, my - self.reach, mx + self.reach, my + self.reach
        )
        window = self.shut[r0:r1, c0:c1]
        grid = Grid((window.shape[1] * FINE_M, window.shape[0] * FINE_M), FINE_M, window)
        start, end = (self._nearest(side, (mx, my), (r0, c0)) for side in (plus, minus))
        field = distance_field(grid, start, self.detour_m + 2 * DEEP_M + 1.0)
        walk = float(field[grid.cell_of(end)])
        return walk - hypot(start[0] - end[0], start[1] - end[1])

    @staticmethod
    def _nearest(side, middle, at) -> tuple[float, float]:
        """The centre of the side's cell nearest the gap's middle, in the window at `at`."""
        rows, cols = side
        x, y = (cols + 0.5) * FINE_M, (rows + 0.5) * FINE_M
        apart = np.hypot(x - middle[0], y - middle[1])
        # cells as near as each other give or take float noise: the first one, not the rounding
        tied = np.flatnonzero(apart <= apart.min() + TOL)
        k = int(tied[np.lexsort((cols[tied], rows[tied]))[0]])
        return x[k] - at[1] * FINE_M, y[k] - at[0] * FINE_M


def _dominant(labels: np.ndarray, near: np.ndarray) -> int:
    """The label most cells have; ties go to the one nearest the gap's middle."""
    found = np.unique(labels)
    counts = [(int((labels == n).sum()), -float(near[labels == n].min()), -int(n)) for n in found]
    return -max(counts)[2]


def _clearance(index, point: tuple[float, float], limit: float) -> float:
    """How far from the point to the nearest wall or cover face (at most `limit`)."""
    x, y = point
    pad = limit + 0.4
    best = limit
    for n in index.near_box((x - pad, y - pad, x + pad, y + pad)):
        item = index.items[n]
        best = min([best, *(to_edge(x, y, e)[0] - item.radius for e in item.edges)])
    return best


def _on_outline(outline: np.ndarray, point) -> tuple[float, tuple[float, float]]:
    """How far round the outline (from its first corner) the place nearest the point is, and that
    place; with no point, the outline's length."""
    ends = np.roll(outline, -1, axis=0)
    steps = np.hypot(*(ends - outline).T)
    if point is None:
        return float(steps.sum()), (0.0, 0.0)
    best = None
    for k, (a, b) in enumerate(zip(outline, ends, strict=True)):
        d, fx, fy = to_edge(point[0], point[1], (*a, *b))
        if best is None or d < best[0] - 1e-9:
            along = float(steps[:k].sum()) + float(np.hypot(fx - a[0], fy - a[1]))
            best = (d, round(along, 6), (round(fx, 6), round(fy, 6)))
    return best[1], best[2]


def _on_slot(point: tuple[float, float], slot) -> bool:
    """Does the point lie on the slot's floor, or across one of its ends?"""
    s = point[0] * slot.u[0] + point[1] * slot.u[1]
    t = point[0] * slot.v[0] + point[1] * slot.v[1]
    return slot.s0 - FINE_M <= s <= slot.s1 + FINE_M and slot.lo - FINE_M <= t <= slot.hi + FINE_M


def _under(index, point: tuple[float, float]) -> set[int]:
    """The obstacles the point lies on."""
    x, y = point
    near = index.near_box((x - TOUCH_M, y - TOUCH_M, x + TOUCH_M, y + TOUCH_M))
    return {
        n
        for n in near
        if any(to_edge(x, y, e)[0] <= index.items[n].radius + TOUCH_M for e in index.items[n].edges)
    }
