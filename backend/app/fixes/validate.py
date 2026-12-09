"""Validate a fix before any bot plays it; the first broken step is the one-line reason."""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from functools import lru_cache
from math import hypot, isfinite

import numpy as np

from app.agent.edit import lost, taken, uncovered, within
from app.fixes.actions import (
    ActionRefused,
    FixAction,
    apply_actions,
    check_round,
    removed_covers,
)
from app.fixes.config import load_config
from app.fixes.overlap import TOUCH_M, how_wall_meets, over_touch, strip, thickness
from app.layout import Cover, Layout, Point, Wall
from app.rules.base import RuleContext, RuleResult, check, load_rules
from app.rules.grid import WALL_THICKNESS_M, Grid, point_in_polygon
from app.rules.map_area import map_area
from app.rules.paths import walk_distance

_CFG = load_config()["validation"]
# Must rules whose number can get worse: id -> (`worse_by` key, +1 when bigger is worse).
_WORSE = {
    1: ("spawn_distance", -1),
    3: ("spawn_camping", -1),
    5: ("objective_hidden", 1),
    9: ("passage_width", 1),
    10: ("sealed_areas", 1),
}
MARKER_NAMES = {"spawn_a": "spawn A", "spawn_b": "spawn B", "objective": "X"}
_EPS = 1e-6
_ON_WALL_M = 0.05  # a wall end this close to an old wall's line is a piece of that wall
_GROWS = "the change would take ground off the map beyond what was called outside"
_BACK = "the change would bring ground called outside back onto the map"
_CLOSED = "the change would close off ground called outside the map"
_OUTSIDE = "it would change which ground counts as outside the map, as you answered"


class SpotRefused(ActionRefused):
    """A moved spawn or X on or too near a wall or cover, or a changed shape too near a marker."""

    def __init__(
        self,
        message: str,
        kind: str,  # "on", "clearance" or "keep_out"
        need: float,
        *,
        marker: str,
        name: str,  # what the spot keeps away from: "wall 8", "cover 1", "spawn B"
        shape: Wall | Cover | None = None,  # a new shape refused for keep-out; else None
        plain: str | None = None,
    ):
        super().__init__(message, kind, plain)
        self.kind, self.need, self.marker, self.name, self.shape = kind, need, marker, name, shape

    def __reduce__(self):
        # A pool worker sends it back pickled; by default __init__ would get the message only.
        fields = {
            "marker": self.marker,
            "name": self.name,
            "shape": self.shape,
            "plain": self.plain,
        }
        return _spot_refused, (str(self), self.kind, self.need, fields)


def _spot_refused(message: str, kind: str, need: float, fields: dict) -> SpotRefused:
    return SpotRefused(message, kind, need, **fields)


def validate(
    before: Layout,
    round_no: int,
    actions: list[FixAction],
    before_results: list[RuleResult] | None = None,
) -> Layout:
    """The layout after the actions, or ActionRefused with the first failing step's reason."""
    return validated(before, round_no, actions, before_results)[0]


def validated(
    before: Layout,
    round_no: int,
    actions: list[FixAction],
    before_results: list[RuleResult] | None = None,
    check: Callable[..., list[RuleResult]] | None = None,
) -> tuple[Layout, list[RuleResult]]:
    """`validate`, with the rules' results on the layout after (as `check` gives them).

    `check` stands in for `check_change`, e.g. one that reads results already worked out."""
    check_round(before, round_no, actions)
    after = apply_actions(before, round_no, actions)  # refuses points outside size_m
    removed = removed_covers(actions)
    return after, (check or check_change)(before, after, before_results, removed=removed)


def check_change(
    before: Layout,
    after: Layout,
    before_results: list[RuleResult] | None = None,
    asked: Layout | None = None,
    removed: Collection[int] | None = None,
    *,
    overlaps: bool = True,
) -> list[RuleResult]:
    """Steps 2-6 on what changed between two layouts; `before_results` saves a rules run.

    `asked` is the map the `outside` questions were asked on (`before` by default); `removed` and
    `overlaps` as in `check_spots`. Returns the rules' results on `after`, as `check` gives them."""
    check_spots(before, after, asked, removed, overlaps=overlaps)
    return check_no_regression(before, after, before_results)


def check_spots(
    before: Layout,
    after: Layout,
    asked: Layout | None = None,
    removed: Collection[int] | None = None,
    *,
    overlaps: bool = True,
) -> None:
    """Steps 2-5 and the `outside` answers: every check but the rules run.

    `removed`: the indices of the covers the change removed (`removed_covers`), so each cover
    kept is checked against its own outline before; None, for a change made another way, pairs
    covers by outline. `overlaps`: False for code's own gap fillers and `rule_check`."""
    grid = Grid.from_layout(before)
    covers = _cover_shapes(before, after, removed)
    _check_called_outside(before, after, grid)
    _check_move_cap(before, after, covers)
    _check_on_map(before, after, grid)
    _check_clearance(before, after, covers)
    _check_keep_out(before, after, covers)
    if overlaps:
        _check_overlaps(before, after, covers)
    asked = before if asked is None else asked
    _check_outside_answers(before, after, asked)
    _check_answered_ground_stays_off(before, after, asked, grid)
    _check_answers_name_ground(before, after, asked)


def _m(value: float) -> str:
    """Metres with up to two decimals, so 1.96 never prints as the 2 it misses."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _moved_markers(before: Layout, after: Layout) -> list[tuple[str, Point, Point]]:
    return [
        (key, getattr(before.markers, key), getattr(after.markers, key))
        for key in MARKER_NAMES
        if getattr(before.markers, key) != getattr(after.markers, key)
    ]


def _check_called_outside(before: Layout, after: Layout, grid: Grid) -> None:
    moved = _moved_markers(before, after)
    if not moved or not before.outside:
        return
    answers = [grid.cell_of(p) for p in before.outside]
    for key, _, to in moved:
        # Ground cut off from every marker is outside; a marker standing on it joins it to the map.
        one_moved = before.model_copy(
            update={"markers": before.markers.model_copy(update={key: to})}
        )
        on_map = map_area(one_moved, grid)
        if any(on_map[cell] for cell in answers):
            raise ActionRefused(
                f"{MARKER_NAMES[key]} at {to} stands on ground called outside the map",
                "off_map",
                f"{MARKER_NAMES[key]} would stand on ground you called outside the map",
            )


def _check_outside_answers(before: Layout, after: Layout, asked: Layout) -> None:
    """Each `outside` answer, alone and together, names no ground beyond what it named on `asked`,
    the map the questions were asked on, measured as an editor save measures it. Ground `before`
    already took beyond that is not the change's doing, so it is allowed too."""
    if not after.outside:
        return
    open_after = uncovered(after)
    named, had = _named(asked.model_dump_json()), _named(before.model_dump_json())
    for point in after.outside:
        now = taken(open_after, point)
        if now.any() and not within(now, _union(named.get(tuple(point)), had.get(tuple(point)))):
            raise ActionRefused(_GROWS, "outside_answer", _OUTSIDE)
    (asked_lost, asked_open), (before_lost, before_open) = (
        _lost(asked.model_dump_json()),
        _lost(before.model_dump_json()),
    )
    if not within(lost(after), _union(asked_lost, before_lost)):
        raise ActionRefused(_GROWS, "outside_answer", _OUTSIDE)
    if not within(lost(open_after), _union(asked_open, before_open)):
        raise ActionRefused(_GROWS, "outside_answer", _OUTSIDE)


def _union(a: np.ndarray | None, b: np.ndarray | None) -> np.ndarray:
    """Cells in either grid (None: no cells); both start top-left with the same cell size."""
    grids = [g for g in (a, b) if g is not None]
    if not grids:
        return np.zeros((0, 0), bool)
    out = np.zeros(np.max([g.shape for g in grids], axis=0), bool)
    for g in grids:
        out[: g.shape[0], : g.shape[1]] |= g
    return out


@lru_cache(maxsize=4)
def _lost(layout_json: str) -> tuple[np.ndarray, np.ndarray]:
    """What the `outside` points take together, as drawn and with every cover taken out."""
    layout = Layout.model_validate_json(layout_json)
    return lost(layout), lost(uncovered(layout))


def _check_answered_ground_stays_off(
    before: Layout, after: Layout, asked: Layout, grid: Grid
) -> None:
    """Ground an `outside` answer names (on `asked`, covers out) that is off the map stays off."""
    if not after.outside:
        return
    named = _named(asked.model_dump_json())
    ground = np.zeros(grid.shape, bool)
    for point in after.outside:
        if (then := named.get(tuple(point))) is not None:
            rows, cols = min(then.shape[0], grid.shape[0]), min(then.shape[1], grid.shape[1])
            ground[:rows, :cols] |= then[:rows, :cols]
    if (ground & ~map_area(before, grid) & map_area(after, grid)).any():
        raise ActionRefused(_BACK, "outside_answer", _OUTSIDE)


def _check_answers_name_ground(before: Layout, after: Layout, asked: Layout) -> None:
    """Each `outside` answer that named ground on `asked` and `before` still names some, covers
    out; else a save would drop it."""
    if not after.outside:
        return
    named, had = _named(asked.model_dump_json()), _named(before.model_dump_json())
    open_after = uncovered(after)
    for point in after.outside:
        then, was = named.get(tuple(point)), had.get(tuple(point))
        if then is None or was is None or not (then.any() and was.any()):
            continue
        if not taken(open_after, point).any():
            raise ActionRefused(_CLOSED, "outside_answer", _OUTSIDE)


@lru_cache(maxsize=8)
def _named(layout_json: str) -> dict[tuple[float, float], np.ndarray]:
    """The ground each `outside` point takes alone, covers out; a round checks many options."""
    layout = uncovered(Layout.model_validate_json(layout_json))
    return {tuple(p): taken(layout, p) for p in layout.outside}


def _check_on_map(before: Layout, after: Layout, grid: Grid) -> None:
    moved = _moved_markers(before, after)
    if not moved:
        return
    # The map before the move: the area after always takes in a marker's own cell.
    on_map = map_area(before, grid)
    for key, _, to in moved:
        if not on_map[grid.cell_of(to)]:
            raise ActionRefused(
                f"{MARKER_NAMES[key]} at {to} is outside the drawn map",
                "off_map",
                f"{MARKER_NAMES[key]} would stand outside the drawn map",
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


@dataclass(frozen=True)
class _Shape:
    """A wall or cover of the layout after, named as in the layout the fix was made on."""

    name: str  # "wall 9", "cover 1", or "the new wall (x, y)–(x, y)"
    shape: Wall | Cover
    changed: bool
    was: list[Point] | None = None  # a changed cover's outline before

    def gap(self, p: Point) -> float:
        return (
            _wall_gap(p, self.shape) if isinstance(self.shape, Wall) else _cover_gap(p, self.shape)
        )

    @property
    def label(self) -> str:
        return (
            f"changed {self.name}"
            if self.changed and not self.name.startswith("the ")
            else self.name
        )


def _pt(p: Point) -> str:
    return f"({_m(p[0])}, {_m(p[1])})"


def _wall_shapes(before: Layout, after: Layout) -> list[_Shape]:
    shapes = []
    for wall in after.walls:
        same = [j for j, w in enumerate(before.walls) if {w.a, w.b} == {wall.a, wall.b}]
        if same:
            shapes.append(_Shape(f"wall {same[0]}", wall, changed=False))
            continue
        # A piece left by shortening a wall or opening a gap lies on the wall it came from.
        on = [
            j
            for j, w in enumerate(before.walls)
            if _point_segment(wall.a, w.a, w.b) <= _ON_WALL_M
            and _point_segment(wall.b, w.a, w.b) <= _ON_WALL_M
        ]
        name = f"wall {on[0]}" if on else f"the new wall {_pt(wall.a)}–{_pt(wall.b)}"
        shapes.append(_Shape(name, wall, changed=True))
    return shapes


def _cover_shapes(
    before: Layout, after: Layout, removed: Collection[int] | None = None
) -> list[_Shape]:
    old = [c.points for c in before.covers]
    if removed is not None:
        return _kept_cover_shapes(old, after, removed)
    new = [c.points for c in after.covers]
    # Covers whose outline changed pair up in order with the outlines that went; added ones don't.
    gone = iter([j for j, points in enumerate(old) if points not in new])
    shapes = []
    for cover in after.covers:
        if cover.points in old:
            shapes.append(_Shape(f"cover {old.index(cover.points)}", cover, changed=False))
        elif (j := next(gone, None)) is not None:
            shapes.append(_Shape(f"cover {j}", cover, changed=True, was=old[j]))
        else:
            shapes.append(_new_cover(cover))
    return shapes


def _kept_cover_shapes(
    old: list[list[Point]], after: Layout, removed: Collection[int]
) -> list[_Shape]:
    """The covers kept, in order, then the new ones, as `apply_actions` lays them out."""
    kept = [j for j in range(len(old)) if j not in removed]
    shapes = []
    for k, cover in enumerate(after.covers):
        if k >= len(kept):
            shapes.append(_new_cover(cover))
        else:
            j = kept[k]
            same = cover.points == old[j]
            shapes.append(_Shape(f"cover {j}", cover, not same, None if same else old[j]))
    return shapes


def _new_cover(cover: Cover) -> _Shape:
    return _Shape(f"the new cover at {_pt(_box_centre(cover.points))}", cover, changed=True)


def _box_centre(points: list[Point]) -> Point:
    xs, ys = zip(*points, strict=True)
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def _check_move_cap(before: Layout, after: Layout, covers: list[_Shape]) -> None:
    share = _CFG["move_cap_fraction"]
    cap = share * max(before.size_m)
    why = f"a move is at most {_m(cap)} m ({_m(100 * share)}% of the longest side)"
    for key, frm, to in _moved_markers(before, after):
        if (d := hypot(to[0] - frm[0], to[1] - frm[1])) > cap + _EPS:
            raise ActionRefused(
                f"{MARKER_NAMES[key]} moves {_m(d)} m; {why}",
                "too_far",
                f"{MARKER_NAMES[key]} would move {_m(d)} m, over the {_m(cap)} m limit",
            )
    for s in covers:
        if s.was is None:
            continue
        (x0, y0), (x1, y1) = _box_centre(s.was), _box_centre(s.shape.points)
        if (d := hypot(x1 - x0, y1 - y0)) > cap + _EPS:
            raise ActionRefused(
                f"{s.name} moves {_m(d)} m; {why}",
                "too_far",
                f"{s.name} would move {_m(d)} m, over the {_m(cap)} m limit",
            )


def _check_clearance(before: Layout, after: Layout, covers: list[_Shape]) -> None:
    need = _CFG["marker_clearance_m"]
    moved = _moved_markers(before, after)
    if not moved:
        return
    shapes = _wall_shapes(before, after) + covers
    for key, _, to in moved:
        gap, name = min(((s.gap(to), s.name) for s in shapes), default=(float("inf"), ""))
        if gap <= 0:
            raise SpotRefused(
                f"{MARKER_NAMES[key]} stands on {name}",
                "on",
                need,
                marker=key,
                name=name,
                plain=f"{MARKER_NAMES[key]} would stand on {name}",
            )
        if gap < need - _EPS:
            raise SpotRefused(
                f"{MARKER_NAMES[key]} is {_m(gap)} m from {name}; "
                f"a moved spawn or X needs {_m(need)} m",
                "clearance",
                need,
                marker=key,
                name=name,
                plain=f"{MARKER_NAMES[key]} would sit {_m(gap)} m from {name}, "
                f"under the {_m(need)} m minimum",
            )


def _check_keep_out(before: Layout, after: Layout, covers: list[_Shape]) -> None:
    need = _CFG["keep_out_m"]
    shapes = covers + _wall_shapes(before, after)
    for s in shapes:
        if not s.changed:
            continue
        for key in MARKER_NAMES:
            gap = s.gap(getattr(after.markers, key))
            if gap < need - _EPS:
                raise SpotRefused(
                    f"{s.label} is {_m(gap)} m from {MARKER_NAMES[key]}; "
                    f"changed cover and walls stay {_m(need)} m from each spawn and X",
                    "keep_out",
                    need,
                    marker=key,
                    name=MARKER_NAMES[key],
                    shape=s.shape if s.name.startswith("the new ") else None,
                    plain=f"{s.label} would sit {f'{_m(gap)} m from' if gap > 0 else 'on'} "
                    f"{MARKER_NAMES[key]}, under the {_m(need)} m minimum",
                )


def _outline(s: _Shape) -> list[Point] | None:
    """The shape's outline; None for a zero-length wall, which has no body."""
    if isinstance(s.shape, Cover):
        return s.shape.points
    a, b = s.shape.a, s.shape.b
    return strip(a, b) if hypot(a[0] - b[0], a[1] - b[1]) > _EPS else None


def _check_overlaps(before: Layout, after: Layout, covers: list[_Shape]) -> None:
    """A new wall may touch a cover, a new, moved or resized cover any shape: overlap at most
    `touch_m` thick. Two walls are never judged, nor a new fence."""
    walls = _wall_shapes(before, after)
    for w in walls:
        if not w.name.startswith("the new "):
            continue
        a, b = w.shape.a, w.shape.b
        for c in covers:
            if not over_touch(body := strip(a, b), c.shape.points):
                continue
            t = thickness(body, c.shape.points)
            how = how_wall_meets(a, b, c.shape.points)
            if how == "inside":
                why, plain = f"stands inside {c.label}", f"would stand inside {c.label}"
            elif how == "end":
                why = f"runs {_m(t)} m into {c.label}; end it at the cover's edge"
                plain = f"would run into {c.label}"
            else:
                why = f"runs through {c.label}; end it at the cover's edge"
                plain = f"would run through {c.label}"
            raise ActionRefused(f"{w.label} {why}", "overlap", f"{w.label} {plain}")
    for s in covers:
        if not s.changed or (s.was is None and s.shape.fence):
            continue
        for o in [*covers, *walls]:
            other = _outline(o)
            if o is s or other is None:
                continue
            if not over_touch(s.shape.points, other):
                continue
            t = thickness(s.shape.points, other)
            if s.was is not None and not o.changed and t <= thickness(s.was, other) + 0.005:
                continue  # no deeper than the user drew it
            raise ActionRefused(
                f"{s.label} overlaps {o.label} by {_m(t)} m; it may touch it, "
                f"at most {_m(TOUCH_M)} m in",
                "overlap",
                f"{s.label} would overlap {o.label} by {_m(t)} m",
            )


def check_no_regression(
    before: Layout, after: Layout, before_results: list[RuleResult] | None
) -> list[RuleResult]:
    ctx = RuleContext(after)
    for team, route in ctx.main_routes.items():
        if route is None:
            raise ActionRefused(
                f"spawn {team} can't walk to X after the change",
                "no_walk",
                f"spawn {team} could no longer walk to X",
            )
    had = {r.id: r for r in (before_results or check(before)) if r.kind == "must"}
    results: list[RuleResult] = []
    for fn in load_rules().values():
        result = fn(ctx)
        results.append(result)
        old = had.get(result.id)
        if old is None or result.passed:
            continue
        explanation = " ".join(result.explanation.split())
        if old.passed:
            raise ActionRefused(
                f"rule {result.id} ({result.name}) passed before and fails after: {explanation}",
                "breaks_rule",
                f"it would break the rule \u201c{result.name}\u201d, which passes now",
            )
        was, now = old.value, result.value
        if result.id == 1 and was is not None:
            # Rule 1 rounds its numbers; the share is compared exactly.
            was = _share_of(before.model_dump_json())
            now = _share(ctx) if now is not None else None
        if (change := _worse(result.id, result.unit, was, now)) is not None:
            raise ActionRefused(
                f"rule {result.id} ({result.name}) fails before and gets worse after: "
                f"{change}. {explanation}",
                "worse_rule",
                f"it would make the failing rule \u201c{result.name}\u201d worse",
            )
    return results


def _share(ctx: RuleContext) -> float | None:
    """Rule 1's spawn-to-spawn walk as a share of the longest walk, before rounding."""
    markers = ctx.layout.markers
    walk = walk_distance(ctx.map_grid, markers.spawn_a, markers.spawn_b)
    longest = ctx.longest_walk_m
    return walk / longest if isfinite(walk) and longest > 0 else None


@lru_cache(maxsize=4)
def _share_of(layout_json: str) -> float | None:
    """`_share` of a layout; a round validates many options against the same one."""
    return _share(RuleContext(Layout.model_validate_json(layout_json)))


def _worse(rule_id: int, unit: str, was: float | None, now: float | None) -> str | None:
    """The change ("1 → 2 narrow gaps") when a failing must rule moved past its tolerance."""
    if rule_id not in _WORSE:
        return None
    key, sign = _WORSE[rule_id]
    if was is None:
        return None  # nothing to compare against
    if now is not None and sign * (now - was) <= _CFG["worse_by"][key] + _EPS:
        return None
    if rule_id == 1:
        was_text, unit = f"{100 * was:.1f}%", "of the longest walk"
        now_text = f"{100 * now:.1f}%" if now is not None else None
    else:
        was_text = _m(was)
        now_text = _m(now) if now is not None else None
    if now_text is None:
        return f"{was_text} {unit} → not measured"
    return f"{was_text} → {now_text} {unit}"
