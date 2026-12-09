"""Typed fix actions, the round check and applying them to a layout."""

import math
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator

from app.fixes.config import load_config
from app.layout import Height, Layout, Point, PositiveMetres, Size
from app.rules.grid import WALL_THICKNESS_M

_CONFIG = load_config()
MAX_ACTIONS: int = _CONFIG["proposal"]["max_actions"]
_FACTOR = _CONFIG["resize_cover"]
_SIDE = _CONFIG["add_cover"]
MAX_COVER_POINTS: int = _SIDE["max_points"]
_NEW_WALL = _CONFIG["add_wall"]
_MIN_PIECE_M: float = _CONFIG["wall_piece"]["min_length_m"]
_MIN_ALONE_M: float = _CONFIG["wall_piece"]["alone_min_length_m"]
_GAP = _CONFIG["open_gap"]


class ActionRefused(ValueError):
    """A proposal that breaks the round rules; the message is the one-line reason.

    `code` and `plain` (a sentence for the user, shapes named "cover 1") are set where the
    refusal is raised and only read for the list of tried ideas."""

    def __init__(self, message: str, code: str = "other", plain: str | None = None):
        super().__init__(message)
        self.code, self.plain = code, plain

    def __reduce__(self):
        # A pool worker sends it back pickled; by default __init__ would get the message only.
        return _action_refused, (str(self), self.code, self.plain)


def _action_refused(message: str, code: str, plain: str | None) -> ActionRefused:
    return ActionRefused(message, code, plain)


class _Action(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MoveSpawn(_Action):
    action: Literal["move_spawn"]
    spawn: Literal["a", "b"]
    to: Point


class MoveObjective(_Action):
    action: Literal["move_objective"]
    to: Point


class AddCover(_Action):
    """A new cover as a polygon (`points`) or a rectangle (`centre` and `size`)."""

    action: Literal["add_cover"]
    points: list[Point] | None = Field(default=None, min_length=3, max_length=MAX_COVER_POINTS)
    centre: Point | None = None
    size: Size | None = None
    height: Height

    @model_validator(mode="after")
    def _one_way_to_give_the_shape(self) -> Self:
        if self.points is None:
            if self.centre is None or self.size is None:
                raise ValueError("give points, or both centre and size")
        elif self.centre is not None or self.size is not None:
            raise ValueError("give points, or centre and size, not both")
        lo, hi = _SIDE["min_side_m"], _SIDE["max_side_m"]
        xs, ys = zip(*self.outline(), strict=True)
        for side in (max(xs) - min(xs), max(ys) - min(ys)):
            if not lo - 1e-9 <= side <= hi + 1e-9:  # float noise: 16.4 - 15.9 < 0.5
                raise ValueError(f"a new cover's sides must be {lo} to {hi} m")
        return self

    def outline(self) -> list[Point]:
        if self.points is not None:
            return self.points
        assert self.centre is not None and self.size is not None
        (cx, cy), (w, d) = self.centre, self.size
        return [
            (cx - w / 2, cy - d / 2),
            (cx + w / 2, cy - d / 2),
            (cx + w / 2, cy + d / 2),
            (cx - w / 2, cy + d / 2),
        ]


class MoveCover(_Action):
    action: Literal["move_cover"]
    index: StrictInt
    by: Point


class ResizeCover(_Action):
    action: Literal["resize_cover"]
    index: StrictInt
    factor: float = Field(
        strict=True, allow_inf_nan=False, ge=_FACTOR["min_factor"], le=_FACTOR["max_factor"]
    )


class SetCoverHeight(_Action):
    action: Literal["set_cover_height"]
    index: StrictInt
    height: Height


def _length(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


class AddWall(_Action):
    action: Literal["add_wall"]
    a: Point
    b: Point

    @model_validator(mode="after")
    def _length_in_range(self) -> Self:
        lo, hi = _NEW_WALL["min_length_m"], _NEW_WALL["max_length_m"]
        if not lo <= _length(self.a, self.b) <= hi:
            raise ValueError(f"a new wall must be {lo} to {hi} m long")
        return self


class ShortenWall(_Action):
    """Pull one end of a wall towards its other end by `by_m`."""

    action: Literal["shorten_wall"]
    index: StrictInt
    end: Literal["a", "b"]
    by_m: PositiveMetres


class OpenGap(_Action):
    """Cut a gap `width_m` wide, centred `at_m` along the wall from its end a."""

    action: Literal["open_gap"]
    index: StrictInt
    at_m: PositiveMetres
    width_m: float = Field(
        strict=True, allow_inf_nan=False, ge=_GAP["min_width_m"], le=_GAP["max_width_m"]
    )


class RemoveCover(_Action):
    action: Literal["remove_cover"]
    index: StrictInt


class RemoveWall(_Action):
    action: Literal["remove_wall"]
    index: StrictInt


FixAction = Annotated[
    MoveSpawn
    | MoveObjective
    | AddCover
    | MoveCover
    | ResizeCover
    | SetCoverHeight
    | AddWall
    | ShortenWall
    | OpenGap
    | RemoveCover
    | RemoveWall,
    Field(discriminator="action"),
]

ROUND_KINDS: dict[int, tuple[str, ...]] = {
    1: ("move_spawn",),
    2: ("move_objective",),
    3: ("add_cover", "move_cover", "resize_cover", "set_cover_height"),
    4: ("add_wall", "shorten_wall", "open_gap", "remove_cover", "remove_wall"),
}
NORMAL_ROUNDS = tuple(ROUND_KINDS)
# Up to two extra rounds once the goal is met, for an open suggestion: cover and walls together.
EXTRA_ROUNDS = (5, 6)
ROUND_KINDS |= {n: ROUND_KINDS[3] + ROUND_KINDS[4] for n in EXTRA_ROUNDS}
_MODELS: dict[str, type[_Action]] = {
    "move_spawn": MoveSpawn,
    "move_objective": MoveObjective,
    "add_cover": AddCover,
    "move_cover": MoveCover,
    "resize_cover": ResizeCover,
    "set_cover_height": SetCoverHeight,
    "add_wall": AddWall,
    "shorten_wall": ShortenWall,
    "open_gap": OpenGap,
    "remove_cover": RemoveCover,
    "remove_wall": RemoveWall,
}
_KIND_ROUND = {kind: rnd for rnd in NORMAL_ROUNDS for kind in ROUND_KINDS[rnd]}
_COVER_INDEX_ACTIONS = (MoveCover, ResizeCover, SetCoverHeight, RemoveCover)
_WALL_INDEX_ACTIONS = (ShortenWall, OpenGap, RemoveWall)
# Indices mean the input layout, so a wall changed twice, or a cover removed and also changed,
# is a clash, not a second change. Several changes to one cover that stays are fine.
_ONCE_ACTIONS = (RemoveCover, *_WALL_INDEX_ACTIONS)


def _kind_refusal(kind: str, round_no: int) -> str | None:
    if round_no not in ROUND_KINDS:
        return f"round {round_no} does not exist"
    if kind not in _KIND_ROUND:
        return f"unknown action {kind!r}"
    if kind not in ROUND_KINDS[round_no]:
        allowed = ", ".join(ROUND_KINDS[round_no])
        return f"{kind} is for round {_KIND_ROUND[kind]}; round {round_no} allows only {allowed}"
    return None


_WRONG_KIND = ("wrong_kind", "that kind of change is for another round")


def _short_message(msg: str) -> str:
    return msg.removeprefix("Value error, ")


def parse_actions(round_no: int, raw: object) -> list[FixAction]:
    """Turn a proposal's raw action list into typed actions, or refuse with a short reason."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ACTIONS:
        raise ActionRefused(f"a proposal is 1 to {MAX_ACTIONS} actions")
    actions: list[FixAction] = []
    for i, item in enumerate(raw):
        kind = item.get("action") if isinstance(item, dict) else None
        if not isinstance(kind, str):
            raise ActionRefused(f"action {i}: missing 'action'")
        if reason := _kind_refusal(kind, round_no):
            if kind in _KIND_ROUND and round_no in ROUND_KINDS:
                raise ActionRefused(f"action {i}: {reason}", *_WRONG_KIND)
            raise ActionRefused(f"action {i}: {reason}")
        try:
            actions.append(_MODELS[kind].model_validate(item))
        except ValidationError as err:
            first = err.errors()[0]
            where = ".".join(str(p) for p in first["loc"])
            reason = _short_message(first["msg"])
            raise ActionRefused(
                f"action {i}: {where}: {reason}" if where else f"action {i}: {reason}"
            ) from err
    return actions


def read_actions(raw: object) -> list[FixAction]:
    """The actions whatever round each belongs to, or refuse as `parse_actions` does."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ACTIONS:
        raise ActionRefused(f"a proposal is 1 to {MAX_ACTIONS} actions")
    out: list[FixAction] = []
    for item in raw:
        kind = item.get("action") if isinstance(item, dict) else None
        out += parse_actions(_KIND_ROUND.get(kind, 0) if isinstance(kind, str) else 0, [item])
    return out


Segment = tuple[Point, Point]


def _cross(o: Point, p: Point, q: Point) -> float:
    return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])


def _to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2, 0), 1)
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _apart(one: Segment, two: Segment) -> float:
    """Metres between two segments; 0 when they cross."""
    (p, q), (r, s) = one, two
    if _cross(r, s, p) * _cross(r, s, q) < 0 and _cross(p, q, r) * _cross(p, q, s) < 0:
        return 0.0
    return min(
        _to_segment(p, r, s), _to_segment(q, r, s), _to_segment(r, p, q), _to_segment(s, p, q)
    )


class _Cut:
    """A cut's pieces of the wall a to b, each a stretch (start, end) measured from end a."""

    def __init__(self, a: Point, b: Point, act: ShortenWall | OpenGap) -> None:
        self.a, self.b = a, b
        self.total = total = _length(a, b)
        self.unit = ((b[0] - a[0]) / total, (b[1] - a[1]) / total) if total else (0.0, 0.0)
        if isinstance(act, ShortenWall):
            self.spans = [(0.0, total - act.by_m)] if act.end == "b" else [(act.by_m, total)]
        else:
            self.spans = [(0.0, act.at_m - act.width_m / 2), (act.at_m + act.width_m / 2, total)]

    def at(self, t: float) -> Point:
        # The kept ends are the wall's own points: recomputing them can drift off the map border.
        if t == 0.0:
            return self.a
        if t == self.total:
            return self.b
        return (self.a[0] + self.unit[0] * t, self.a[1] + self.unit[1] * t)

    def pieces(self) -> list[Segment]:
        return [(self.at(start), self.at(end)) for start, end in self.spans]

    def on_wall(self, but: int | None = None) -> list[Segment]:
        """The pieces (but piece `but`) cut back to the wall's own length, empty ones dropped."""
        spans = [
            (max(s, 0.0), min(e, self.total)) for k, (s, e) in enumerate(self.spans) if k != but
        ]
        return [(self.at(start), self.at(end)) for start, end in spans if end > start]

    def short(self, others: list[Segment]) -> list[tuple[int, float, bool]]:
        """Each piece under its minimum: (its place in `spans`, its length, joined)."""
        out = []
        for k, (start, end) in enumerate(self.spans):
            piece = max(end - start, 0.0)
            here = (self.at(start), self.at(end))
            joined = piece == 0.0 or _held(here, [*others, *self.on_wall(but=k)])
            if piece < (_MIN_PIECE_M if joined else _MIN_ALONE_M) - 1e-9:
                out.append((k, piece, joined))
        return out


def _held(piece: Segment, walls: list[Segment]) -> bool:
    """Does the piece touch a group of walls, linked where they touch, at least the alone minimum
    long in all? Two stubs meeting at a corner are such a group too short to hold either."""
    seen: set[int] = set()
    for first, wall in enumerate(walls):
        if first in seen or _apart(piece, wall) > WALL_THICKNESS_M:
            continue
        seen.add(first)
        todo, total = [first], 0.0
        while todo:
            i = todo.pop()
            total += _length(*walls[i])
            if total >= _MIN_ALONE_M - 1e-9:
                return True
            for j, other in enumerate(walls):
                if j not in seen and _apart(walls[i], other) <= WALL_THICKNESS_M:
                    seen.add(j)
                    todo.append(j)
    return False


def _others(
    layout: Layout, index: int, actions: list[FixAction], new: int | None = None
) -> list[Segment]:
    """The walls a piece of wall `index`, or the new wall of action `new`, can be joined to, as the
    proposal's other actions leave them: removed walls gone, cut ones in pieces, new ones in."""
    n = len(layout.walls)
    removed = {a.index for a in actions if isinstance(a, RemoveWall)}
    cuts = {
        a.index: a for a in actions if isinstance(a, ShortenWall | OpenGap) and 0 <= a.index < n
    }
    out: list[Segment] = [
        (a.a, a.b) for i, a in enumerate(actions) if isinstance(a, AddWall) and i != new
    ]
    for j, w in enumerate(layout.walls):
        if j == index or j in removed:
            continue
        out += _Cut(w.a, w.b, cuts[j]).on_wall() if j in cuts else [(w.a, w.b)]
    return out


def _check_cut(layout: Layout, act: ShortenWall | OpenGap, actions: list[FixAction]) -> None:
    """ValueError with the reason if a piece the cut leaves is too short."""
    wall = layout.walls[act.index]
    cut = _Cut(wall.a, wall.b, act)
    short = cut.short(_others(layout, act.index, actions))
    if not short:
        return
    _, piece, joined = short[0]
    if isinstance(act, ShortenWall):
        what = f"shortening by {act.by_m} m"
    else:
        what = f"a {act.width_m} m gap at {act.at_m} m"
    least = (
        f"(at least {_MIN_PIECE_M} m)"
        if joined
        else f"standing alone (at least {_MIN_ALONE_M:g} m)"
    )
    instead = (
        "shorten the wall from that end instead"
        if len(short) < len(cut.spans)
        else "remove the wall instead"
    )
    raise ValueError(
        f"wall {act.index} is {cut.total:.1f} m long: {what} leaves a piece of {piece:.2f} m "
        f"{least}; {instead}"
    )


def _settled(layout: Layout, act: OpenGap, actions: list[FixAction]) -> FixAction:
    """A gap leaving one piece too short, widened to that wall end: a shortening."""
    wall = layout.walls[act.index]
    cut = _Cut(wall.a, wall.b, act)
    if not 0 < act.at_m < cut.total:
        return act
    short = cut.short(_others(layout, act.index, actions))
    if len(short) != 1:
        return act
    (_, lo), (hi, _) = cut.spans
    end, by_m = ("a", hi) if short[0][0] == 0 else ("b", cut.total - lo)
    return ShortenWall(action="shorten_wall", index=act.index, end=end, by_m=by_m)


def settle_cuts(layout: Layout, actions: list[FixAction]) -> list[FixAction]:
    """The proposal with each gap that leaves one piece too short made a shortening from that end:
    the stub goes with the gap. Other short pieces are the round check's to refuse."""
    # Each pass judges every gap against the cuts as the last pass settled them; a gap only ever
    # becomes a shortening, so the passes end within one per action.
    for _ in range(len(actions)):
        settled = [
            _settled(layout, a, actions)
            if isinstance(a, OpenGap) and 0 <= a.index < len(layout.walls)
            else a
            for a in actions
        ]
        if settled == actions:
            break
        actions = settled
    return actions


def _grown(wall: Segment, to_m: float) -> Segment:
    """The wall with both ends moved out evenly to `to_m` long, its centre where it was."""
    (a, b), n = wall, _length(*wall)
    dx, dy = (b[0] - a[0]) * (to_m - n) / 2 / n, (b[1] - a[1]) * (to_m - n) / 2 / n
    return (a[0] - dx, a[1] - dy), (b[0] + dx, b[1] + dy)


def lengthened(wall: Segment, others: list[Segment], to_m: float = _MIN_ALONE_M) -> Segment:
    """A wall standing alone under the alone minimum grown to `to_m` (at least that minimum)
    around its centre; any other wall as it is."""
    if _length(*wall) >= _MIN_ALONE_M - 1e-9 or _held(wall, others):
        return wall
    return _grown(wall, to_m)


def settle_new_walls(layout: Layout, actions: list[FixAction]) -> list[FixAction]:
    """The proposal with each new wall standing alone under 2 m grown to 2 m around its centre.

    Each is judged against the others as drawn, so the order of the actions doesn't matter."""
    out: list[FixAction] = []
    for i, act in enumerate(actions):
        if isinstance(act, AddWall):
            a, b = lengthened((act.a, act.b), _others(layout, -1, actions, new=i))
            if (a, b) != (act.a, act.b):
                act = AddWall(action="add_wall", a=a, b=b)
        out.append(act)
    return out


def _check_new_wall(layout: Layout, i: int, act: AddWall, actions: list[FixAction]) -> None:
    """ValueError with the reason if the new wall stands alone under the alone minimum."""
    length = _length(act.a, act.b)
    if length >= _MIN_ALONE_M - 1e-9 or _held((act.a, act.b), _others(layout, -1, actions, new=i)):
        return
    raise ValueError(
        f"a new wall {length:.2f} m long touching no other wall reads as a post "
        f"(at least {_MIN_ALONE_M:g} m standing alone); make it at least {_MIN_ALONE_M:g} m "
        "or join it to a wall"
    )


def check_round(
    layout: Layout,
    round_no: int,
    actions: list[FixAction],
    drawn: list[FixAction] | None = None,
) -> None:
    """Refuse unless 1-3 actions, each of the round's own kind, name existing covers and walls.

    One proposal changes a wall at most once and changes no cover it removes, and no wall piece
    or new wall ends up too short. Cuts are judged against `drawn` (the same actions with the new
    walls as drawn).
    """
    if not 1 <= len(actions) <= MAX_ACTIONS:
        raise ActionRefused(f"a proposal is 1 to {MAX_ACTIONS} actions")
    changed: dict[tuple[str, int], int] = {}
    removed: dict[int, int] = {}
    for i, act in enumerate(actions):
        if reason := _kind_refusal(act.action, round_no):
            raise ActionRefused(f"action {i}: {reason}", *_WRONG_KIND)
        if isinstance(act, _COVER_INDEX_ACTIONS) and not 0 <= act.index < len(layout.covers):
            raise ActionRefused(
                f"action {i}: cover {act.index} does not exist (the map has {len(layout.covers)})",
                "no_shape",
                "it names a cover the map doesn't have",
            )
        if isinstance(act, _WALL_INDEX_ACTIONS) and not 0 <= act.index < len(layout.walls):
            raise ActionRefused(
                f"action {i}: wall {act.index} does not exist (the map has {len(layout.walls)})",
                "no_shape",
                "it names a wall the map doesn't have",
            )
        if isinstance(act, (*_COVER_INDEX_ACTIONS, *_WALL_INDEX_ACTIONS)):
            kind = "wall" if isinstance(act, _WALL_INDEX_ACTIONS) else "cover"
            clash = None
            if (kind, act.index) in changed and isinstance(act, _ONCE_ACTIONS):
                clash = f"is already changed by action {changed[kind, act.index]}"
            elif kind == "cover" and act.index in removed:
                clash = f"is already removed by action {removed[act.index]}"
            if clash:
                raise ActionRefused(
                    f"action {i}: {kind} {act.index} {clash}",
                    "changed_twice",
                    f"it changes the same {kind} twice",
                )
            changed.setdefault((kind, act.index), i)
            if isinstance(act, RemoveCover):
                removed[act.index] = i
        if isinstance(act, ShortenWall | OpenGap):
            try:
                _check_cut(layout, act, drawn or actions)
            except ValueError as err:
                raise ActionRefused(
                    f"action {i}: {err}", "short_piece", "it would leave a piece of wall too short"
                ) from err
        if isinstance(act, AddWall):
            try:
                _check_new_wall(layout, i, act, actions)
            except ValueError as err:
                raise ActionRefused(
                    f"action {i}: {err}", "short_wall", "it adds a wall too short to stand alone"
                ) from err


def _centre(points: list[Point]) -> Point:
    xs, ys = zip(*points, strict=True)
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def _apply_one(data: dict, act: FixAction) -> None:
    markers, covers = data["markers"], data["covers"]
    match act:
        case MoveSpawn():
            markers[f"spawn_{act.spawn}"] = act.to
        case MoveObjective():
            markers["objective"] = act.to
        case AddCover():
            covers.append({"points": act.outline(), "height": act.height})
        case MoveCover():
            dx, dy = act.by
            cover = covers[act.index]
            cover["points"] = [(x + dx, y + dy) for x, y in cover["points"]]
        case ResizeCover():
            cover = covers[act.index]
            cx, cy = _centre(cover["points"])
            cover["points"] = [
                (cx + (x - cx) * act.factor, cy + (y - cy) * act.factor) for x, y in cover["points"]
            ]
        case SetCoverHeight():
            covers[act.index]["height"] = act.height
        case AddWall():
            data["walls"].append([{"a": act.a, "b": act.b}])
        case ShortenWall() | OpenGap():
            slot = data["walls"][act.index]
            pieces = _Cut(slot[0]["a"], slot[0]["b"], act).pieces()
            slot[:] = [{"a": a, "b": b} for a, b in pieces]
        case RemoveWall():
            data["walls"][act.index] = []
        case RemoveCover():
            covers[act.index] = None


def _first_problem(err: ValidationError) -> str:
    return _short_message(err.errors()[0]["msg"]).split("; ")[0]


def _invalid(err: ValidationError) -> tuple[str, str]:
    """The code and plain sentence for a layout the change would make invalid."""
    if "is outside the map" in _first_problem(err):
        return "off_sheet", "it would put a point outside the map"
    return "invalid", "it would make a map that isn't valid"


def _start(layout: Layout) -> dict:
    """Layout data in which each wall is a slot of pieces, so indices stay those of the input."""
    data = layout.model_dump()
    data["walls"] = [[w] for w in data["walls"]]
    return data


def _layout_data(data: dict) -> dict:
    return {
        **data,
        "walls": [w for slot in data["walls"] for w in slot],
        "covers": [c for c in data["covers"] if c is not None],
    }


def covers_after(layout: Layout, actions: list[FixAction]) -> list[list[Point]] | None:
    """The cover outlines after the actions, unchecked; None when one names a missing cover."""
    data = _start(layout)
    try:
        for act in actions:
            if isinstance(act, AddCover | MoveCover | ResizeCover | RemoveCover):
                _apply_one(data, act)
    except IndexError, TypeError:
        return None
    return [c["points"] for c in data["covers"] if c is not None]


def removed_covers(actions: list[FixAction]) -> frozenset[int]:
    """The indices of the covers the actions remove."""
    return frozenset(act.index for act in actions if isinstance(act, RemoveCover))


def apply_actions(layout: Layout, round_no: int, actions: list[FixAction]) -> Layout:
    """The layout after the actions; the input is unchanged. Indices name its covers and walls.

    A split wall's pieces stay in its place in the list; new walls go at the end. The covers
    kept stay in order, new ones go at the end.
    """
    check_round(layout, round_no, actions)
    data = _start(layout)
    for act in actions:
        _apply_one(data, act)
    try:
        return Layout.model_validate(_layout_data(data))
    except ValidationError as err:
        final = err
    # Blame the first action after which the layout is already invalid (else the last one).
    data = _start(layout)
    for i, act in enumerate(actions):
        _apply_one(data, act)
        try:
            Layout.model_validate(_layout_data(data))
        except ValidationError as step_err:
            raise ActionRefused(
                f"action {i} ({act.action}): {_first_problem(step_err)}", *_invalid(step_err)
            ) from step_err
    last = len(actions) - 1
    raise ActionRefused(
        f"action {last} ({actions[last].action}): {_first_problem(final)}", *_invalid(final)
    ) from final
