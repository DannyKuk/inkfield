"""Typed fix actions for rounds 1-3, the round check and applying them to a layout."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator

from app.fixes.config import load_config
from app.layout import Height, Layout, Point, Size

_CONFIG = load_config()
MAX_ACTIONS: int = _CONFIG["proposal"]["max_actions"]
_FACTOR = _CONFIG["resize_cover"]
_SIDE = _CONFIG["add_cover"]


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
    points: list[Point] | None = Field(default=None, min_length=3)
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
            if not lo <= side <= hi:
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


FixAction = Annotated[
    MoveSpawn | MoveObjective | AddCover | MoveCover | ResizeCover | SetCoverHeight,
    Field(discriminator="action"),
]

# Round 4's wall actions slot in here and in _MODELS.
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
}
_KIND_ROUND = {kind: rnd for rnd, kinds in ROUND_KINDS.items() for kind in kinds}
_COVER_INDEX_ACTIONS = (MoveCover, ResizeCover, SetCoverHeight)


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
        if kind not in _MODELS:
            raise ActionRefused(f"action {i}: {kind} is not supported yet")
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


def check_round(layout: Layout, round_no: int, actions: list[FixAction]) -> None:
    """Refuse unless 1-3 actions, each of the round's own kind, name existing covers."""
    if not 1 <= len(actions) <= MAX_ACTIONS:
        raise ActionRefused(f"a proposal is 1 to {MAX_ACTIONS} actions")
    for i, act in enumerate(actions):
        if reason := _kind_refusal(act.action, round_no):
            raise ActionRefused(f"action {i}: {reason}")
        if isinstance(act, _COVER_INDEX_ACTIONS) and not 0 <= act.index < len(layout.covers):
            raise ActionRefused(
                f"action {i}: cover {act.index} does not exist (the map has {len(layout.covers)})"
            )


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


def _first_problem(err: ValidationError) -> str:
    return _short_message(err.errors()[0]["msg"]).split("; ")[0]


def apply_actions(layout: Layout, round_no: int, actions: list[FixAction]) -> Layout:
    """The layout after the actions in order; the input is unchanged. Indices name its covers."""
    check_round(layout, round_no, actions)
    data = layout.model_dump()
    for act in actions:
        _apply_one(data, act)
    try:
        return Layout.model_validate(data)
    except ValidationError as err:
        final = err
    # Blame the first action after which the layout is already invalid (else the last one).
    data = layout.model_dump()
    for i, act in enumerate(actions):
        _apply_one(data, act)
        try:
            Layout.model_validate(data)
        except ValidationError as step_err:
            raise ActionRefused(
                f"action {i} ({act.action}): {_first_problem(step_err)}"
            ) from step_err
    last = len(actions) - 1
    raise ActionRefused(
        f"action {last} ({actions[last].action}): {_first_problem(final)}"
    ) from final
