"""A low fence across an opening in the outline, or along an open edge of the map: code offers
it after the fix rounds."""

import math
from collections.abc import Callable, Mapping
from itertools import pairwise
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, ValidationError

from app.fixes.actions import ActionRefused
from app.fixes.cards import _place
from app.fixes.config import load_config
from app.fixes.outcome import FAIRNESS_RULE_ID, goal_misses
from app.fixes.rank import (
    RETEST_FACTOR,
    ROUNDS_PER_SIDE,
    SEED,
    BotProgress,
    BotRound,
)
from app.fixes.validate import _point_segment, check_change
from app.layout import Layout, Point
from app.rules.base import RuleResult, check
from app.rules.border import Edge, at_the_box, one_per_hole, open_edges
from app.rules.config import load_config as load_rules_config
from app.rules.grid import Grid, point_in_polygon
from app.rules.map_area import Gap, map_area, open_gaps

_CFG = load_config()["fence"]
HALF_THICKNESS_M: float = _CFG["half_thickness_m"]
MAX_CARDS: int = _CFG["max_cards"]
COST: float = _CFG["cost"]
SEED_OPENINGS = SEED + 5 * 100 + 50  # after round 4's seeds, like a re-test
TOUCH_M = 0.05  # a cover this close to a closing line already stands in the opening
REASON = "Shows the map's edge at this opening; players still see out over the low fence."
BORDER_REASON = "Shows where the map ends; players still see out over the low fence."

Play = Callable[[list[Layout]], list[tuple[int, Any]]]


class AddFence(BaseModel):
    """A low fence along a closing, from the free wall end `a` to the other wall at `b`."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["add_fence"] = "add_fence"
    a: Point
    b: Point


class AddBorder(BaseModel):
    """A low fence along an open edge of the map: one piece per straight run of `points`."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["add_border"] = "add_border"
    points: list[Point]
    ring: bool = False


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
    pts = [*border.points, border.points[0]] if border.ring else list(border.points)
    runs = [(p, q) for p, q in pairwise(pts) if math.dist(p, q) > 1e-6]
    h = HALF_THICKNESS_M
    out = []
    for i, (p, q) in enumerate(runs):
        length = math.dist(p, q)
        ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
        first, last = i == 0 and not border.ring, i == len(runs) - 1 and not border.ring
        a = p if first else (p[0] - ux * h, p[1] - uy * h)
        b = q if last else (q[0] + ux * h, q[1] + uy * h)
        out.append((a, b))
    return out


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
    if not layout.walls:
        return []
    config = load_rules_config()
    grid = Grid.from_layout(layout)
    on_map = map_area(layout, grid, config)
    gaps = open_gaps(layout, grid, ~on_map, config["map_area"]["max_gap_m"])
    return one_per_hole([g for g in gaps if not touches_cover(layout, *g)])


def label(before: Layout, gap: Gap) -> str:
    """ "Add a low fence across the 2.9 m opening at (11.2, 44.7), 20 m from spawn A"."""
    (ax, ay), (bx, by) = gap
    width = f"{round(math.dist(*gap), 1) + 0.0:g}"
    place = _place((ax + bx) / 2, (ay + by) / 2, before.markers.model_dump())
    return f"Add a low fence across the {width} m opening {place}"


def borders(layout: Layout) -> list[Edge]:
    """The open edges the markers still walk out to (covers count), longest first."""
    edges = open_edges(layout, load_rules_config())
    if not edges:
        return []
    out = at_the_box(layout)
    return [e for e in edges if any(out[cell] for cell in e.cells)]


def border_label(before: Layout, edge: Edge) -> str:
    """ "Add a 15.1 m low fence along the open edge at (15.7, 11.7), 14.4 m from spawn A"."""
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
    return f"Add a {length} m low fence along the open edge {place}"


def _side(side: Any) -> dict[str, Any]:
    if isinstance(side, Mapping):
        return {"a_win_rate": side["a_win_rate"], "a_win_ci95": side.get("a_win_ci95")}
    ci = side.a_win_ci95
    return {"a_win_rate": side.a_win_rate, "a_win_ci95": list(ci) if ci else None}


def _get(play: Any, key: str, default: Any = None) -> Any:
    return play.get(key, default) if isinstance(play, Mapping) else getattr(play, key, default)


def _fixes(after: Layout, play: Any, failing_now: list[int]) -> list[int]:
    holds = {r.id for r in check(after) if r.passed}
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
    """The open gaps first (widest first), then the open edges (longest first)."""
    out = []
    for gap in openings(before):
        out.append(
            _Candidate(
                label(before, gap), _where(before, gap), AddFence(a=gap[0], b=gap[1]), REASON
            )
        )
    for edge in borders(before):
        text = border_label(before, edge)
        out.append(
            _Candidate(
                text,
                text.removeprefix("Add a ")
                .replace(" low fence along the", "", 1)
                .replace(" low fence round the whole map", " edge round the whole map"),
                AddBorder(points=list(edge.points), ring=edge.ring),
                BORDER_REASON,
            )
        )
    return out


def _keeps_the_map(before: Layout, after: Layout) -> None:
    """A border fence standing in ground off the map would bring it back (drawn in): refused."""
    grid = Grid.from_layout(before)
    if (map_area(after, grid) != map_area(before, grid)).any():
        raise ActionRefused("the fence would bring ground outside the outline back onto the map")


def _apply(layout: Layout, action: AddFence | AddBorder) -> Layout:
    return add_fence(layout, action) if isinstance(action, AddFence) else add_border(layout, action)


def fence_cards(
    layout: Layout | Mapping[str, Any],
    check_report: Mapping[str, Any],
    playtest: Mapping[str, Any],
    play: Play | None = None,
) -> dict[str, Any]:
    """The Openings step's question fields: a card for each of the first gaps and open edges (at
    most `MAX_CARDS`) that pass the fix checks and add no miss; `notes` say why one had none."""
    before = layout if isinstance(layout, Layout) else Layout.model_validate(layout)
    rules = [RuleResult(**r) for r in check_report["rules"]]
    failing = [r.id for r in rules if r.kind == "must" and not r.passed]
    current = goal_misses(len(failing), playtest)
    failing_now = failing + ([] if current == len(failing) else [FAIRNESS_RULE_ID])
    play = play or bot_play(before, playtest, rules)
    notes: list[str] = []
    todo = _candidates(before)
    measured = check(before) if todo else []  # the checks compare the rules engine with itself
    options: list[dict[str, Any]] = []
    while todo and len(options) < MAX_CARDS:
        # Taken in turn, so a refused or hidden one lets the next have a card.
        batch: list[tuple[_Candidate, Layout]] = []
        while todo and len(options) + len(batch) < MAX_CARDS:
            cand = todo.pop(0)
            try:
                after = _apply(before, cand.action)
                if isinstance(cand.action, AddBorder):
                    _keeps_the_map(before, after)
                check_change(before, after, measured)
            except ActionRefused as err:
                notes.append(f"No fence at the {cand.where}: {err}")
                continue
            batch.append((cand, after))
        played = play([after for _, after in batch]) if batch else []
        for (cand, after), (failing_after, result) in zip(batch, played, strict=True):
            misses = goal_misses(failing_after, result)
            if misses > current:
                notes.append(
                    f"No fence at the {cand.where}: the map misses the goal more with "
                    f"it ({current} → {misses})."
                )
                continue
            options.append(
                {
                    "id": f"fence_{len(options) + 1}",
                    "label": cand.label,
                    "cost": COST,
                    "actions": [cand.action.model_dump(mode="json")],
                    "before": before.model_dump(mode="json"),
                    "after": after.model_dump(mode="json"),
                    "normal": _side(_get(result, "normal")),
                    "swapped": _side(_get(result, "swapped")),
                    "kills_near_x": _get(result, "kills_near_x"),
                    "capped": bool(_get(result, "capped", False)),
                    "rounds_played": _get(result, "rounds"),
                    "fixes": _fixes(after, result, failing_now),
                    "reason": cand.reason,
                }
            )
    return {"options": options, "notes": notes, "failing": failing_now}


def _where(before: Layout, gap: Gap) -> str:
    return label(before, gap).removeprefix("Add a low fence across the ")


def applied(layout: Mapping[str, Any], option: Mapping[str, Any]) -> dict[str, Any]:
    """The approved fence on `layout`; the approved `after` if that no longer comes out the same."""
    after = Layout.model_validate(option["after"]).model_dump(mode="json")
    try:
        raw = option["actions"][0]
        action = AddBorder if raw.get("action") == "add_border" else AddFence
        done = _apply(Layout.model_validate(layout), action.model_validate(raw))
        done = done.model_dump(mode="json")
    except ActionRefused, ValueError:
        return after
    return done if done == after else after
