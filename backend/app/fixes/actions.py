"""Typed fix actions, the round check and applying them to a layout."""

import math
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator

from app.fixes.config import load_config
from app.layout import Height, Layout, Point, PositiveMetres, Size

_CONFIG = load_config()
MAX_ACTIONS: int = _CONFIG["proposal"]["max_actions"]
_FACTOR = _CONFIG["resize_cover"]
_SIDE = _CONFIG["add_cover"]
MAX_COVER_POINTS: int = _SIDE["max_points"]
_NEW_WALL = _CONFIG["add_wall"]
_MIN_PIECE_M: float = _CONFIG["wall_piece"]["min_length_m"]
_GAP = _CONFIG["open_gap"]


class ActionRefused(ValueError):
    """A proposal that breaks the round rules; the message is the one-line reason."""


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
_KIND_ROUND = {kind: rnd for rnd, kinds in ROUND_KINDS.items() for kind in kinds}
_COVER_INDEX_ACTIONS = (MoveCover, ResizeCover, SetCoverHeight, RemoveCover)
_WALL_INDEX_ACTIONS = (ShortenWall, OpenGap, RemoveWall)
# Indices mean the input layout, so naming a wall or cover twice is a clash, not a second change.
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


def _cut(a: Point, b: Point, act: ShortenWall | OpenGap) -> list[tuple[Point, Point]]:
    """The pieces a wall (a to b) becomes; ValueError with the reason if one is too short."""
    total = _length(a, b)
    ux, uy = ((b[0] - a[0]) / total, (b[1] - a[1]) / total) if total else (0.0, 0.0)

    def at(t: float) -> Point:
        # The kept ends are the wall's own points: recomputing them can drift off the map border.
        if t == 0.0:
            return a
        if t == total:
            return b
        return (a[0] + ux * t, a[1] + uy * t)

    # A piece is a stretch (start, end) along the wall, measured from its end a.
    if isinstance(act, ShortenWall):
        spans = [(0.0, total - act.by_m)] if act.end == "b" else [(act.by_m, total)]
        what = f"shortening by {act.by_m} m"
    else:
        lo, hi = act.at_m - act.width_m / 2, act.at_m + act.width_m / 2
        spans = [(0.0, lo), (hi, total)]
        what = f"a {act.width_m} m gap at {act.at_m} m"
    for start, end in spans:
        if end - start < _MIN_PIECE_M - 1e-9:
            piece = max(end - start, 0.0)
            raise ValueError(
                f"wall {act.index} is {total:.1f} m long: {what} leaves a piece of "
                f"{piece:.2f} m (at least {_MIN_PIECE_M} m)"
            )
    return [(at(start), at(end)) for start, end in spans]


def check_round(layout: Layout, round_no: int, actions: list[FixAction]) -> None:
    """Refuse unless 1-3 actions, each of the round's own kind, name existing covers and walls.

    One proposal changes a wall or cover at most once, and no wall piece ends up too short.
    """
    if not 1 <= len(actions) <= MAX_ACTIONS:
        raise ActionRefused(f"a proposal is 1 to {MAX_ACTIONS} actions")
    changed: dict[tuple[str, int], int] = {}
    for i, act in enumerate(actions):
        if reason := _kind_refusal(act.action, round_no):
            raise ActionRefused(f"action {i}: {reason}")
        if isinstance(act, _COVER_INDEX_ACTIONS) and not 0 <= act.index < len(layout.covers):
            raise ActionRefused(
                f"action {i}: cover {act.index} does not exist (the map has {len(layout.covers)})"
            )
        if isinstance(act, _WALL_INDEX_ACTIONS) and not 0 <= act.index < len(layout.walls):
            raise ActionRefused(
                f"action {i}: wall {act.index} does not exist (the map has {len(layout.walls)})"
            )
        if isinstance(act, _ONCE_ACTIONS):
            kind = "cover" if isinstance(act, RemoveCover) else "wall"
            if (kind, act.index) in changed:
                raise ActionRefused(
                    f"action {i}: {kind} {act.index} is already changed by action "
                    f"{changed[kind, act.index]}"
                )
            changed[kind, act.index] = i
        if isinstance(act, ShortenWall | OpenGap):
            wall = layout.walls[act.index]
            try:
                _cut(wall.a, wall.b, act)
            except ValueError as err:
                raise ActionRefused(f"action {i}: {err}") from err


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
            pieces = _cut(slot[0]["a"], slot[0]["b"], act)
            slot[:] = [{"a": a, "b": b} for a, b in pieces]
        case RemoveWall():
            data["walls"][act.index] = []
        case RemoveCover():
            covers[act.index] = None


def _first_problem(err: ValidationError) -> str:
    return _short_message(err.errors()[0]["msg"]).split("; ")[0]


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


def apply_actions(layout: Layout, round_no: int, actions: list[FixAction]) -> Layout:
    """The layout after the actions; the input is unchanged. Indices name its covers and walls.

    A split wall's pieces stay in its place in the list; new walls go at the end.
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
                f"action {i} ({act.action}): {_first_problem(step_err)}"
            ) from step_err
    last = len(actions) - 1
    raise ActionRefused(
        f"action {last} ({actions[last].action}): {_first_problem(final)}"
    ) from final
