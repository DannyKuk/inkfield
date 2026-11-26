"""Rule 9: passages wide enough (a way you must pass through is wide enough or closed)."""

from math import ceil, floor, hypot

import numpy as np
from scipy import ndimage

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.gaps import Gap, build_index, find_gaps, obstacles
from app.rules.grid import Grid, _mark_capsule, _mark_polygon
from app.rules.passages import across_lanes, one_per_passage
from app.rules.paths import distance_field

NAME = "Passages wide enough"
UNIT = "narrow gaps"
FINE_M = 0.1  # the walk test's cell: a 0.5 m passage at any angle still has floor on it
SIDE_M = 0.25  # the floor this close beside a gap says which side it is on (not past a wall)
DEEP_M = 0.5  # and the floor this close is where the walk round starts
SHUT_M = 0.05  # half the thickness of the line that shuts a gap


@rule(9)
def passage_width(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    # Widths are rounded to 0.1 m first so the shown numbers always match the verdict.
    index = build_index(obstacles(ctx))
    gaps = find_gaps(ctx, min_m, index)
    narrow = [g for g in gaps if shut_m <= round(g.width, 1) < min_m]
    if narrow:
        seams = [g for g in gaps if round(g.width, 1) < shut_m]
        test = WalkTest(ctx, index, narrow, seams, cfg)
        lanes = across_lanes(narrow, index, min_m, shut_m)
        narrow = sorted(
            (g for g, lane in zip(narrow, lanes, strict=True) if test.way_through(g, lane)),
            key=lambda g: g.width,
        )
    passages = one_per_passage(narrow, index, min_m, shut_m)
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


# --- is it a way you must go through ---------------------------------------------------------


class WalkTest:
    """Would shutting every narrow gap cut ground off, or force a walk of more than `detour_m`
    extra around a gap? All are shut together so two narrow doors don't vouch for each other.
    Walked on a fine grid of the exact walls and covers, cut to the map, with seams shut."""

    def __init__(self, ctx: RuleContext, index, narrow: list[Gap], seams: list[Gap], cfg: dict):
        self.detour_m, self.nook_m = cfg["detour_m"], cfg["nook_m"]
        self.reach = self.detour_m / 2 + DEEP_M + 1.0  # a walk round a gap stays this close
        coarse = ctx.grid.cell_m
        step = round(coarse / FINE_M)
        xs = [g.middle[0] for g in narrow]
        ys = [g.middle[1] for g in narrow]
        rows, cols = ctx.grid.shape
        # the area the tests can reach, on whole coarse cells so the map's outline lines up
        cr0 = max(floor((min(ys) - self.reach) / coarse), 0)
        cr1 = min(ceil((max(ys) + self.reach) / coarse), rows)
        cc0 = max(floor((min(xs) - self.reach) / coarse), 0)
        cc1 = min(ceil((max(xs) + self.reach) / coarse), cols)
        self.origin = (cc0 * coarse, cr0 * coarse)
        on_map, blocked = ctx.on_map[cr0:cr1, cc0:cc1], ctx.grid.blocked[cr0:cr1, cc0:cc1]
        up = lambda m: np.repeat(np.repeat(m, step, axis=0), step, axis=1)  # noqa: E731
        base = up(~on_map & ~blocked)
        # open floor away from the map's edge: a free cell with the map all round it
        whole = ndimage.binary_erosion(np.pad(on_map, 1, constant_values=True), np.ones((3, 3)))
        open_floor = up(whole[1:-1, 1:-1] & ~blocked)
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
                    _mark_capsule(base, FINE_M, self._local(e[:2]), self._local(e[2:]), item.radius)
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

    def way_through(self, gap: Gap, lane: bool = False) -> bool:
        """`lane`: the gap runs across a lane 2 m or longer, whose end is no nook."""
        sides = self._sides(gap, lane)
        if sides is None:
            return False
        (plus, plus_label), (minus, minus_label) = sides
        if plus_label != minus_label:
            return True  # shutting the narrow gaps cuts ground off
        return self._walk(gap, plus, minus) > self.detour_m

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
        rows, cols = self.base.shape
        r0, c0 = max(floor((my - half) / FINE_M), 0), max(floor((mx - half) / FINE_M), 0)
        r1, c1 = min(ceil((my + half) / FINE_M), rows), min(ceil((mx + half) / FINE_M), cols)
        alone = self.base[r0:r1, c0:c1].copy()
        self._shut(alone, gap, (c0 * FINE_M, r0 * FINE_M))
        regions, _ = ndimage.label(~alone)
        rr, cc = np.mgrid[r0:r1, c0:c1]
        x, y = (cc + 0.5) * FINE_M - mx, (rr + 0.5) * FINE_M - my
        near = np.hypot(x, y)
        far = near > reach
        far[0, :] = far[-1, :] = far[:, 0] = far[:, -1] = True
        length = hypot(gap.b[0] - gap.a[0], gap.b[1] - gap.a[1])
        dx, dy = (gap.b[0] - gap.a[0]) / length, (gap.b[1] - gap.a[1]) / length
        span = np.abs(x * dx + y * dy) <= gap.width / 2 + FINE_M
        across = x * -dy + y * dx
        out = []
        for sign in (1, -1):
            out_m = sign * across
            band = span & (out_m > 0) & (out_m <= SIDE_M) & (regions > 0)
            if not band.any():
                return None  # no floor on that side: nothing is passed through
            mine = regions == _dominant(regions[band], near[band])
            if not lane and not (mine & far).any():
                return None  # a nook
            deep = span & (out_m > 0) & (out_m <= DEEP_M) & mine & ~self.shut[r0:r1, c0:c1]
            if not deep.any():
                return None
            labels = self.labels[rr[deep], cc[deep]]
            out.append(((rr[deep], cc[deep]), _dominant(labels, near[deep])))
        return out

    def _walk(self, gap: Gap, plus, minus) -> float:
        """The walk from beside the gap's middle on one side to beside it on the other, less the
        step across: the same points whatever the gap's width."""
        mx, my = self._local(gap.middle)
        r0 = max(floor((my - self.reach) / FINE_M), 0)
        c0 = max(floor((mx - self.reach) / FINE_M), 0)
        r1, c1 = ceil((my + self.reach) / FINE_M), ceil((mx + self.reach) / FINE_M)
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
        k = int(np.lexsort((cols, rows, np.hypot(x - middle[0], y - middle[1])))[0])
        return x[k] - at[1] * FINE_M, y[k] - at[0] * FINE_M


def _dominant(labels: np.ndarray, near: np.ndarray) -> int:
    """The label most cells have; ties go to the one nearest the gap's middle."""
    found = np.unique(labels)
    counts = [(int((labels == n).sum()), -float(near[labels == n].min()), -int(n)) for n in found]
    return -max(counts)[2]
