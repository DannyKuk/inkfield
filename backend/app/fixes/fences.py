"""A low fence across an opening in the outline, or along an open edge of the map: code offers
it after the fix rounds."""

import math
from collections.abc import Callable, Mapping
from itertools import pairwise
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agent.playtest_stage import is_borderline, is_borderline_bar
from app.fixes.actions import ActionRefused
from app.fixes.card_text import breaks, shown
from app.fixes.cards import _place
from app.fixes.config import load_config
from app.fixes.fence_gaps import standing
from app.fixes.outcome import FAIRNESS_RULE_ID, goal_misses
from app.fixes.rank import (
    RETEST_FACTOR,
    ROUNDS_PER_SIDE,
    SEED,
    BotProgress,
    BotRound,
)
from app.fixes.validate import _EPS, MARKER_NAMES, _cover_gap, _point_segment, check_change
from app.layout import Cover, Layout, Point
from app.rules.base import RuleResult, check
from app.rules.border import Edge, at_the_box, box_corners, one_per_hole, open_edges
from app.rules.config import load_config as load_rules_config
from app.rules.grid import TIE_M, WALL_THICKNESS_M, Grid, point_in_polygon
from app.rules.map_area import Gap, map_area, open_gaps
from app.rules.snap import snapped

_CFG = load_config()["fence"]
HALF_THICKNESS_M: float = _CFG["half_thickness_m"]
MAX_CARDS: int = _CFG["max_cards"]
COST: float = _CFG["cost"]
SHORT_RUN_M: float = _CFG["short_run_m"]
MIN_CUT_M: float = _CFG["min_cut_m"]
KEEP_OUT_M: float = load_config()["validation"]["keep_out_m"]
KEEP_SLACK_M = 0.01  # past the keep-out, so the fence's corners rounded to 1 mm stay out too
ROUND_M = 0.001  # holes are kept to the millimetre: a run shorter than this is none
SEED_OPENINGS = SEED + 5 * 100 + 50  # after round 4's seeds, like a re-test
TOUCH_M = 0.05  # a cover this close to a closing line already stands in the opening
REASON = "Shows the map's edge at this opening; players still see out over the low fence."
BORDER_REASON = "Shows where the map ends; players still see out over the low fence."
ALL_ID = "fence_all"
ALL_LABEL = "Fence all openings"
ALL_REASON = "Shows the map's edge at every opening; players still see out over the low fences."

Play = Callable[[list[Layout]], list[tuple[int, Any]]]


class AddFence(BaseModel):
    """A low fence along a closing, from the free wall end `a` to the other wall at `b`."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["add_fence"] = "add_fence"
    a: Point
    b: Point


class AddBorder(BaseModel):
    """A low fence along an open edge of the map: one piece per straight run of `points`, left open
    on each of `holes` ((from, to) in metres along the line from its first point)."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["add_border"] = "add_border"
    points: list[Point]
    ring: bool = False
    # Left out of the JSON when empty, so whole fences' cards stay as they were.
    holes: list[tuple[float, float]] = Field(default_factory=list, exclude_if=lambda h: not h)


def fence_points(a: Point, b: Point) -> list[Point]:
    """The fence's 4 corners: along a-b, no overhang, just under a wall's thickness."""
    length = math.dist(a, b)
    nx, ny = -(b[1] - a[1]) / length, (b[0] - a[0]) / length
    h = HALF_THICKNESS_M
    corners = [(a, -h), (b, -h), (b, h), (a, h)]
    return [(round(p[0] + nx * s, 3), round(p[1] + ny * s, 3)) for p, s in corners]


def add_fence(layout: Layout, fence: AddFence) -> Layout:
    """The layout with the fence as one more low cover; refuses a result `Layout` refuses."""
    data = layout.model_dump()
    cover = {"points": fence_points(fence.a, fence.b), "height": "low", "fence": True}
    try:
        return Layout.model_validate({**data, "covers": [*data["covers"], cover]})
    except ValidationError as err:
        why = err.errors()[0]["msg"].removeprefix("Value error, ")
        raise ActionRefused(f"the fence does not fit the map ({why})") from err


def border_pieces(border: AddBorder) -> list[tuple[Point, Point]]:
    """Each straight run, run on half a fence past a corner so the corner is closed."""
    if not border.holes:
        return _pieces(border.points, border.ring)
    out = []
    for s0, s1 in kept_runs(_length(border.points, border.ring), border.ring, border.holes):
        out += _pieces(_stretch(border.points, border.ring, s0, s1), ring=False)
    return out


def _pieces(points: list[Point], ring: bool) -> list[tuple[Point, Point]]:
    pts = [*points, points[0]] if ring else list(points)
    runs = [(p, q) for p, q in pairwise(pts) if math.dist(p, q) > 1e-6]
    h = HALF_THICKNESS_M
    out = []
    for i, (p, q) in enumerate(runs):
        length = math.dist(p, q)
        ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
        first, last = i == 0 and not ring, i == len(runs) - 1 and not ring
        a = p if first else (p[0] - ux * h, p[1] - uy * h)
        b = q if last else (q[0] + ux * h, q[1] + uy * h)
        out.append((a, b))
    return out


def _length(points: list[Point], ring: bool) -> float:
    pts = [*points, points[0]] if ring else list(points)
    return sum(math.dist(p, q) for p, q in pairwise(pts))


def _stretch(points: list[Point], ring: bool, s0: float, s1: float) -> list[Point]:
    """The line from s0 to s1 metres along it (on a ring s1 may run past one lap)."""
    pts = [*points, *points, points[0]] if ring else list(points)
    out: list[Point] = []
    at = 0.0
    for p, q in pairwise(pts):
        d = math.dist(p, q)
        if d > 1e-9 and at + d > s0 and at < s1:
            for s in (max(s0, at), min(s1, at + d)):
                t = (s - at) / d
                point = (round(p[0] + (q[0] - p[0]) * t, 3), round(p[1] + (q[1] - p[1]) * t, 3))
                if not out or math.dist(out[-1], point) > 1e-6:
                    out.append(point)
        at += d
    return out


def kept_runs(
    length: float, ring: bool, holes: list[tuple[float, float]]
) -> list[tuple[float, float]]:
    """The stretches of a line `length` long between its holes (on a ring, one may wrap past 0)."""
    holes = sorted(holes)
    if not holes:
        return [(0.0, length)]
    if ring:
        ends = [h[1] for h in holes]
        starts = [h[0] for h in holes[1:]] + [holes[0][0] + length]
        return [(a, b) for a, b in zip(ends, starts, strict=True) if b - a > ROUND_M]
    bounds = [0.0, *(v for h in holes for v in h), length]
    return [(a, b) for a, b in zip(bounds[::2], bounds[1::2], strict=True) if b - a > ROUND_M]


def add_border(layout: Layout, border: AddBorder) -> Layout:
    """The layout with the border fence as low covers, one per piece; refused if `Layout` is."""
    data = layout.model_dump()
    covers = [
        {"points": fence_points(a, b), "height": "low", "fence": True}
        for a, b in border_pieces(border)
    ]
    try:
        return Layout.model_validate({**data, "covers": [*data["covers"], *covers]})
    except ValidationError as err:
        why = err.errors()[0]["msg"].removeprefix("Value error, ")
        raise ActionRefused(f"the fence does not fit the map ({why})") from err


def _crosses(a: Point, b: Point, c: Point, d: Point) -> bool:
    def side(p: Point, q: Point, r: Point) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def touches_cover(layout: Layout, a: Point, b: Point) -> bool:
    """A cover stands in the opening: on the closing line or within `TOUCH_M` of it."""
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    for cover in layout.covers:
        pts = cover.points
        if point_in_polygon(mid[0], mid[1], pts):
            return True
        if any(_apart(a, b, c, pts[i - 1]) <= TOUCH_M for i, c in enumerate(pts)):
            return True
    return False


def _apart(a: Point, b: Point, c: Point, d: Point) -> float:
    """Metres between the segments a-b and c-d; 0 when they cross."""
    if _crosses(a, b, c, d):
        return 0.0
    ends = (_point_segment(a, c, d), _point_segment(b, c, d))
    return min(*ends, _point_segment(c, a, b), _point_segment(d, a, b))


def openings(layout: Layout) -> list[Gap]:
    """The open gaps with nothing in them yet, widest first, each once."""
    return [own for _, own in _openings(layout)]


def _openings(layout: Layout) -> list[tuple[Gap, Gap]]:
    """Each open gap as read on the rounded copy, and with the layout's own end points."""
    if not layout.walls:
        return []
    config = load_rules_config()
    grid = Grid.from_layout(layout)
    on_map = map_area(layout, grid, config)
    max_gap = config["map_area"]["max_gap_m"]
    read = snapped(layout)  # which gaps there are, as the barrier reads them
    gaps = standing(open_gaps(read, grid, ~on_map, max_gap), read, config)
    kept = one_per_hole([g for g in gaps if not touches_cover(read, *g)])
    drawn = open_gaps(layout, grid, ~on_map, max_gap)
    return [(g, _as_drawn(g, drawn, layout)) for g in kept]


def _as_drawn(gap: Gap, drawn: list[Gap], layout: Layout) -> Gap:
    """The gap with the layout's own end points, which a fence across it stores."""
    same = (
        (x, y)
        for a, b in drawn
        for x, y in ((a, b), (b, a))
        if math.dist(x, gap[0]) <= TIE_M and math.dist(y, gap[1]) <= TIE_M
    )
    a, b = next(same, gap)
    own = [p for w in layout.walls for p in (w.a, w.b)]
    return (_own(a, own), _own(b, own))  # a foot on another wall's end is that end


def _own(p: Point, own: list[Point]) -> Point:
    """`p` read on the rounded copy, as the layout's own point within 1e-6 m (else as it is)."""
    near = min(own, key=lambda e: math.dist(e, p)) if own else p
    return near if math.dist(near, p) <= TIE_M else p


def label(before: Layout, gap: Gap) -> str:
    """ "Add a low fence across the 2.9 m opening, 20 m from spawn A"."""
    (ax, ay), (bx, by) = gap
    width = f"{round(math.dist(*gap), 1) + 0.0:g}"
    place = _place((ax + bx) / 2, (ay + by) / 2, before.markers.model_dump())
    return f"Add a low fence across the {width} m opening, {place}"


def borders(layout: Layout) -> list[Edge]:
    """The open edges the markers still walk out to (covers count), longest first."""
    edges = open_edges(layout, load_rules_config())
    if not edges:
        return []
    out = at_the_box(layout)
    return [e for e in edges if any(out[cell] for cell in e.cells)]


def keep_out_holes(layout: Layout, edge: Edge) -> tuple[list[tuple[float, float]], list[str]]:
    """Where the edge's fence comes within the keep-out of a spawn or X: the holes along its line,
    each as long as the keep-out needs, then leftover runs under `SHORT_RUN_M` that close no
    wall end; and the markers that cut it."""
    reach = KEEP_OUT_M + HALF_THICKNESS_M + KEEP_SLACK_M
    found: list[tuple[float, float]] = []
    names: list[str] = []
    for key, name in MARKER_NAMES.items():
        m = getattr(layout.markers, key)
        at, mine = 0.0, False
        for p, q in edge.segments:
            d = math.dist(p, q)
            if d > 1e-9:
                ux, uy = (q[0] - p[0]) / d, (q[1] - p[1]) / d
                along = (m[0] - p[0]) * ux + (m[1] - p[1]) * uy
                off = abs((m[0] - p[0]) * -uy + (m[1] - p[1]) * ux)
                if off < reach:
                    half = math.sqrt(reach**2 - off**2)
                    lo, hi = max(along - half, 0.0), min(along + half, d)
                    if lo < hi:
                        found.append((at + lo, at + hi))
                        mine = True
            at += d
        for s, ends in _corner_overhangs(edge):
            if min(_point_segment(m, *e) for e in ends) < reach:
                found += [(s - ROUND_M, s + ROUND_M), (s - ROUND_M + at, s + ROUND_M + at)]
                mine = True
        if mine:
            names.append(name)
    if not found:
        return [], []
    length = edge.length_m
    found = [(max(a, 0.0), min(b, length)) for a, b in found if b > 0 and a < length]
    holes = _merged(found)
    short = [
        (a, b)
        for a, b in kept_runs(length, edge.ring, holes)
        if b - a < SHORT_RUN_M and not _closes(layout, edge, (a, b), length)
    ]
    holes = _merged(holes + short)
    if edge.ring:  # a hole past the lap's end goes on from 0
        past = [(0.0, b - length) for a, b in holes if b > length]
        holes = _merged([(a, min(b, length)) for a, b in holes] + past)
    return [(round(a, 3), round(b, 3)) for a, b in holes], names


def _corner_overhangs(edge: Edge) -> list[tuple[float, list[tuple[Point, Point]]]]:
    """Each corner a fence turns at, metres along the line, with the half fence each piece runs
    on past it (`_pieces`): a marker near those needs the corner open too."""
    segs = edge.segments
    h = HALF_THICKNESS_M
    out = []
    at = 0.0
    for i, (p, q) in enumerate(segs):
        at += math.dist(p, q)
        if i == len(segs) - 1 and not edge.ring:
            break
        r = segs[(i + 1) % len(segs)][1]
        d0, d1 = math.dist(p, q), math.dist(q, r)
        if d0 < 1e-9 or d1 < 1e-9:
            continue
        on = (q[0] + (q[0] - p[0]) / d0 * h, q[1] + (q[1] - p[1]) / d0 * h)
        back = (q[0] - (r[0] - q[0]) / d1 * h, q[1] - (r[1] - q[1]) / d1 * h)
        out.append((at % edge.length_m, [(q, on), (q, back)]))
    return out


def _merged(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _closes(layout: Layout, edge: Edge, run: tuple[float, float], length: float) -> bool:
    """Does the run reach an end of the edge that meets a wall (it closes that wall end)?"""
    if edge.ring:
        return False
    ends = [edge.points[0]] if run[0] <= 1e-6 else []
    ends += [edge.points[-1]] if run[1] >= length - 1e-6 else []
    return any(
        _point_segment(p, w.a, w.b) <= WALL_THICKNESS_M / 2 + TOUCH_M
        for p in ends
        for w in layout.walls
    )


def _names(names: list[str]) -> str:
    """ "spawn A", "spawn A and B", "spawn A, B and X"."""
    short = [n.removeprefix("spawn ") for n in names]
    short[0] = names[0]
    return short[0] if len(short) == 1 else f"{', '.join(short[:-1])} and {short[-1]}"


def border_label(before: Layout, edge: Edge) -> str:
    """ "Add a 15.1 m low fence along the open edge, 14.4 m from spawn A"."""
    length = f"{round(edge.length_m, 1) + 0.0:g}"
    if edge.ring:
        return f"Add a {length} m low fence round the whole map"
    half, x, y = edge.length_m / 2, *edge.points[0]
    for p, q in edge.segments:
        d = math.dist(p, q)
        if d >= half:
            x, y = p[0] + (q[0] - p[0]) * half / d, p[1] + (q[1] - p[1]) * half / d
            break
        half -= d
    place = _place(x, y, before.markers.model_dump())
    return f"Add a {length} m low fence along the open edge, {place}"


def cut_label(
    before: Layout, edge: Edge, holes: list[tuple[float, float]], names: list[str]
) -> str:
    """ "Add 34.5 m of low fence along the 48.1 m open edge, ...; open within 4 m of spawn A"."""
    kept = sum(b - a for a, b in kept_runs(edge.length_m, edge.ring, holes))
    return (
        f"Add {round(kept, 1) + 0.0:g} m of low fence along the {_edge_where(before, edge)}; "
        f"open within {KEEP_OUT_M:g} m of {_names(names)}"
    )


def _edge_where(before: Layout, edge: Edge) -> str:
    """ "48.1 m open edge, 11.7 m from spawn A", or "... round the whole map"."""
    return (
        border_label(before, edge)
        .removeprefix("Add a ")
        .replace(" low fence along the", "", 1)
        .replace(" low fence round the whole map", " edge round the whole map")
    )


def _side(play: Any, arrangement: str) -> dict[str, Any]:
    side = _get(play, arrangement)
    if isinstance(side, Mapping):
        ci, rate = side.get("a_win_ci95"), side["a_win_rate"]
    else:
        ci, rate = side.a_win_ci95, side.a_win_rate
    return {
        "a_win_rate": rate,
        "a_win_ci95": list(ci) if ci else None,
        "borderline": is_borderline_bar(play, arrangement),
    }


def _get(play: Any, key: str, default: Any = None) -> Any:
    return play.get(key, default) if isinstance(play, Mapping) else getattr(play, key, default)


def _fixes(after_rules: list[RuleResult], play: Any, failing_now: list[int]) -> list[int]:
    holds = {r.id for r in after_rules if r.passed}
    if goal_misses(0, play) == 0:
        holds.add(FAIRNESS_RULE_ID)
    return [i for i in failing_now if i in holds]


def bot_play(
    before: Layout,
    current: Mapping[str, Any],
    rules: list[RuleResult],
    *,
    rounds_per_side: int = ROUNDS_PER_SIDE,
    workers: int | None = None,
    on_progress: Callable[[BotProgress], None] | None = None,
) -> Play:
    """The bots at re-test size, on the openings' own seeds."""

    def play(layouts: list[Layout]) -> list[tuple[int, Any]]:
        with BotRound(
            before, 5, current, rules, rounds_per_side=rounds_per_side, workers=workers
        ) as bots:
            rounds = rounds_per_side * RETEST_FACTOR
            return bots._play("retest", layouts, SEED_OPENINGS, rounds, on_progress)

    return play


def no_bots(
    current: Mapping[str, Any], check_layout: Callable[[dict[str, Any]], Mapping[str, Any]]
) -> Play:
    """The current playtest's numbers for every fence and `check_layout`'s rules (the stub mode)."""

    def failing(layout: Layout) -> int:
        rules = check_layout(layout.model_dump(mode="json"))["rules"]
        return sum(r["kind"] == "must" and not r["passed"] for r in rules)

    def play(layouts: list[Layout]) -> list[tuple[int, Any]]:
        return [(failing(lay), current) for lay in layouts]

    return play


class _Candidate(NamedTuple):
    label: str
    where: str  # "2.9 m opening at ..." or "open edge at ..." for a note
    action: AddFence | AddBorder
    reason: str


def _candidates(before: Layout) -> list[_Candidate]:
    """The open gaps first (widest first), then the open edges (longest first). Each is read and
    worded on the rounded copy; its fence stores the layout's own points."""
    seen = snapped(before)
    out = []
    for read, gap in _openings(before):
        out.append(
            _Candidate(label(seen, read), _where(seen, read), AddFence(a=gap[0], b=gap[1]), REASON)
        )
    own = [p for w in before.walls for p in (w.a, w.b)] + box_corners(before)
    for edge in borders(before):
        where = _edge_where(seen, edge)
        read = AddBorder(points=list(edge.points), ring=edge.ring)
        holes, names = keep_out_holes(seen, edge) if _in_keep_out(seen, read) else ([], [])
        whole = read.model_copy(update={"points": [_own(p, own) for p in edge.points]})
        if not holes:
            out.append(_Candidate(border_label(seen, edge), where, whole, BORDER_REASON))
            continue
        cut = whole.model_copy(update={"holes": holes})
        out.append(_Candidate(cut_label(seen, edge, holes, names), where, cut, BORDER_REASON))
    return out


def _keeps_the_map(before: Layout, after: Layout) -> None:
    """A border fence standing in ground off the map would bring it back (drawn in): refused."""
    grid = Grid.from_layout(before)
    if (map_area(after, grid) != map_area(before, grid)).any():
        raise ActionRefused("the fence would bring ground outside the outline back onto the map")


def _in_keep_out(layout: Layout, border: AddBorder) -> bool:
    """Does a piece of the fence come within the keep-out of a spawn or X (validation's measure)?"""
    m = layout.markers
    covers = [Cover(points=fence_points(a, b), height="low") for a, b in border_pieces(border)]
    return any(
        _cover_gap(p, c) < KEEP_OUT_M - _EPS
        for p in (m.spawn_a, m.spawn_b, m.objective)
        for c in covers
    )


def _enough_left(border: AddBorder) -> None:
    """A cut fence with less than `MIN_CUT_M` left is refused."""
    runs = kept_runs(_length(border.points, border.ring), border.ring, border.holes)
    if sum(b - a for a, b in runs) < MIN_CUT_M:
        raise ActionRefused(
            f"less than {MIN_CUT_M:g} m of it stays {KEEP_OUT_M:g} m from each spawn and X"
        )


def _fenced(before: Layout, after: Layout) -> bool:
    """Every piece the fence adds is already there (approved before)."""
    have = [c.points for c in before.covers if c.fence]
    return all(c.points in have for c in after.covers[len(before.covers) :])


def _apply(layout: Layout, action: AddFence | AddBorder) -> Layout:
    return add_fence(layout, action) if isinstance(action, AddFence) else add_border(layout, action)


def _alone(before: Layout, cand: _Candidate, measured: list[RuleResult]) -> Layout | None:
    """The layout with this one fence, or None if its runs are already fenced; ActionRefused
    as its card would be refused."""
    if isinstance(cand.action, AddBorder) and cand.action.holes:
        _enough_left(cand.action)
    after = _apply(before, cand.action)
    if isinstance(cand.action, AddBorder):
        if cand.action.holes and _fenced(before, after):
            return None  # only the holes are open
        _keeps_the_map(before, after)
    check_change(before, after, measured)
    return after


def _card(
    id_: str,
    label: str,
    cost: float,
    actions: list[AddFence | AddBorder],
    before: Layout,
    after: Layout,
    result: Any,
    failing_now: list[int],
    reason: str,
    before_rules: list[RuleResult] | None = None,
) -> dict[str, Any]:
    after_rules = check(after)
    lost = breaks(
        check(before) if before_rules is None else before_rules,
        after_rules,
        failing_now,
        goal_misses(0, result) == 0,
    )
    return {
        "id": id_,
        "label": label,
        "cost": cost,
        "actions": [a.model_dump(mode="json") for a in actions],
        "before": before.model_dump(mode="json"),
        "after": after.model_dump(mode="json"),
        "normal": _side(result, "normal"),
        "swapped": _side(result, "swapped"),
        "spawn_a_win_rate": _get(result, "spawn_a_win_rate"),
        "kills_near_x": _get(result, "kills_near_x"),
        "capped": bool(_get(result, "capped", False)),
        "rounds_played": _get(result, "rounds"),
        "fixes": _fixes(after_rules, result, failing_now),
        "breaks": [i for i, _ in lost],
        "borderline": is_borderline(result),
        "spawn_a_likely": list(likely) if (likely := _get(result, "spawn_a_likely")) else None,
        "reason": f"{reason} {shown([], lost)}" if lost else reason,
    }


def fence_cards(
    layout: Layout | Mapping[str, Any],
    check_report: Mapping[str, Any],
    playtest: Mapping[str, Any],
    play: Play | None = None,
    *,
    with_all: bool = False,
) -> dict[str, Any]:
    """The Openings step's question fields: a card for each of the first gaps and open edges (at
    most `MAX_CARDS`) that pass the fix checks and add no miss; `notes` say why one had none.
    `with_all`: first a card with every fence that passes alone, when there are two or more."""
    before = layout if isinstance(layout, Layout) else Layout.model_validate(layout)
    rules = [RuleResult(**r) for r in check_report["rules"]]
    failing = [r.id for r in rules if r.kind == "must" and not r.passed]
    current = goal_misses(len(failing), playtest)
    failing_now = failing + ([] if current == len(failing) else [FAIRNESS_RULE_ID])
    play = play or bot_play(before, playtest, rules)
    notes: list[str] = []
    candidates = _candidates(before)
    # The checks compare the rules engine with itself.
    measured = check(before) if candidates else []
    alone: dict[int, Layout | None | ActionRefused] = {}

    def checked(i: int) -> Layout | None | ActionRefused:
        if i not in alone:
            try:
                alone[i] = _alone(before, candidates[i], measured)
            except ActionRefused as err:
                alone[i] = err
                notes.append(f"No fence at the {candidates[i].where}: {err}")
        return alone[i]

    fenceable: list[_Candidate] = []
    every: Layout | None = None  # the map with every fence
    every_note: str | None = None
    still_open = 0
    if with_all:
        got = [checked(i) for i in range(len(candidates))]
        fenceable = [c for c, a in zip(candidates, got, strict=True) if isinstance(a, Layout)]
        still_open = sum(after is not None for after in got)
        if len(fenceable) >= 2:
            fenced = _all_fenced(before, fenceable, measured)
            if isinstance(fenced, str):
                every_note = fenced
            else:
                every = fenced
    every_played: tuple[int, Any] | None = None

    todo = list(range(len(candidates)))
    options: list[dict[str, Any]] = []
    while todo and len(options) < MAX_CARDS:
        # Taken in turn, so a refused or hidden one lets the next have a card.
        batch: list[tuple[_Candidate, Layout]] = []
        while todo and len(options) + len(batch) < MAX_CARDS:
            i = todo.pop(0)
            if isinstance(after := checked(i), Layout):
                batch.append((candidates[i], after))
        # The map with every fence plays in the first batch, so the bots start once for both.
        extra = [every] if every is not None and every_played is None and batch else []
        played = play([after for _, after in batch] + extra) if batch else []
        if extra:
            every_played = played.pop()
        for (cand, after), (failing_after, result) in zip(batch, played, strict=True):
            misses = goal_misses(failing_after, result)
            if misses > current:
                notes.append(
                    f"No fence at the {cand.where}: the map misses the goal more with "
                    f"it ({current} → {misses})."
                )
                continue
            options.append(
                _card(
                    f"fence_{len(options) + 1}",
                    cand.label,
                    COST,
                    [cand.action],
                    before,
                    after,
                    result,
                    failing_now,
                    cand.reason,
                    rules,
                )
            )
    if every is not None:
        if every_played is None:
            (every_played,) = play([every])
        failing_after, result = every_played
        if (misses := goal_misses(failing_after, result)) > current:
            every_note = (
                "No fence for all openings at once: the map misses the goal more with "
                f"them ({current} → {misses})."
            )
        else:
            card = _card(
                ALL_ID,
                all_label(len(fenceable), still_open),
                COST * len(fenceable),
                [c.action for c in fenceable],
                before,
                every,
                result,
                failing_now,
                ALL_REASON,
                rules,
            )
            options.insert(0, card)
    if every_note:
        notes.append(every_note)
    return {"options": options, "notes": notes, "failing": failing_now}


def all_label(fenced: int, openings: int) -> str:
    return ALL_LABEL if fenced == openings else f"Fence {fenced} of the {openings} openings"


def _all_fenced(
    before: Layout, fenceable: list[_Candidate], measured: list[RuleResult]
) -> Layout | str:
    """The map with every fence, checked as one change; the note instead if refused."""
    try:
        after = before
        for cand in fenceable:
            after = _apply(after, cand.action)
        if any(isinstance(c.action, AddBorder) for c in fenceable):
            _keeps_the_map(before, after)
        check_change(before, after, measured)
    except ActionRefused as err:
        return f"No fence for all openings at once: {err}"
    return after


def _where(before: Layout, gap: Gap) -> str:
    return label(before, gap).removeprefix("Add a low fence across the ")


def applied(layout: Mapping[str, Any], option: Mapping[str, Any]) -> dict[str, Any]:
    """The approved fences on `layout`; the approved `after` if that no longer comes out the
    same."""
    after = Layout.model_validate(option["after"]).model_dump(mode="json")
    try:
        done = Layout.model_validate(layout)
        for raw in option["actions"]:
            action = AddBorder if raw.get("action") == "add_border" else AddFence
            done = _apply(done, action.model_validate(raw))
        new = done.model_dump(mode="json")
    except ActionRefused, ValueError:
        return after
    return new if new == after else after
