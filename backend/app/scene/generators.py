"""Generator library: gameplay geometry as small functions the model can later call as tools.

Each generator has a typed signature `(theme, params, rng) -> list[Primitive]` and a pydantic
params model; the tool's JSON schema is generated from that model, so they cannot drift.
Params use the layout's coordinates (metres, origin top-left, y down). The returned shapes are
in Blender space: x = layout x, y = -layout y, z up (see docs/decisions/scene.md).
"""

import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, Strict, model_validator

from app.scene.primitives import Box, Disc, Primitive, Prism
from app.scene.themes import Material, Theme


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Bounds: these params come from a model's tool call, so they are checked here.
MAX_MAP_M = 500.0  # largest map edge and largest coordinate accepted
MAX_POINTS = 64  # polygon corners
MAX_LOW_COVER_BBOX_M2 = 2500.0  # ~2000 crates; a bigger footprint is almost certainly a mistake
WALL_HEIGHT_M = (2.5, 6.0)
FULL_COVER_HEIGHT_M = (2.5, 4.0)  # full cover blocks sight; ~3 m by contract

Coord = Annotated[float, Strict(), Field(ge=0, le=MAX_MAP_M, allow_inf_nan=False)]
Pt = tuple[Coord, Coord]
Footprint = Annotated[list[Pt], Field(min_length=3, max_length=MAX_POINTS)]


class WallParams(_Params):
    a: Pt = Field(description="Start of the wall, metres (0 to 500).")
    b: Pt = Field(description="End of the wall, metres (0 to 500).")
    height: Annotated[float, Strict(), Field(ge=WALL_HEIGHT_M[0], le=WALL_HEIGHT_M[1])] | None = (
        Field(None, description="Wall height in metres, 2.5 to 6; default from the theme.")
    )


class LowCoverParams(_Params):
    points: Footprint = Field(description="Footprint polygon, metres. At most 64 corners.")

    @model_validator(mode="after")
    def _not_huge(self) -> Self:
        xs, ys = [q[0] for q in self.points], [q[1] for q in self.points]
        if (max(xs) - min(xs)) * (max(ys) - min(ys)) > MAX_LOW_COVER_BBOX_M2:
            raise ValueError(f"low cover footprint is larger than {MAX_LOW_COVER_BBOX_M2:g} m2")
        return self


class FullCoverParams(_Params):
    points: Footprint = Field(description="Footprint polygon, metres. At most 64 corners.")
    height: (
        Annotated[float, Strict(), Field(ge=FULL_COVER_HEIGHT_M[0], le=FULL_COVER_HEIGHT_M[1])]
        | None
    ) = Field(None, description="Block height in metres, 2.5 to 4; default from the theme.")


class MarkerParams(_Params):
    kind: Literal["spawn_a", "spawn_b", "objective"]
    x: Coord = Field(description="Metres from the left edge.")
    y: Coord = Field(description="Metres from the top edge.")


class FloorParams(_Params):
    width: Annotated[float, Strict(), Field(gt=0, le=MAX_MAP_M)] = Field(
        description="Map width, metres (up to 500)."
    )
    depth: Annotated[float, Strict(), Field(gt=0, le=MAX_MAP_M)] = Field(
        description="Map depth, metres (up to 500)."
    )


def to_blender(p: tuple[float, float]) -> tuple[float, float]:
    """Layout (x right, y down) to Blender (x right, y up)."""
    return (p[0], -p[1])


def _centroid(pts: list[tuple[float, float]]) -> tuple[float, float]:
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def _inside(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    c = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            c = not c
    return c


def wall(theme: Theme, p: WallParams, rng: random.Random) -> list[Primitive]:
    """Wall from a to b: panels with a base strip, and a rail on top."""
    a, b = to_blender(p.a), to_blender(p.b)
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length < 0.05:
        return []
    height = p.height or theme.wall_height_m
    thick = theme.wall_thickness_m
    ang = math.atan2(dy, dx)
    ux, uy = dx / length, dy / length
    total = length + thick  # overlap at the corners
    n = max(1, round(total / theme.wall_panel_m))
    seg = total / n
    start = (a[0] - ux * thick / 2, a[1] - uy * thick / 2)
    th = theme.wall_trim_height_m
    out: list[Primitive] = []
    for i in range(n):
        off = seg * (i + 0.5)
        cx, cy = start[0] + ux * off, start[1] + uy * off
        out.append(
            Box(
                name="wall",
                material=rng.choice(theme.wall_panels),
                center=(cx, cy, height / 2),
                size=(seg - 0.04, thick, height),
                rot_z=ang,
                bevel=0.02,
            )
        )
        out.append(
            Box(
                name="trim",
                material=theme.wall_trim,
                center=(cx, cy, th / 2),
                size=(seg, thick + 0.04, th),
                rot_z=ang,
            )
        )
    mx, my = start[0] + ux * total / 2, start[1] + uy * total / 2
    out.append(
        Box(
            name="rail",
            material=theme.wall_rail,
            center=(mx, my, height + 0.05),
            size=(total, thick + 0.1, 0.1),
            rot_z=ang,
        )
    )
    return out


def low_cover(theme: Theme, p: LowCoverParams, rng: random.Random) -> list[Primitive]:
    """Fill the footprint with single crates, 1 m high at most: blocks movement, not sight."""
    poly = list(p.points)  # layout coordinates
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    step = theme.low_cover_step_m
    lo, hi = theme.low_cover_size_m
    out: list[Primitive] = []
    x = min(xs) + step / 2
    while x < max(xs):
        y = min(ys) + step / 2
        while y < max(ys):
            s = rng.uniform(lo, hi)
            h = s / 2
            corners = ((x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h))
            if all(_inside(cx, cy, poly) for cx, cy in corners):  # whole crate in the footprint
                bx, by = to_blender((x, y))
                out.append(
                    Box(
                        name="crate",
                        material=rng.choice(theme.low_cover_items),
                        center=(bx, by, s / 2),
                        size=(s, s, s),
                        bevel=0.03,
                    )
                )
            y += step
        x += step
    if not out:  # thin or small footprint: one low block of exactly the drawn shape
        out.append(
            Prism(
                name="crate",
                material=rng.choice(theme.low_cover_items),
                points=[to_blender(q) for q in poly],
                z0=0,
                height=theme.low_cover_height_m,
            )
        )
    return out


def full_cover(theme: Theme, p: FullCoverParams, rng: random.Random) -> list[Primitive]:
    """Full-height block (container-like) with a roof plate. Blocks movement and sight."""
    height = p.height or theme.full_cover_height_m
    pts = [to_blender(q) for q in p.points]
    cx, cy = _centroid(pts)
    roof = [((x - cx) * 0.97 + cx, (y - cy) * 0.97 + cy) for x, y in pts]
    return [
        Prism(
            name="container",
            material=rng.choice(theme.full_cover_items),
            points=pts,
            z0=0,
            height=height,
            bevel=0.03,
        ),
        Prism(name="roof", material=theme.full_cover_roof, points=roof, z0=height, height=0.08),
    ]


def marker(theme: Theme, p: MarkerParams, rng: random.Random) -> list[Primitive]:
    """Flat coloured pad on the floor: a disc for spawns, a cross for the objective."""
    mat = Material(rgb=theme.marker_colors[p.kind], rough=0.4)
    bx, by = to_blender((p.x, p.y))
    if p.kind == "objective":
        return [
            Box(name=p.kind, material=mat, center=(bx, by, 0.03), size=(3.0, 0.5, 0.06), rot_z=r)
            for r in (math.pi / 4, -math.pi / 4)
        ]
    return [
        Disc(
            name=p.kind,
            material=mat,
            center=(bx, by, 0.03),
            radius=theme.marker_radius_m,
            depth=0.06,
        )
    ]


def floor(theme: Theme, p: FloorParams, rng: random.Random) -> list[Primitive]:
    """Ground slab under the map, with a margin on every side."""
    m = theme.floor_margin_m * 2
    return [
        Box(
            name="floor",
            material=theme.floor,
            center=(p.width / 2, -p.depth / 2, -0.05),
            size=(p.width + m, p.depth + m, 0.1),
        )
    ]


@dataclass(frozen=True)
class Generator:
    name: str
    params: type[_Params]
    fn: Callable[[Any, Any, random.Random], list[Primitive]]

    @property
    def description(self) -> str:
        return (self.fn.__doc__ or "").strip()

    def tool_schema(self) -> dict:
        """Tool definition for a model: name, description and the params' JSON Schema."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.params.model_json_schema(),
        }

    def run(self, theme: Theme, params: dict | _Params, seed: int = 1) -> list[Primitive]:
        """Validate `params` (a dict from a tool call, or a model) and build the shapes."""
        parsed = params if isinstance(params, self.params) else self.params.model_validate(params)
        return self.fn(theme, parsed, random.Random(seed))


GENERATORS: dict[str, Generator] = {
    g.name: g
    for g in (
        Generator("wall", WallParams, wall),
        Generator("low_cover", LowCoverParams, low_cover),
        Generator("full_cover", FullCoverParams, full_cover),
        Generator("marker", MarkerParams, marker),
        Generator("floor", FloorParams, floor),
    )
}


def tool_schemas() -> list[dict]:
    return [g.tool_schema() for g in GENERATORS.values()]
