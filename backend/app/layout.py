"""The layout every module reads and writes: metres, origin top-left, x right, y down."""

import json
from collections.abc import Sequence, Sized
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, Strict, field_validator, model_validator

from app.scene.themes import THEMES

# Strict: a JSON number only (12 and 12.0 are fine; "12" and true are not), finite.
Metres = Annotated[float, Strict(), Field(allow_inf_nan=False)]
PositiveMetres = Annotated[float, Strict(), Field(gt=0, allow_inf_nan=False)]
MAX_SIDE_M = 250.0  # rules and bots grid the map, so cost grows with its area
MapSide = Annotated[float, Strict(), Field(gt=0, le=MAX_SIDE_M, allow_inf_nan=False)]
Point = tuple[Metres, Metres]  # (x, y) in metres
Size = tuple[MapSide, MapSide]  # (width, depth) in metres
Height = Literal["low", "full"]  # low ~1 m: blocks movement, not sight; full ~3 m: blocks both
# Rule time grows with walls and cover edges; these keep a check to seconds, not minutes.
MAX_WALLS = 150
MAX_COVERS = 100
MAX_COVER_POINTS = 64  # one cover
MAX_ALL_COVER_POINTS = 400  # all covers together
MAX_OUTSIDE = 50  # one point per piece of ground the user called outside the map
SHOWN_PROBLEMS = 10  # points outside the map named in the error; the rest are counted


def _at_most(value: object, limit: int, what: str) -> object:
    """Counted before the items are checked, so a huge list is refused cheaply."""
    if isinstance(value, list | tuple) and len(value) > limit:
        raise ValueError(f"at most {limit} {what}; this has {len(value)}")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Wall(_Strict):
    """A straight wall segment from a to b (0.4 m thick, 3.5 m high when built)."""

    a: Point
    b: Point


class Cover(_Strict):
    """A closed cover shape (polygon), low or full height."""

    points: list[Point] = Field(min_length=3)
    height: Height
    # Left out of the JSON when false, so layouts and recordings without fences stay byte-equal.
    fence: Annotated[bool, Strict()] = Field(
        False,
        exclude_if=lambda fence: not fence,
        description="An approved fence: the scene builds a railing; rules and bots see low cover.",
    )

    @field_validator("points", mode="before")
    @classmethod
    def _not_too_many_points(cls, value: object) -> object:
        return _at_most(value, MAX_COVER_POINTS, "points in a cover")


class Markers(_Strict):
    """Exactly one of each: the keys are required and each holds a single point."""

    spawn_a: Point
    spawn_b: Point
    objective: Point


def over_a_cap(walls: Sized, covers: Sequence[Cover]) -> str | None:
    """What there is more of than a layout may have, in words; None if everything fits."""
    points = [len(c.points) for c in covers]
    counts = [
        (len(walls), MAX_WALLS, "walls"),
        (len(covers), MAX_COVERS, "covers"),
        (max(points, default=0), MAX_COVER_POINTS, "corners on one cover"),
        (sum(points), MAX_ALL_COVER_POINTS, "cover corners in all"),
    ]
    for count, most, what in counts:
        if count > most:
            return f"{count} {what}, and a map can have at most {most}"
    return None


class Layout(_Strict):
    version: Literal[1]
    size_m: Size
    walls: list[Wall]
    covers: list[Cover]
    markers: Markers
    theme: str | None = None
    outside: list[Point] = []  # the user said the cut-off ground at each point is outside the map

    @field_validator("theme")
    @classmethod
    def _theme_is_a_known_one(cls, value: str | None) -> str | None:
        if value is not None and value not in THEMES:
            raise ValueError(f"unknown theme; choose one of {sorted(THEMES)}")
        return value

    @field_validator("outside", mode="before")
    @classmethod
    def _not_too_many_outside_points(cls, value: object) -> object:
        return _at_most(value, MAX_OUTSIDE, "outside points")

    @field_validator("walls", mode="before")
    @classmethod
    def _not_too_many_walls(cls, value: object) -> object:
        return _at_most(value, MAX_WALLS, "walls")

    @field_validator("covers", mode="before")
    @classmethod
    def _not_too_many_covers(cls, value: object) -> object:
        return _at_most(value, MAX_COVERS, "covers")

    @field_validator("covers")
    @classmethod
    def _not_too_many_cover_points(cls, covers: list[Cover]) -> list[Cover]:
        total = sum(len(c.points) for c in covers)
        if total > MAX_ALL_COVER_POINTS:
            raise ValueError(
                f"at most {MAX_ALL_COVER_POINTS} cover points in all; this has {total}"
            )
        return covers

    @field_validator("version", mode="before")
    @classmethod
    def _version_is_the_integer_one(cls, value: object) -> object:
        # Literal[1] would also accept true and 1.0; the schema says the integer 1.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("version must be the integer 1")
        return value

    @model_validator(mode="after")
    def _points_inside_size(self) -> Self:
        width, depth = self.size_m
        named = [
            (f"walls[{i}].{end}", getattr(w, end)) for i, w in enumerate(self.walls) for end in "ab"
        ]
        named += [
            (f"covers[{i}].points[{j}]", p)
            for i, c in enumerate(self.covers)
            for j, p in enumerate(c.points)
        ]
        named += [(f"markers.{k}", getattr(self.markers, k)) for k in Markers.model_fields]
        named += [(f"outside[{i}]", p) for i, p in enumerate(self.outside)]
        bad = [
            f"{where} {p} is outside the map ({width} x {depth} m)"
            for where, p in named
            if not (0 <= p[0] <= width and 0 <= p[1] <= depth)
        ]
        if bad:
            more = [f"and {len(bad) - SHOWN_PROBLEMS} more"] if len(bad) > SHOWN_PROBLEMS else []
            raise ValueError("; ".join(bad[:SHOWN_PROBLEMS] + more))
        return self


def layout_schema() -> dict:
    """JSON Schema of the layout, for the frontend. Points inside size_m and the caps: code only."""
    return Layout.model_json_schema()


def layout_schema_text() -> str:
    """The exact text of the committed layout JSON Schema file."""
    return json.dumps(layout_schema(), indent=2) + "\n"
