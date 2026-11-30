"""Generators: `(theme, params, rng) -> shapes`, each with a pydantic params model."""

import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, Strict

from app.scene.primitives import Box, Disc, Primitive, Prism
from app.scene.themes import Material, Theme


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Limits for model tool calls only; layouts skip them (see build_trusted).
MAX_MAP_M = 500.0  # largest map edge and largest coordinate accepted
MAX_POINTS = 64  # polygon corners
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


Pt2 = tuple[float, float]
_CLEARANCE_SHARE = 0.4  # below half, so two corners closing on one edge can't meet


def _dist_to_segment(p: Pt2, a: Pt2, b: Pt2) -> float:
    ex, ey = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * ex + (p[1] - a[1]) * ey) / (ex * ex + ey * ey)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - a[0] - t * ex, p[1] - a[1] - t * ey)


def _properly_cross(a: Pt2, b: Pt2, c: Pt2, d: Pt2) -> bool:
    def side(p: Pt2, q: Pt2, r: Pt2) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _roof_is_clean(roof: list[Pt2], outline: list[Pt2]) -> bool:
    """No roof edge crosses the outline or another roof edge."""
    n = len(roof)
    roof_edges = [(roof[i], roof[(i + 1) % n]) for i in range(n)]
    outline_edges = [(outline[i], outline[(i + 1) % n]) for i in range(n)]
    for i, (a, b) in enumerate(roof_edges):
        if any(_properly_cross(a, b, c, d) for c, d in outline_edges):
            return False
        # edges i and j touch at a shared corner when adjacent
        if any(_properly_cross(a, b, c, d) for c, d in roof_edges[i + 2 : n - (i == 0)]):
            return False
    return True


def inset_polygon(pts: list[Pt2], d: float) -> list[Pt2]:
    """Move every corner inward along its bisector so each edge sits `d` inside (mitred)."""
    n = len(pts)
    area = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True))
    sign = 1 if area > 0 else -1  # inward normal is on the left for counter-clockwise outlines
    edges = [(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1]) for i in range(n)]
    lengths = [math.hypot(*e) for e in edges]
    if min(lengths) < 1e-9:
        return list(pts)
    d = min(d, 0.2 * min(lengths))  # short edges: never fold the outline over itself
    normals = [
        (-sign * ey / ln, sign * ex / ln) for (ex, ey), ln in zip(edges, lengths, strict=True)
    ]
    moves = []
    for i, (x, y) in enumerate(pts):
        n1, n2 = normals[i - 1], normals[i]
        k = d / max(
            1 + n1[0] * n2[0] + n1[1] * n2[1], 0.2
        )  # long spikes at sharp corners are capped
        mx, my = (n1[0] + n2[0]) * k, (n1[1] + n2[1]) * k
        # a reflex corner near a thin strip must not travel across it
        room = _CLEARANCE_SHARE * min(
            (
                _dist_to_segment((x, y), pts[j], pts[(j + 1) % n])
                for j in range(n)
                if j not in ((i - 1) % n, i)
            ),
            default=math.inf,
        )
        scale = min(1.0, room / math.hypot(mx, my)) if mx or my else 1.0
        moves.append((mx * scale, my * scale))
    # edges can still cross between corners (spikes thinner than the inset): shrink until clean
    for share in (*(0.5**k for k in range(10)), 0.0):
        roof = [
            (x + share * mx, y + share * my) for (x, y), (mx, my) in zip(pts, moves, strict=True)
        ]
        if _roof_is_clean(roof, pts):
            return roof
    return list(pts)


def wall(theme: Theme, p: WallParams, rng: random.Random) -> list[Primitive]:
    """Wall from a to b: panels with a base strip, and a band along it."""
    a, b = to_blender(p.a), to_blender(p.b)
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length < 0.05:
        return []
    top = p.height or theme.wall_height_m
    jitter = theme.wall_height_jitter_m if p.height is None else 0.0  # a requested height is exact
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
        material = rng.choice(theme.wall_panels)
        height = top - rng.uniform(0, jitter) if jitter else top  # no draw when flat
        out.append(
            Box(
                name="wall",
                material=material,
                center=(cx, cy, height / 2),
                size=(seg - theme.wall_panel_gap_m, thick, height),
                rot_z=ang,
                bevel=theme.wall_panel_bevel_m,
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
    rh = theme.wall_rail_height_m
    out.append(
        Box(
            name="rail",
            material=theme.wall_rail,
            center=(mx, my, top + rh / 2 - theme.wall_rail_drop_m),
            size=(total, thick + theme.wall_rail_overhang_m, rh),
            rot_z=ang,
            bevel=theme.wall_rail_bevel_m,
        )
    )
    return out


def edge_barrier(theme: Theme, a: Pt2, b: Pt2) -> list[Primitive]:
    """An invisible wall on the line a to b (layout metres): collision only, never drawn."""
    (ax, ay), (bx, by) = to_blender(a), to_blender(b)
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length < 0.05:
        return []
    height = theme.wall_height_m
    return [
        Box(
            name="barrier",
            material=theme.wall_trim,
            center=((ax + bx) / 2, (ay + by) / 2, height / 2),
            size=(length, theme.wall_thickness_m, height),
            rot_z=math.atan2(dy, dx),
        )
    ]


def low_cover(theme: Theme, p: LowCoverParams, rng: random.Random) -> list[Primitive]:
    """Low cover, 1 m high: one block of exactly the drawn footprint. Blocks movement, not sight."""
    return [
        Prism(
            name="low_cover",
            material=rng.choice(theme.low_cover_items),
            points=[to_blender(q) for q in p.points],
            z0=0,
            height=theme.low_cover_height_m,
            bevel=theme.low_cover_bevel_m,
        )
    ]


FENCE_MAX_WIDTH_M = 0.6  # a wider strip is no railing
FENCE_MIN_LENGTH_M = 0.5  # just over a fence's thickness: a shorter piece is a stub, a block
_RECT_TOLERANCE_M = 0.01


def fence_line(points: list[Pt2]) -> tuple[Pt2, Pt2, float] | None:
    """A rectangle's long centre line and its width (layout metres); None if not a rectangle."""
    if len(points) != 4:
        return None
    p0, p1, p2, p3 = points
    mid02 = ((p0[0] + p2[0]) / 2, (p0[1] + p2[1]) / 2)
    mid13 = ((p1[0] + p3[0]) / 2, (p1[1] + p3[1]) / 2)
    if math.dist(mid02, mid13) > _RECT_TOLERANCE_M:
        return None
    if abs(math.dist(p0, p2) - math.dist(p1, p3)) > _RECT_TOLERANCE_M:
        return None

    def mid(a: Pt2, b: Pt2) -> Pt2:
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)

    if math.dist(p0, p1) >= math.dist(p1, p2):
        return mid(p0, p3), mid(p1, p2), math.dist(p1, p2)
    return mid(p0, p1), mid(p3, p2), math.dist(p0, p1)


def fence(theme: Theme, p: LowCoverParams, rng: random.Random) -> list[Primitive]:
    """An approved fence: a railing, with a hidden 1 m block of the footprint for collision.

    A footprint that is not a narrow rectangle builds as plain low cover.
    """
    f = theme.fence
    line = fence_line([tuple(q) for q in p.points])
    if line is None or line[2] > FENCE_MAX_WIDTH_M:
        return low_cover(theme, p, rng)
    if math.dist(line[0], line[1]) < max(FENCE_MIN_LENGTH_M, 2 * f.post_m):
        return low_cover(theme, p, rng)
    (ax, ay), (bx, by), width = to_blender(line[0]), to_blender(line[1]), line[2]
    length = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / length, (by - ay) / length
    turn = math.atan2(uy, ux)

    def along(u: float) -> Pt2:
        return (ax + ux * u, ay + uy * u)

    out: list[Primitive] = [
        Prism(
            name="fence",
            material=f.post,
            points=[to_blender(q) for q in p.points],
            z0=0,
            height=theme.low_cover_height_m,
        )
    ]
    post = min(f.post_m, width)
    n = max(2, math.ceil((length - f.post_m) / f.post_spacing_m) + 1)
    for i in range(n):
        x, y = along(f.post_m / 2 + i * (length - f.post_m) / (n - 1))
        out.append(
            Box(
                name="fence_post",
                material=f.post,
                center=(x, y, theme.low_cover_height_m / 2),
                size=(f.post_m, post, theme.low_cover_height_m),
                rot_z=turn,
                bevel=f.post_bevel_m,
            )
        )
    x, y = along(length / 2)
    for top, across, tall in f.rails:
        out.append(
            Box(
                name="fence_rail",
                material=f.rail,
                center=(x, y, top - tall / 2),
                size=(length, min(across, width), tall),
                rot_z=turn,
                bevel=f.rail_bevel_m,
            )
        )
    return out


def full_cover(theme: Theme, p: FullCoverParams, rng: random.Random) -> list[Primitive]:
    """Full-height block (container-like) with a roof plate. Blocks movement and sight."""
    height = p.height or theme.full_cover_height_m
    pts = [to_blender(q) for q in p.points]
    roof = inset_polygon(pts, theme.full_cover_roof_inset_m)
    return [
        Prism(
            name="container",
            material=rng.choice(theme.full_cover_items),
            points=pts,
            z0=0,
            height=height,
            bevel=theme.full_cover_bevel_m,
        ),
        Prism(
            name="roof",
            material=theme.full_cover_roof,
            points=roof,
            z0=height,
            height=theme.full_cover_roof_height_m,
        ),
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

    def build_trusted(self, theme: Theme, params: dict, seed: int = 1) -> list[Primitive]:
        """Build from params `Layout` already validated, without the tool-call limits."""
        return self.fn(theme, self.params.model_construct(**params), random.Random(seed))


GENERATORS: dict[str, Generator] = {
    g.name: g
    for g in (
        Generator("wall", WallParams, wall),
        Generator("low_cover", LowCoverParams, low_cover),
        Generator("fence", LowCoverParams, fence),
        Generator("full_cover", FullCoverParams, full_cover),
        Generator("marker", MarkerParams, marker),
        Generator("floor", FloorParams, floor),
    )
}


def tool_schemas() -> list[dict]:
    return [g.tool_schema() for g in GENERATORS.values()]
