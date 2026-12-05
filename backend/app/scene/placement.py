"""Where a prop may stand: code decides from the final layout, the model only proposes."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import binary_dilation

from app.bots import Arena
from app.fixes.fence_gaps import standing
from app.layout import Layout
from app.rules.border import open_edges
from app.rules.config import Config, load_config
from app.rules.grid import Grid, point_in_polygon
from app.rules.map_area import map_area, open_gaps
from app.rules.paths import components
from app.rules.sight import Sight
from app.scene.generators import _Params
from app.scene.props import PROPS, lamp_detail, reach_m
from app.scene.themes import THEMES, Theme

CLEAR_M = 0.3  # a visible gap, so a prop never reads as part of a wall or cover
OPENING_CLEAR_M = 3.0  # open ground a player sees through an opening
TALL_M = 1.0  # sight passes over anything up to the low-cover height
SAMPLE_GAP_M = 0.75  # footprint samples for sight: rings this far apart, points this far apart

REASONS = {
    "off_floor": "It would stick out past the floor round the map.",
    "near_wall": f"It would stand within {CLEAR_M} m of a wall.",
    "near_cover": f"It would stand on cover or within {CLEAR_M} m of it.",
    "near_gap": f"It would stand within {CLEAR_M} m of an open gap in the outline.",
    "walk_ground": "It would stand on ground players walk on.",
    "tall_near_opening": (
        f"It is taller than {TALL_M:g} m and would stand within {OPENING_CLEAR_M:g} m "
        "of an opening in the outline."
    ),
    "blocks_sight": f"It is taller than {TALL_M:g} m and would block a line of sight on the map.",
}
ALLOWED = "It may stand here."


@dataclass(frozen=True)
class Verdict:
    reason: str | None  # one of REASONS; None when the prop may stand there
    text: str

    @property
    def allowed(self) -> bool:
        return self.reason is None


def prop_top_m(name: str, p: _Params, theme: Theme) -> float:
    """The prop's highest point, from its params."""
    if name == "crate":
        return {"plain": p.size, "banded": p.size + 0.02, "stacked": 1.7 * p.size}[p.variant]
    if name == "barrel":
        return p.height
    if name == "sandbag_stack":
        return p.layers * theme.props.sandbag_size_m[2]
    if name == "lamp":
        return p.height + (0.15 if p.variant == "post" else 0.03) * lamp_detail(p.height)
    if name == "rock":
        return {"boulder": 0.88, "slab": 0.35, "cluster": 0.6}[p.variant] * p.radius
    raise ValueError(f"Unknown prop {name!r}")


class Placement:
    """The ground of one final layout, built once (about a second); `check` each prop call."""

    def __init__(
        self, layout: Layout, theme: Theme | str | None = None, config: Config | None = None
    ):
        if not isinstance(theme, Theme):
            theme = THEMES[theme or layout.theme or "industrial"]
        config = config or load_config()
        self.layout, self.theme = layout, theme
        self.size = layout.size_m
        base = Grid.from_layout(layout)
        on_map = map_area(layout, base, config)
        arena = Arena(layout, config)
        labels, _ = components(arena.grid)
        starts = {labels[c] for c in (arena.spawn["A"], arena.spawn["B"], arena.x)} - {-1}
        walk = np.isin(labels, list(starts))
        self._walk = _boxes(base, walk)
        # off the map and free on the walk grid, beyond the sheet too
        open_off = np.pad(~on_map & ~base.blocked, 1, constant_values=True)
        beside = binary_dilation(open_off, np.ones((3, 3), bool))[1:-1, 1:-1]
        self._bare = _boxes(base, walk & beside)
        self._walls = _wall_boxes(layout, theme)
        self._covers = [np.asarray(c.points, float) for c in layout.covers]
        self._gaps = _gap_ends(layout, base, on_map, config)
        edges = [seg for e in open_edges(layout, config) for seg in e.segments]
        self._edges = (
            (np.array([a for a, _ in edges], float), np.array([b for _, b in edges], float))
            if edges
            else None
        )
        m = layout.markers
        stands = [base.standing_point(p) for p in (m.spawn_a, m.spawn_b, m.objective)]
        stands = np.array([s for s in stands if s is not None], float).reshape(-1, 2)
        self._seen_from = np.concatenate([base.centres[walk], stands])  # points of walk ground
        self._sight = Sight.exact(layout)

    def check(self, name: str, params: dict | _Params) -> Verdict:
        """Refuse with the first rule the prop breaks, in order; else allow."""
        if name not in PROPS:
            raise ValueError(f"Unknown prop {name!r}; choose one of {sorted(PROPS)}")
        model = PROPS[name].params
        p = params if isinstance(params, model) else model.model_validate(params)
        reason = self._reason(
            reach_m(name, p.model_dump()), (p.x, p.y), prop_top_m(name, p, self.theme)
        )
        return Verdict(reason, REASONS[reason] if reason else ALLOWED)

    def _reason(self, reach: float, c: tuple[float, float], top: float) -> str | None:
        m, (width, depth) = self.theme.floor_margin_m, self.size
        x, y = c
        if x - reach < -m or y - reach < -m or x + reach > width + m or y + reach > depth + m:
            return "off_floor"
        if self._walls is not None and _to_walls(c, *self._walls) < reach + CLEAR_M:
            return "near_wall"
        if any(_to_polygon(c, poly) < reach + CLEAR_M for poly in self._covers):
            return "near_cover"
        if self._gaps is not None and _to_segments(c, *self._gaps).min() < reach + CLEAR_M:
            return "near_gap"
        if _to_boxes(c, self._walk).min(initial=math.inf) < reach:
            return "walk_ground"
        if top <= TALL_M:
            return None
        near = reach + OPENING_CLEAR_M
        if (
            _to_boxes(c, self._bare).min(initial=math.inf) < near
            or (self._gaps is not None and _to_segments(c, *self._gaps).min() < near)
            or (self._edges is not None and _to_segments(c, *self._edges).min() < near)
        ):
            return "tall_near_opening"
        if self._blocks_sight(c, reach):
            return "blocks_sight"
        return None

    def _blocks_sight(self, c: tuple[float, float], reach: float) -> bool:
        """Do two points of walk ground see each other along a line through the footprint?"""
        pts = self._seen_from
        if not len(pts):
            return False
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        if (np.asarray(c) < lo - reach).any() or (np.asarray(c) > hi + reach).any():
            return False  # no line between walk points comes near
        samples = _footprint_samples(c, reach)
        seen = np.zeros(len(pts), bool)
        for s in samples:
            seen |= self._sight.visible_from(s, pts)
        cand = pts[seen]
        for i, p in enumerate(cand[:-1]):
            rest = cand[i + 1 :]
            across = rest[_to_segments(c, np.broadcast_to(p, rest.shape), rest) < reach]
            if len(across) and self._sight.visible_from((float(p[0]), float(p[1])), across).any():
                return True
        return False


def _footprint_samples(c: tuple[float, float], reach: float) -> list[tuple[float, float]]:
    """The centre and rings out to the edge, SAMPLE_GAP_M apart along and across the rings."""
    radii = [*np.arange(SAMPLE_GAP_M, reach, SAMPLE_GAP_M), reach]
    out = [c]
    for r in radii:
        n = max(6, math.ceil(2 * math.pi * r / SAMPLE_GAP_M))
        out += [
            (c[0] + r * math.cos(a), c[1] + r * math.sin(a))
            for a in np.linspace(0, 2 * math.pi, n, endpoint=False)
        ]
    return out


def check_placement(
    layout: Layout, name: str, params: dict | _Params, theme: Theme | str | None = None
) -> Verdict:
    """One prop call against a layout; build a `Placement` to check many."""
    return Placement(layout, theme).check(name, params)


def _boxes(grid: Grid, mask: np.ndarray) -> np.ndarray:
    """(n, 4) x0, y0, x1, y1 of the cells in a mask."""
    rows, cols = np.nonzero(mask)
    s = grid.cell_m
    return np.stack([cols * s, rows * s, (cols + 1) * s, (rows + 1) * s], axis=1).astype(float)


def _to_boxes(c: tuple[float, float], boxes: np.ndarray) -> np.ndarray:
    dx = np.maximum(np.maximum(boxes[:, 0] - c[0], c[0] - boxes[:, 2]), 0)
    dy = np.maximum(np.maximum(boxes[:, 1] - c[1], c[1] - boxes[:, 3]), 0)
    return np.hypot(dx, dy)


def _wall_boxes(layout: Layout, theme: Theme) -> tuple[np.ndarray, ...] | None:
    """Each wall as the scene builds it: middle, direction, half length and half width."""
    walls = [(w.a, w.b) for w in layout.walls if math.dist(w.a, w.b) >= 0.05]  # as `wall` skips
    if not walls:
        return None
    a, b = np.array([w[0] for w in walls], float), np.array([w[1] for w in walls], float)
    length = np.hypot(*(b - a).T)
    u = (b - a) / length[:, None]
    half_len = length / 2 + theme.wall_thickness_m / 2
    half_width = (theme.wall_thickness_m + theme.wall_rail_overhang_m) / 2
    return (a + b) / 2, u, half_len, np.full(len(walls), half_width)


def _to_walls(c, mid, u, half_len, half_width) -> float:
    d = np.asarray(c) - mid
    along = np.abs((d * u).sum(axis=1)) - half_len
    across = np.abs(d[:, 0] * u[:, 1] - d[:, 1] * u[:, 0]) - half_width
    return float(np.hypot(np.maximum(along, 0), np.maximum(across, 0)).min())


def _to_polygon(c: tuple[float, float], poly: np.ndarray) -> float:
    """0 inside the polygon, else the distance to its outline."""
    if point_in_polygon(np.array(c[0]), np.array(c[1]), poly.tolist()):
        return 0.0
    return float(_to_segments(c, poly, np.roll(poly, 1, axis=0)).min())


def _to_segments(c, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distance from a point to each segment a[i]-b[i]."""
    p = np.asarray(c, float)
    d = b - a
    length2 = (d**2).sum(axis=1)
    t = np.clip(((p - a) * d).sum(axis=1) / np.where(length2 == 0, 1, length2), 0, 1)
    return np.hypot(*(p - a - t[:, None] * d).T)


def _gap_ends(
    layout: Layout, grid: Grid, on_map: np.ndarray, config: Config
) -> tuple[np.ndarray, np.ndarray] | None:
    """Open gaps in the outline as segment ends; None when there are none."""
    max_gap_m = config["map_area"]["max_gap_m"]
    gaps = standing(open_gaps(layout, grid, ~on_map, max_gap_m), layout, config)
    if not gaps:
        return None
    return np.array([g[0] for g in gaps], float), np.array([g[1] for g in gaps], float)
