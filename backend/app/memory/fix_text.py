"""The fix in words, made by code: role words and distances, no coordinates and no indices."""

import math
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

from app.fixes.actions import (
    AddCover,
    AddWall,
    FixAction,
    MoveCover,
    MoveObjective,
    MoveSpawn,
    OpenGap,
    RemoveCover,
    RemoveWall,
    ResizeCover,
    SetCoverHeight,
    ShortenWall,
)
from app.layout import Layout, Point
from app.memory.problem import Roles, f

SPOTS = {3: "along the camping screen", 9: "beside the narrow passage"}  # by failing rule id
NEAR_M = 2.0  # a shape this close to a failing rule's spot is "at" it
SHOWN_M = 0.5  # a change in distance smaller than this is not worth a word


class Where(NamedTuple):
    text: str
    spot: bool  # a spot word reads straight after the noun, a distance after a comma


def _glue(where: Where, more: bool = False) -> str:
    """The place after a noun: a distance follows a comma, unless more words come after it."""
    return f" {where.text}" if where.spot or more else f", {where.text}"


def _points(location: Sequence[Any]) -> list[Point]:
    """The points of a rule's location, one level of pairs (rule 9's passages) flattened."""
    out: list[Point] = []
    for item in location:
        if item and isinstance(item[0], list | tuple):
            out += [(p[0], p[1]) for p in item]
        else:
            out.append((item[0], item[1]))
    return out


def spots_of(check: Mapping[str, Any]) -> dict[int, list[Point]]:
    """Where the failing rules that name a place say it is (rule 3: the spot, not the spawn)."""
    found: dict[int, list[Point]] = {}
    for rule in check["rules"]:
        if rule["id"] in SPOTS and not rule["passed"] and rule["location"]:
            place = rule["location"][1:] if rule["id"] == 3 else rule["location"]
            found[rule["id"]] = _points(place)
    return found


def _to_segment(p: Point, a: Point, b: Point) -> float:
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / length2))
    return math.dist(p, (ax + t * dx, ay + t * dy))


def _inside(p: Point, outline: list[Point]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(outline, [*outline[1:], outline[0]], strict=True):
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < (x2 - x1) * (p[1] - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _distance(p: Point, outline: list[Point]) -> float:
    """From a point to a shape: a polygon (3+ points) or a wall (2)."""
    if len(outline) > 2 and _inside(p, outline):
        return 0.0
    ring = [*outline[1:], outline[0]] if len(outline) > 2 else outline[1:]
    return min(_to_segment(p, a, b) for a, b in zip(outline, ring, strict=False))


def _centre(outline: list[Point]) -> Point:
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


class _Words:
    def __init__(self, layout: Layout, check: Mapping[str, Any], roles: Roles) -> None:
        self.layout, self.roles, self.spots = layout, roles, spots_of(check)
        m = layout.markers
        self.markers = {
            "spawn_a": (m.spawn_a, roles.spawn("A")),
            "spawn_b": (m.spawn_b, roles.spawn("B")),
            "objective": (m.objective, "X"),
        }

    def where(self, outline: list[Point]) -> Where:
        for rule_id in sorted(self.spots):
            if any(_distance(p, outline) <= NEAR_M for p in self.spots[rule_id]):
                return Where(SPOTS[rule_id], True)
        centre = _centre(outline)
        point, name = min(self.markers.values(), key=lambda m: math.dist(m[0], centre))
        return Where(f"{f(math.dist(point, centre))} m from {name}", False)

    def nearer(self, old: Point, new: Point, anchor: Point, name: str) -> str:
        """ ", 8 m nearer the losing side's spawn" when a marker's move changed that distance."""
        change = math.dist(new, anchor) - math.dist(old, anchor)
        if abs(change) < SHOWN_M:
            return ""
        way = "nearer" if change < 0 else "farther from"
        return f", {f(abs(change))} m {way} {name}"

    def clause(self, act: FixAction) -> str:
        m, roles, layout = self.layout.markers, self.roles, self.layout
        match act:
            case MoveSpawn():
                letter, other = ("A", "B") if act.spawn == "a" else ("B", "A")
                old = m.spawn_a if letter == "A" else m.spawn_b
                anchor = m.spawn_b if letter == "A" else m.spawn_a
                far = self.nearer(old, act.to, anchor, roles.spawn(other))
                return f"move {roles.spawn(letter)} {f(math.dist(old, act.to))} m{far}"
            case MoveObjective():
                letter = roles.loser or "A"
                anchor = m.spawn_a if letter == "A" else m.spawn_b
                far = self.nearer(m.objective, act.to, anchor, roles.spawn(letter))
                return f"move X {f(math.dist(m.objective, act.to))} m{far}"
            case MoveCover():
                cover = layout.covers[act.index]
                where = self.where(cover.points)
                return f"move a {cover.height} cover {f(math.hypot(*act.by))} m{_glue(where)}"
            case ResizeCover():
                cover = layout.covers[act.index]
                verb = "shrink" if act.factor < 1 else "grow"
                where = self.where(cover.points)
                pct = round(act.factor * 100)
                return f"{verb} a {cover.height} cover{_glue(where, True)} to {pct}%"
            case SetCoverHeight():
                cover = layout.covers[act.index]
                where = self.where(cover.points)
                return f"change a {cover.height} cover{_glue(where, True)} to {act.height}"
            case AddWall():
                where = self.where([act.a, act.b])
                return f"add a {f(math.dist(act.a, act.b))} m wall{_glue(where)}"
            case ShortenWall():
                wall = layout.walls[act.index]
                where = self.where([wall.a, wall.b])
                return f"shorten a wall{_glue(where, True)} by {f(act.by_m)} m"
            case OpenGap():
                wall = layout.walls[act.index]
                where = self.where([wall.a, wall.b])
                return f"open a {f(act.width_m)} m gap in a wall{_glue(where)}"
            case RemoveCover():
                cover = layout.covers[act.index]
                return f"remove a {cover.height} cover{_glue(self.where(cover.points))}"
            case RemoveWall():
                wall = layout.walls[act.index]
                return f"remove a wall{_glue(self.where([wall.a, wall.b]))}"
        return act.action

    def add_cover(self, act: AddCover) -> tuple[str, str, Where]:
        xs, ys = zip(*act.outline(), strict=True)
        size = f"{f(max(xs) - min(xs))} x {f(max(ys) - min(ys))} m"
        return act.height, size, self.where(act.outline())


def fix_line(
    layout: Layout, actions: list[FixAction], check: Mapping[str, Any], roles: Roles
) -> str:
    """One line, e.g. "add 2 low covers 1.6 x 1.6 m, 9 m from the losing side's spawn"."""
    words = _Words(layout, check, roles)
    clauses: list[str | list[Any]] = []
    groups: dict[tuple[str, str], list[Any]] = {}  # new covers of one kind and size share a clause
    for act in actions:
        if not isinstance(act, AddCover):
            clauses.append(words.clause(act))
            continue
        height, size, where = words.add_cover(act)
        if (height, size) in groups:
            groups[height, size][2].append(where)
        else:
            groups[height, size] = [height, size, [where]]
            clauses.append(groups[height, size])
    return "; ".join(c if isinstance(c, str) else _adds(*c) for c in clauses)


def _adds(height: str, size: str, places: list[Where]) -> str:
    if len(places) == 1:
        return f"add a {height} cover {size}{_glue(places[0])}"
    texts = {p.text for p in places}
    head = f"add {len(places)} {height} covers {size}"
    if len(texts) == 1:
        return f"{head}{_glue(places[0])}"
    return f"{head}: " + "; ".join(p.text for p in places)


def action_kinds(actions: list[FixAction]) -> list[str]:
    return sorted({a.action for a in actions})
