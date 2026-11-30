"""A low fence across an opening in the outline: code offers it after the fix rounds."""

import math
from collections.abc import Callable, Mapping
from typing import Any, Literal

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

Play = Callable[[list[Layout]], list[tuple[int, Any]]]


class AddFence(BaseModel):
    """A low fence along a closing, from the free wall end `a` to the other wall at `b`."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["add_fence"] = "add_fence"
    a: Point
    b: Point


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
    cover = {"points": fence_points(fence.a, fence.b), "height": "low"}
    try:
        return Layout.model_validate({**data, "covers": [*data["covers"], cover]})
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
    free = sorted((g for g in gaps if not touches_cover(layout, *g)), key=lambda g: -math.dist(*g))
    # Both free ends of one opening close it, so it can come twice, the ends swapped.
    kept: list[Gap] = []
    for gap in free:
        if all(_apart(*gap, *other) > TOUCH_M for other in kept):
            kept.append(gap)
    return kept


def label(before: Layout, gap: Gap) -> str:
    """ "Add a low fence across the 2.9 m opening at (11.2, 44.7), 20 m from spawn A"."""
    (ax, ay), (bx, by) = gap
    width = f"{round(math.dist(*gap), 1) + 0.0:g}"
    place = _place((ax + bx) / 2, (ay + by) / 2, before.markers.model_dump())
    return f"Add a low fence across the {width} m opening {place}"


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


def fence_cards(
    layout: Layout | Mapping[str, Any],
    check_report: Mapping[str, Any],
    playtest: Mapping[str, Any],
    play: Play | None = None,
) -> dict[str, Any]:
    """The Openings step's question fields: a card for each of the widest open gaps (at most
    `MAX_CARDS`) that pass the fix checks and add no miss; `notes` say why a gap had none."""
    before = layout if isinstance(layout, Layout) else Layout.model_validate(layout)
    rules = [RuleResult(**r) for r in check_report["rules"]]
    failing = [r.id for r in rules if r.kind == "must" and not r.passed]
    current = goal_misses(len(failing), playtest)
    failing_now = failing + ([] if current == len(failing) else [FAIRNESS_RULE_ID])
    play = play or bot_play(before, playtest, rules)
    notes: list[str] = []
    gaps = openings(before)
    measured = check(before) if gaps else []  # the checks compare the rules engine with itself
    options: list[dict[str, Any]] = []
    while gaps and len(options) < MAX_CARDS:
        # Gaps are taken in turn, so a refused or hidden one lets a narrower one have a card.
        batch: list[tuple[Gap, AddFence, Layout]] = []
        while gaps and len(options) + len(batch) < MAX_CARDS:
            gap = gaps.pop(0)
            fence = AddFence(a=gap[0], b=gap[1])
            try:
                after = add_fence(before, fence)
                check_change(before, after, measured)
            except ActionRefused as err:
                notes.append(f"No fence at the {_where(before, gap)}: {err}")
                continue
            batch.append((gap, fence, after))
        played = play([after for _, _, after in batch]) if batch else []
        for (gap, fence, after), (failing_after, result) in zip(batch, played, strict=True):
            misses = goal_misses(failing_after, result)
            if misses > current:
                notes.append(
                    f"No fence at the {_where(before, gap)}: the map misses the goal more with "
                    f"it ({current} → {misses})."
                )
                continue
            options.append(
                {
                    "id": f"fence_{len(options) + 1}",
                    "label": label(before, gap),
                    "cost": COST,
                    "actions": [fence.model_dump(mode="json")],
                    "before": before.model_dump(mode="json"),
                    "after": after.model_dump(mode="json"),
                    "normal": _side(_get(result, "normal")),
                    "swapped": _side(_get(result, "swapped")),
                    "kills_near_x": _get(result, "kills_near_x"),
                    "capped": bool(_get(result, "capped", False)),
                    "fixes": _fixes(after, result, failing_now),
                    "reason": REASON,
                }
            )
    return {"options": options, "notes": notes, "failing": failing_now}


def _where(before: Layout, gap: Gap) -> str:
    return label(before, gap).removeprefix("Add a low fence across the ")


def applied(layout: Mapping[str, Any], option: Mapping[str, Any]) -> dict[str, Any]:
    """The approved fence on `layout`; the approved `after` if that no longer comes out the same."""
    after = Layout.model_validate(option["after"]).model_dump(mode="json")
    try:
        fence = AddFence.model_validate(option["actions"][0])
        done = add_fence(Layout.model_validate(layout), fence).model_dump(mode="json")
    except ActionRefused, ValueError:
        return after
    return done if done == after else after
