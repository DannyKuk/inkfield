"""Validate a fix before any bot plays it; the first broken step is the one-line reason."""

from math import hypot

from app.fixes.actions import ActionRefused, FixAction, apply_actions, check_round
from app.fixes.config import load_config
from app.layout import Cover, Layout, Point, Wall
from app.rules.base import RuleContext, RuleResult, check, load_rules
from app.rules.grid import WALL_THICKNESS_M, Grid, point_in_polygon
from app.rules.map_area import map_area

_CFG = load_config()["validation"]
MARKER_NAMES = {"spawn_a": "spawn A", "spawn_b": "spawn B", "objective": "X"}
_EPS = 1e-6
_ON_WALL_M = 0.05  # a wall end this close to an old wall's line is a piece of that wall


def validate(
    before: Layout,
    round_no: int,
    actions: list[FixAction],
    before_results: list[RuleResult] | None = None,
) -> Layout:
    """The layout after the actions, or ActionRefused with the first failing step's reason."""
    check_round(before, round_no, actions)
    after = apply_actions(before, round_no, actions)  # refuses points outside size_m
    check_change(before, after, before_results)
    return after


def check_change(
    before: Layout, after: Layout, before_results: list[RuleResult] | None = None
) -> None:
    """Steps 2-6 on what changed between two layouts; `before_results` saves a rules run."""
    _check_on_map(before, after)
    _check_new_walls(before, after)
    _check_move_cap(before, after)
    _check_clearance(before, after)
    _check_keep_out(before, after)
    _check_no_regression(before, after, before_results)


def _m(value: float) -> str:
    """Metres with up to two decimals, so 1.96 never prints as the 2 it misses."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _moved_markers(before: Layout, after: Layout) -> list[tuple[str, Point, Point]]:
    return [
        (key, getattr(before.markers, key), getattr(after.markers, key))
        for key in MARKER_NAMES
        if getattr(before.markers, key) != getattr(after.markers, key)
    ]


def _check_on_map(before: Layout, after: Layout) -> None:
    moved = _moved_markers(before, after)
    if not moved or not before.outside:
        return
    grid = Grid.from_layout(before)
    answers = [grid.cell_of(p) for p in before.outside]
    for key, _, to in moved:
        # Ground cut off from every marker is outside; a marker standing on it joins it to the map.
        one_moved = before.model_copy(
            update={"markers": before.markers.model_copy(update={key: to})}
        )
        on_map = map_area(one_moved, grid)
        if any(on_map[cell] for cell in answers):
            raise ActionRefused(
                f"{MARKER_NAMES[key]} at {to} stands on ground called outside the map"
            )


def _point_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2, 0), 1)
    return hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _wall_gap(p: Point, wall: Wall) -> float:
    """Distance from a point to the wall's face; 0 inside the wall."""
    return max(_point_segment(p, wall.a, wall.b) - WALL_THICKNESS_M / 2, 0.0)


def _cover_gap(p: Point, cover: Cover) -> float:
    """Distance from a point to the cover's edge; 0 inside the cover."""
    pts = cover.points
    if point_in_polygon(p[0], p[1], pts):
        return 0.0
    return min(_point_segment(p, pts[i - 1], pts[i]) for i in range(len(pts)))


def _changed_covers(before: Layout, after: Layout) -> list[int]:
    """Indices in `after` of added, moved or resized covers (a new height alone doesn't count)."""
    old = [c.points for c in before.covers]
    return [i for i, c in enumerate(after.covers) if c.points not in old]


def _on_old_wall(wall: Wall, before: Layout) -> bool:
    """A piece left by shortening a wall or opening a gap lies on the wall it came from."""
    return any(
        _point_segment(wall.a, w.a, w.b) <= _ON_WALL_M
        and _point_segment(wall.b, w.a, w.b) <= _ON_WALL_M
        for w in before.walls
    )


def _new_walls(before: Layout, after: Layout) -> list[int]:
    return [i for i, w in enumerate(after.walls) if not _on_old_wall(w, before)]


def _check_new_walls(before: Layout, after: Layout) -> None:
    lo, hi = _CFG["min_wall_m"], _CFG["max_wall_m"]
    for i in _new_walls(before, after):
        wall = after.walls[i]
        length = hypot(wall.b[0] - wall.a[0], wall.b[1] - wall.a[1])
        if not lo - _EPS <= length <= hi + _EPS:
            raise ActionRefused(
                f"wall {i} is {_m(length)} m long; a new wall is {_m(lo)} to {_m(hi)} m"
            )


def _box_centre(points: list[Point]) -> Point:
    xs, ys = zip(*points, strict=True)
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def _check_move_cap(before: Layout, after: Layout) -> None:
    share = _CFG["move_cap_fraction"]
    cap = share * max(before.size_m)
    why = f"a move is at most {_m(cap)} m ({_m(100 * share)}% of the longest side)"
    for key, frm, to in _moved_markers(before, after):
        if (d := hypot(to[0] - frm[0], to[1] - frm[1])) > cap + _EPS:
            raise ActionRefused(f"{MARKER_NAMES[key]} moves {_m(d)} m; {why}")
    # Covers whose outline changed pair up in order; an added cover has no partner.
    new = [c.points for c in after.covers]
    gone = [c.points for c in before.covers if c.points not in new]
    for i, old in zip(_changed_covers(before, after), gone, strict=False):
        (x0, y0), (x1, y1) = _box_centre(old), _box_centre(after.covers[i].points)
        if (d := hypot(x1 - x0, y1 - y0)) > cap + _EPS:
            raise ActionRefused(f"cover {i} moves {_m(d)} m; {why}")


def _nearest_shape(p: Point, layout: Layout) -> tuple[float, str]:
    gaps = [(_wall_gap(p, w), f"wall {i}") for i, w in enumerate(layout.walls)]
    gaps += [(_cover_gap(p, c), f"cover {i}") for i, c in enumerate(layout.covers)]
    return min(gaps, default=(float("inf"), ""))


def _check_clearance(before: Layout, after: Layout) -> None:
    need = _CFG["marker_clearance_m"]
    for key, _, to in _moved_markers(before, after):
        gap, shape = _nearest_shape(to, after)
        if gap <= 0:
            raise ActionRefused(f"{MARKER_NAMES[key]} stands on {shape}")
        if gap < need - _EPS:
            raise ActionRefused(
                f"{MARKER_NAMES[key]} is {_m(gap)} m from {shape}; "
                f"a moved spawn or X needs {_m(need)} m"
            )


def _check_keep_out(before: Layout, after: Layout) -> None:
    need = _CFG["keep_out_m"]
    shapes = [(f"cover {i}", after.covers[i], _cover_gap) for i in _changed_covers(before, after)]
    shapes += [(f"wall {i}", after.walls[i], _wall_gap) for i in _new_walls(before, after)]
    for name, shape, gap_of in shapes:
        for key in MARKER_NAMES:
            gap = gap_of(getattr(after.markers, key), shape)
            if gap < need - _EPS:
                raise ActionRefused(
                    f"changed {name} is {_m(gap)} m from {MARKER_NAMES[key]}; "
                    f"changed cover and walls stay {_m(need)} m from each spawn and X"
                )


def _check_no_regression(
    before: Layout, after: Layout, before_results: list[RuleResult] | None
) -> None:
    ctx = RuleContext(after)
    for team, route in ctx.main_routes.items():
        if route is None:
            raise ActionRefused(f"spawn {team} can't walk to X after the change")
    passed = {r.id for r in (before_results or check(before)) if r.kind == "must" and r.passed}
    for fn in load_rules().values():
        result = fn(ctx)
        if result.id in passed and not result.passed:
            explanation = " ".join(result.explanation.split())
            raise ActionRefused(
                f"rule {result.id} ({result.name}) passed before and fails after: {explanation}"
            )
