"""Rule 9: passages wide enough (a way you must pass through is wide enough or closed)."""

from decimal import ROUND_HALF_UP, Decimal
from math import ceil, floor, hypot, radians, sin

import numpy as np
from scipy import ndimage
from scipy.spatial import ConvexHull, QhullError

from app.layout import Layout, Wall
from app.rules.base import RuleContext, RuleResult, rule
from app.rules.border import barrier_lines
from app.rules.gaps import TOUCH_M, Gap, apart, build_index, find_gaps, obstacles, rounded, to_edge
from app.rules.grid import (
    EDGE_TOLERANCE_M,
    Grid,
    _mark_capsule,
    _mark_polygon,
    end_cell,
    first_cell,
    grid_shape,
)
from app.rules.map_area import map_area
from app.rules.passages import across_lanes, at_bends, closed_up, cover_slots, one_per_passage
from app.rules.paths import distance_field
from app.rules.snap import snapped

NAME = "Passages wide enough"
UNIT = "narrow gaps"
FINE_M = 0.1  # the walk test's cell: a 0.5 m passage at any angle still has floor on it
SIDE_M = 0.25  # the floor this close beside a gap says which side it is on (not past a wall)
DEEP_M = 0.5  # and the floor this close is where the walk round starts
SHUT_M = 0.05  # half the thickness of the line that shuts a gap
ROUND_M = 2.0  # a walk round a cluster of covers stays this close to it
TOL = EDGE_TOLERANCE_M
NEAR_M = 0.4  # a pocket this close to `min_width_m` on the grid is measured exactly
WALL_M = 0.4  # side-by-side gaps' ends this close are one opening (strokes that overlap)
ROW_TURN = sin(radians(15))  # and their lines run within 15 degrees of each other
ROW_PAD_M = 0.25  # a marker this close to a row's opening is the row's
BESIDE_M = (0.15, 0.25, 0.35)  # floor this far off a gap's line is right beside it


@rule(9)
def passage_width(ctx: RuleContext) -> RuleResult:
    ctx = _as_drawn(ctx)
    cfg = ctx.section("passage_width")
    min_m = cfg["min_width_m"]
    passages, _ = _passages(ctx)
    where = [(shown(g.where[0]), shown(g.where[1])) for g in passages]
    if not passages:
        text = f"Every passage is at least {min_m:.1f} m wide, or closed."
        return RuleResult(9, NAME, cfg["type"], True, 0.0, 0.0, UNIT, text, where)
    first = rounded(passages[0].width)
    if len(passages) == 1:
        text = f"A passage near ({where[0][0]}, {where[0][1]}) is only {first:.1f} m wide; "
    else:
        text = (
            f"{len(passages)} passages are narrower than {min_m:.1f} m; the narrowest, "
            f"near ({where[0][0]}, {where[0][1]}), is only {first:.1f} m wide; "
        )
    text += f"widen it to at least {min_m:.1f} m or close it with cover or a wall."
    return RuleResult(9, NAME, cfg["type"], False, float(len(passages)), 0.0, UNIT, text, where)


def passage_gaps(ctx: RuleContext) -> list[Gap]:
    """For each passage rule 9 reports, in its order, the counted narrow gap nearest its marker."""
    passages, narrow = _passages(_as_drawn(ctx))
    return [min(narrow, key=lambda g: hypot(*_minus(g.middle, p.where))) for p in passages]


def _passages(ctx: RuleContext) -> tuple[list, list[Gap]]:
    """The passages rule 9 reports, narrowest first, and the narrow gaps it counted."""
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    # Widths are rounded to 0.1 m first so the shown numbers always match the verdict.
    layout, grid, on_map = _held(ctx)
    index = build_index(obstacles(layout))
    gaps = find_gaps(ctx, min_m, index)
    narrow = [g for g in gaps if shut_m <= rounded(g.width) < min_m]
    quiet: frozenset[int] = frozenset()
    if narrow:
        seams = [g for g in gaps if rounded(g.width) < shut_m]
        pairs = side_by_side(narrow, index, shut_m)
        rows = _groups(len(narrow), pairs)
        test = WalkTest(grid, on_map, index, narrow, seams, cfg, pairs)
        test.drop_clusters(narrow, index, min_m, shut_m)
        lanes = across_lanes(narrow, index, min_m, shut_m)
        through = [test.way_through(g, lane) for g, lane in zip(narrow, lanes, strict=True)]
        if any(through):
            shut_in = ShutIn(layout, grid, on_map, seams)
            through = [
                yes and not shut_in.beside(g) for g, yes in zip(narrow, through, strict=True)
            ]
        counted = {rows[k] for k, yes in enumerate(through) if yes}
        # a row of gaps is one opening measured from each stroke: every member goes on together
        members = [k for k in range(len(narrow)) if rows[k] in counted]
        own = [narrow[k] for k in members if through[k]]  # members that are a way through alone
        rows = [rows[k] for k in members]
        narrow = [narrow[k] for k in members]
        bends = [k for k, g in enumerate(narrow) if at_bends(index, g)]
        if bends:  # a shallow bend beside floor nobody walks to is no passage on its own
            reach = Reach(layout)
            lone = {k for k in bends if not reach.walked(narrow[k])}
            # a row is quiet only when every member is
            quiet = frozenset(k for k in lone if all(j in lone for j in _members(rows, rows[k])))
    passages = one_per_passage(narrow, index, min_m, shut_m, quiet)
    if narrow:
        passages = _one_per_row(passages, narrow, rows, own)
    return passages, narrow


def _as_drawn(ctx: RuleContext) -> RuleContext:
    """The context on the layout rounded to 1e-9 m, so float noise reads as the drawing; the same
    context when nothing moves. Rule 9 returns only positions it measures, never the layout's."""
    layout = snapped(ctx.layout)
    return ctx if layout == ctx.layout else RuleContext(layout, ctx.config)


def shown(value: float) -> float:
    """A marker's coordinate to 0.1 m, half up in decimal after snapping off float noise, so an ulp
    never moves it."""
    return float(Decimal(repr(round(value, 9))).quantize(Decimal("0.1"), ROUND_HALF_UP))


def held(ctx: RuleContext) -> Layout:
    """The layout with a wall on every line the invisible barrier holds, so a slit against an open
    edge counts like one against a wall. Its approved fences stay; `obstacles` reads each with the
    wall it lies along."""
    return _held(ctx)[0]


def _held(ctx: RuleContext) -> tuple[Layout, Grid, np.ndarray]:
    """`held`, with the walk grid and map area of the layout without approved fences, where the
    lines are found too: a border fence moves the map area by a few cells and can add a closing."""
    base, grid, on_map = ctx.layout, ctx.grid, ctx.on_map
    if any(c.fence for c in base.covers):
        base = base.model_copy(update={"covers": [c for c in base.covers if not c.fence]})
        grid = Grid.from_layout(base)
        on_map = map_area(base, grid, ctx.config)
    lines = barrier_lines(base, grid, on_map, ctx.config)
    walls = [*ctx.layout.walls, *(Wall(a=a, b=b) for a, b in lines)]
    return ctx.layout.model_copy(update={"walls": walls}), grid, on_map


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


class ShutIn:
    """The floor a spawn can walk to on the map among walls, covers and fences with closed seams
    shut: a gap with floor nobody reaches on one side is no passage. Floor that the walls and the
    map's edge alone shut in counts as reached: a room with a missing door, which rule 10 asks
    about."""

    def __init__(self, layout: Layout, grid: Grid, on_map: np.ndarray, seams: list[Gap]):
        fine = grid_shape(layout.size_m, FINE_M)
        off = np.zeros(fine, bool)  # no way round off the map
        step = round(grid.cell_m / FINE_M)
        up = np.repeat(np.repeat(~on_map, step, axis=0), step, axis=1)[: fine[0], : fine[1]]
        off[: up.shape[0], : up.shape[1]] = up
        bare = layout.model_copy(update={"covers": []})
        # floor past the barrier lines: what touches the map's edge with no spawn in it, once the
        # walls, the barrier lines and every closed seam shut the map in
        g, labels, reached = _floor(bare, off, seams)
        edge = ndimage.binary_dilation(off) | ~np.pad(np.ones((fine[0] - 2, fine[1] - 2), bool), 1)
        past = set(np.unique(labels[edge & ~g.blocked]).tolist()) - reached
        if reached:
            off |= np.isin(labels, sorted(past)) & ~g.blocked
        self.all = _floor(layout, off, seams)
        self.walls = _floor(bare, off, [])

    def beside(self, gap: Gap) -> bool:
        """Does the gap have floor on a side that no spawn reaches but the walls alone let in?"""
        return any(
            not _beside(*self.all, gap, sign) and _beside(*self.walls, gap, sign)
            for sign in (1, -1)
        )


def _floor(layout: Layout, off: np.ndarray, seams: list[Gap]):
    """A 0.1 m grid of the layout cut to the map with `seams` shut, its regions and the regions a
    spawn stands in."""
    blocked = Grid.from_layout(layout, FINE_M).blocked | off
    for gap in seams:
        _mark_capsule(blocked, FINE_M, gap.a, gap.b, SHUT_M)
    grid = Grid(layout.size_m, FINE_M, blocked)
    labels, _ = ndimage.label(~blocked)
    m = layout.markers
    cells = [grid.nearest_walkable(p) for p in (m.spawn_a, m.spawn_b)]
    return grid, labels, {int(labels[c]) for c in cells if c is not None}


def _beside(grid: Grid, labels: np.ndarray, reached: set[int], gap: Gap, sign: int) -> bool:
    """Is any floor cell just beside the gap, on the side `sign` points to, in a reached region?
    Yes when neither spawn stands anywhere or that side has no floor on the grid (it can't tell)."""
    if not reached:
        return True
    length = hypot(gap.b[0] - gap.a[0], gap.b[1] - gap.a[1])
    nx, ny = -(gap.b[1] - gap.a[1]) / length * sign, (gap.b[0] - gap.a[0]) / length * sign
    found = set()
    for t in np.linspace(0.1, 0.9, 9):
        x, y = gap.a[0] + (gap.b[0] - gap.a[0]) * t, gap.a[1] + (gap.b[1] - gap.a[1]) * t
        for out in BESIDE_M:
            cell = grid.cell_of((x + nx * out, y + ny * out))
            if not grid.blocked[cell]:
                found.add(int(labels[cell]))
    return not found or bool(found & reached)


# --- is it a way you must go through ---------------------------------------------------------


class WalkTest:
    """Would shutting every narrow gap cut ground off, or force a walk of more than `detour_m`
    extra around a gap? All are shut together so two narrow doors don't vouch for each other.
    Walked on a fine grid of the exact walls and covers, cut to the map, with seams shut."""

    def __init__(
        self,
        grid: Grid,
        on_map: np.ndarray,
        index,
        narrow: list[Gap],
        seams: list[Gap],
        cfg: dict,
        pairs: list[tuple[int, int]] | None = None,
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
            if index.items[n].polygon is not None:
                _mark_polygon(base, FINE_M, [self._local(p) for p in index.items[n].polygon])
                continue
            for item in index.solids[n]:  # a wall's, its fences too
                for sheet in (base, self.walls):
                    if item.polygon is not None:
                        _mark_polygon(sheet, FINE_M, [self._local(p) for p in item.polygon])
                        continue
                    for e in item.edges:
                        a, b = self._local(e[:2]), self._local(e[2:])
                        _mark_capsule(sheet, FINE_M, a, b, item.radius)
        for gap in seams:
            self._shut(base, gap)
        self.base = base
        self.shut = base.copy()
        for gap in narrow:
            self._shut(self.shut, gap)
        for k, j in pairs or ():  # the floor between side-by-side gaps is their opening's
            g, h = narrow[k], narrow[j]
            near, far = (h.a, h.b) if hypot(*_minus(g.a, h.a)) <= WALL_M else (h.b, h.a)
            _mark_polygon(self.shut, FINE_M, [self._local(p) for p in (g.a, g.b, far, near)])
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
        try:
            hull = ConvexHull(xy)
        except QhullError:  # cells in one row or column: no area, so joggle them
            try:
                hull = ConvexHull(xy, qhull_options="QJ")
            except QhullError:  # one cell and no cover corners: no round to measure, so kept
                return np.inf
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
        (rr, cc), regions, near, along, across = self._around(gap, half)
        span = np.abs(along) <= gap.width / 2 + FINE_M + TOL
        far = near > reach + TOL
        far[0, :] = far[-1, :] = far[:, 0] = far[:, -1] = True
        shut = self.shut[rr, cc]
        out = []
        for sign in (1, -1):
            out_m = sign * across
            # a centre on the gap's line, give or take float noise, is on neither side
            band = span & (out_m > TOL) & (out_m <= SIDE_M + TOL) & (regions > 0)
            if not (band & (np.abs(along) <= gap.width / 2 + TOL)).any():
                return None  # no floor beside it on that side, only round an end's corner
            mine = regions == _dominant(regions[band], near[band])
            if not lane and not (mine & far).any():
                return None  # a nook
            deep = span & (out_m > TOL) & (out_m <= DEEP_M + TOL) & mine & ~shut
            if not deep.any():
                past = self._past(gap, sign, lane)
                if past is None:
                    return None
                out.append(past)
                continue
            labels = self.labels[rr[deep], cc[deep]]
            out.append(((rr[deep], cc[deep]), _dominant(labels, near[deep])))
        return out

    def _past(self, gap: Gap, sign: int, lane: bool):
        """The side's floor past the other gaps' shut lines that cover all of it (side-by-side
        strokes give a row of gaps): from the first free floor straight across on, up to `DEEP_M`
        deep. Only through floor between the gap's ends, so never round a wall or cover; a nook
        as `_sides` tells one, measured from where that floor starts."""
        (rr, cc), regions, near, along, across = self._around(gap, self.reach)
        out_m = sign * across
        side = (regions > 0) & (np.abs(along) <= gap.width / 2 + TOL) & (out_m > TOL)
        parts, _ = ndimage.label(side)
        band = side & (out_m <= SIDE_M + TOL)
        if not band.any():
            return None
        free = (parts == _dominant(parts[band], near[band])) & ~self.shut[rr, cc]
        if not free.any():
            return None
        start = out_m[free].min()
        deep = free & (out_m <= start + DEEP_M + TOL)
        far = np.hypot(along, out_m - start) > gap.width / 2 + self.nook_m + TOL
        far[0, :] = far[-1, :] = far[:, 0] = far[:, -1] = True
        beyond = np.isin(regions, np.unique(regions[deep])) & ~self.shut[rr, cc]
        if not lane and not (beyond & far).any():
            return None
        labels = self.labels[rr[deep], cc[deep]]
        return (rr[deep], cc[deep]), _dominant(labels, near[deep])

    def _around(self, gap: Gap, half: float):
        """The window within `half` of the gap's middle: its cells, the regions with this gap
        alone shut (and the seams), each cell's distance from the middle, and how far along and
        across the gap's line it lies."""
        mx, my = self._local(gap.middle)
        r0, c0, r1, c1 = self._cells(mx - half, my - half, mx + half, my + half)
        alone = self.base[r0:r1, c0:c1].copy()
        self._shut(alone, gap, (c0 * FINE_M, r0 * FINE_M))
        regions, _ = ndimage.label(~alone)
        rr, cc = np.mgrid[r0:r1, c0:c1]
        x, y = (cc + 0.5) * FINE_M - mx, (rr + 0.5) * FINE_M - my
        length = hypot(gap.b[0] - gap.a[0], gap.b[1] - gap.a[1])
        dx, dy = (gap.b[0] - gap.a[0]) / length, (gap.b[1] - gap.a[1]) / length
        return (rr, cc), regions, np.hypot(x, y), x * dx + y * dy, x * -dy + y * dx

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
        step = hypot(start[0] - end[0], start[1] - end[1])  # past a row of gaps, metres apart
        field = distance_field(grid, start, self.detour_m + step + 1.0)
        return float(field[grid.cell_of(end)]) - step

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


def side_by_side(narrow: list[Gap], index, shut_m: float) -> list[tuple[int, int]]:
    """Pairs of gaps that lie side by side across one opening, as a wall drawn as strokes side by
    side gives one gap per stroke: within 15 degrees of parallel, each end within a wall's
    thickness of the other's and both ends about as far apart (not a V), on the same obstacle
    or two that touch or close up, not on the same two (two corners of one cover are no row)."""
    under = [({_owner(index, g.a)}, {_owner(index, g.b)}) for g in narrow]
    out = []
    for k, g in enumerate(narrow):
        for j in range(k + 1, len(narrow)):
            h = narrow[j]
            for flip in (False, True):
                s, t = (h.b, h.a) if flip else (h.a, h.b)
                apart_a, apart_b = hypot(*_minus(g.a, s)), hypot(*_minus(g.b, t))
                if max(apart_a, apart_b) > WALL_M:
                    continue
                if min(apart_a, apart_b) < max(apart_a, apart_b) / 2:
                    break  # a V from one end, not the same opening moved over
                u, v = _minus(g.b, g.a), _minus(t, s)
                cross = abs(u[0] * v[1] - u[1] * v[0]) / (hypot(*u) * hypot(*v))
                ends = under[j][::-1] if flip else under[j]
                pairs = list(zip(under[k], ends, strict=True))
                if (
                    cross <= ROW_TURN
                    and all(_joined(index, m, n, shut_m) for m, n in pairs)
                    and any(m != n for m, n in pairs)
                ):
                    out.append((k, j))
                break
    return out


def _joined(index, mine: set[int], theirs: set[int], shut_m: float) -> bool:
    """Do the two sets share an obstacle, or hold two that touch or close up?"""
    return bool(mine & theirs) or any(
        rounded(apart(index.items[n], index.items[m])) < shut_m for n in mine for m in theirs
    )


def _members(rows: list[int], row: int) -> list[int]:
    return [k for k, r in enumerate(rows) if r == row]


def _one_per_row(passages: list, narrow: list[Gap], rows: list[int], own: list[Gap]) -> list:
    """At most one marker in each row's opening (the area its members span): the one on a member
    that is a way through alone, else the narrowest."""
    rows_of = []
    for passage in passages:
        rows_of.append(
            next(
                (
                    r
                    for r in sorted(set(rows))
                    if len(_members(rows, r)) > 1 and _in_row(passage.where, narrow, rows, r)
                ),
                None,
            )
        )

    def off(passage) -> float:
        return min(hypot(*_minus(passage.where, g.middle)) for g in own) if own else 0.0

    best: dict[int, int] = {}
    for k, row in enumerate(rows_of):  # narrowest first, so a tie keeps the narrowest
        if row is None:
            continue
        if row not in best or off(passages[k]) < off(passages[best[row]]) - TOL:
            best[row] = k
    return [p for k, p in enumerate(passages) if rows_of[k] is None or best[rows_of[k]] == k]


def _in_row(point: tuple[float, float], narrow: list[Gap], rows: list[int], row: int) -> bool:
    """Does the point lie within `ROW_PAD_M` of the polygon round a row's members' ends?"""
    ends = np.array([p for k in _members(rows, row) for p in (narrow[k].a, narrow[k].b)])
    try:
        hull = ConvexHull(ends)
    except QhullError:  # members in one line: no area, so joggle them
        hull = ConvexHull(ends, qhull_options="QJ")
    return bool((hull.equations[:, :2] @ np.array(point) + hull.equations[:, 2] <= ROW_PAD_M).all())


def _owner(index, point: tuple[float, float]) -> int:
    """The obstacle whose face the point lies on (the nearest face)."""
    x, y = point
    near = index.near_box((x - TOUCH_M, y - TOUCH_M, x + TOUCH_M, y + TOUCH_M))
    items = index.items
    face = lambda n: min(to_edge(x, y, e)[0] for e in items[n].edges) - items[n].radius  # noqa: E731
    return min(sorted(near), key=face, default=-1)


def _groups(count: int, pairs: list[tuple[int, int]]) -> list[int]:
    """For each of `count` items, the smallest item joined to it through `pairs`."""
    group = list(range(count))

    def root(n: int) -> int:
        while group[n] != n:
            n = group[n]
        return n

    for k, j in pairs:
        a, b = sorted((root(k), root(j)))
        group[b] = a
    return [root(n) for n in range(count)]


def _minus(p, q) -> tuple[float, float]:
    return p[0] - q[0], p[1] - q[1]


def _under(index, point: tuple[float, float]) -> set[int]:
    """The obstacles the point lies on."""
    x, y = point
    near = index.near_box((x - TOUCH_M, y - TOUCH_M, x + TOUCH_M, y + TOUCH_M))
    return {
        n
        for n in near
        if any(to_edge(x, y, e)[0] <= index.items[n].radius + TOUCH_M for e in index.items[n].edges)
    }
