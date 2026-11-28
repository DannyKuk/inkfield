"""Prop generators (crate, barrel, sandbags, lamp, rock) with tool schemas; no placement rules."""

import math
import random
from typing import Annotated, Literal

from pydantic import Field, Strict

from app.scene.generators import Coord, Generator, _Params, to_blender
from app.scene.primitives import Box, Disc, Primitive, Prism
from app.scene.themes import Theme

Pt2 = tuple[float, float]


def _num(lo: float, hi: float):
    return Annotated[float, Strict(), Field(ge=lo, le=hi, allow_inf_nan=False)]


# Limits for model tool calls. REACH_M is how far any shape of that prop can stand from (x, y).
CRATE_SIZE_M = (0.4, 1.6)
BARREL_RADIUS_M = (0.2, 0.45)
BARREL_HEIGHT_M = (0.6, 1.2)
SANDBAG_LENGTH_M = (0.8, 3.0)
SANDBAG_LAYERS = (1, 3)
LAMP_HEIGHT_M = (2.0, 5.0)
ROCK_RADIUS_M = (0.3, 1.5)

CRATE_REACH_M = round(CRATE_SIZE_M[1] * math.sqrt(2) / 2 + 0.1, 2)
BARREL_REACH_M = round(BARREL_RADIUS_M[1] * 2.1 + 0.02, 2)  # a pair, side by side
SANDBAG_REACH_M = 2.0
LAMP_REACH_M = 1.0
ROCK_REACH_M = round(ROCK_RADIUS_M[1] * 1.3, 2)  # a cluster

RotationDeg = Annotated[float, Strict(), Field(ge=0, le=360, allow_inf_nan=False)]


class _PropParams(_Params):
    x: Coord = Field(description="Centre of the prop, metres from the left edge (0 to 500).")
    y: Coord = Field(description="Centre of the prop, metres from the top edge (0 to 500).")
    rotation_deg: RotationDeg = Field(
        description="Turn in degrees, clockwise on the map (0 to 360); 0 lines up with the x axis."
    )


class CrateParams(_PropParams):
    size: _num(*CRATE_SIZE_M) = Field(
        description=f"Edge length of the crate in metres, {CRATE_SIZE_M[0]} to {CRATE_SIZE_M[1]}."
    )
    variant: Literal["plain", "banded", "stacked"] = Field(
        description="plain: one box; banded: with two straps; stacked: a smaller crate on top."
    )


class BarrelParams(_PropParams):
    radius: _num(*BARREL_RADIUS_M) = Field(
        description=f"Barrel radius in metres, {BARREL_RADIUS_M[0]} to {BARREL_RADIUS_M[1]}."
    )
    height: _num(*BARREL_HEIGHT_M) = Field(
        description=f"Barrel height in metres, {BARREL_HEIGHT_M[0]} to {BARREL_HEIGHT_M[1]}."
    )
    variant: Literal["plain", "banded", "pair"] = Field(
        description=(
            "plain: one barrel; banded: with hoops; "
            "pair: two banded barrels side by side along the x axis."
        )
    )


class SandbagParams(_PropParams):
    length: _num(*SANDBAG_LENGTH_M) = Field(
        description=f"Stack length in metres, {SANDBAG_LENGTH_M[0]} to {SANDBAG_LENGTH_M[1]}."
    )
    layers: Annotated[int, Strict(), Field(ge=SANDBAG_LAYERS[0], le=SANDBAG_LAYERS[1])] = Field(
        description=f"Bag rows, {SANDBAG_LAYERS[0]} to {SANDBAG_LAYERS[1]}."
    )
    variant: Literal["straight", "curved"] = Field(
        description=(
            "straight: a straight wall of bags along the x axis; curved: a quarter-circle arc "
            "that at rotation 0 opens toward the top of the map (its ends point up, "
            "the middle bulges down)."
        )
    )


class LampParams(_PropParams):
    height: _num(*LAMP_HEIGHT_M) = Field(
        description=f"Lamp height in metres, {LAMP_HEIGHT_M[0]} to {LAMP_HEIGHT_M[1]}."
    )
    variant: Literal["post", "arm"] = Field(
        description="post: the light sits on the pole; arm: the light hangs from a 0.6 m arm."
    )


class RockParams(_PropParams):
    radius: _num(*ROCK_RADIUS_M) = Field(
        description=f"Rock radius in metres, {ROCK_RADIUS_M[0]} to {ROCK_RADIUS_M[1]}."
    )
    variant: Literal["boulder", "slab", "cluster"] = Field(
        description="boulder: two tiers; slab: one low rock; cluster: one big, two small."
    )


class _Frame:
    """Local prop coordinates (x along the turn, y across) to Blender space."""

    def __init__(self, p: _PropParams):
        self.cx, self.cy = to_blender((p.x, p.y))
        self.rot = -math.radians(p.rotation_deg)  # clockwise on the map is clockwise from above

    def at(self, lx: float, ly: float) -> Pt2:
        c, s = math.cos(self.rot), math.sin(self.rot)
        return (self.cx + lx * c - ly * s, self.cy + lx * s + ly * c)


def crate(theme: Theme, p: CrateParams, rng: random.Random) -> list[Primitive]:
    """Crate: plain, strapped or stacked with a smaller one. Stays within 1.23 m of the point."""
    pr, f, s = theme.props, _Frame(p), p.size
    material = rng.choice(pr.crates)
    out: list[Primitive] = []

    def block(lx, ly, z0, size, turn=0.0):
        x, y = f.at(lx, ly)
        out.append(
            Box(
                name="crate",
                material=material,
                center=(x, y, z0 + size / 2),
                size=(size, size, size),
                rot_z=f.rot + turn,
                bevel=pr.crate_bevel_m,
            )
        )

    block(0, 0, 0, s)
    if p.variant == "banded":
        for lx in (-0.3 * s, 0.3 * s):
            x, y = f.at(lx, 0)
            out.append(
                Box(
                    name="crate_strap",
                    material=pr.crate_strap,
                    center=(x, y, s / 2 + 0.01),
                    size=(0.1 * s, s + 0.04, s + 0.02),
                    rot_z=f.rot,
                )
            )
    elif p.variant == "stacked":
        slack = 0.06 * s  # keeps the upper crate on the lower one even when turned
        block(
            rng.uniform(-slack, slack),
            rng.uniform(-slack, slack),
            s,
            0.7 * s,
            math.radians(rng.uniform(-15, 15)),
        )
    return out


def barrel(theme: Theme, p: BarrelParams, rng: random.Random) -> list[Primitive]:
    """Steel drum: plain, hooped or a pair. Stays within 0.97 m of the point."""
    pr, f, r, h = theme.props, _Frame(p), p.radius, p.height
    out: list[Primitive] = []

    def one(lx: float, hoops: bool) -> None:
        x, y = f.at(lx, 0)
        out.append(
            Disc(
                name="barrel",
                material=rng.choice(pr.barrels),
                center=(x, y, h / 2),
                radius=r,
                depth=h,
            )
        )
        if hoops:
            for z in (0.2 * h, 0.8 * h):
                out.append(
                    Disc(
                        name="barrel_band",
                        material=pr.barrel_band,
                        center=(x, y, z),
                        radius=r + 0.01,
                        depth=0.06,
                    )
                )

    if p.variant == "pair":
        one(-1.05 * r, True)
        one(1.05 * r, True)
    else:
        one(0, p.variant == "banded")
    return out


def sandbag_stack(theme: Theme, p: SandbagParams, rng: random.Random) -> list[Primitive]:
    """Sandbags laid like bricks, straight or curved. Stays within 2.0 m of the point."""
    pr, f = theme.props, _Frame(p)
    bl, bw, bh = pr.sandbag_size_m
    n = max(2, round(p.length / bl))
    out: list[Primitive] = []
    for layer in range(p.layers):
        count = n if layer % 2 == 0 else n - 1  # odd rows shift by half a bag
        for i in range(count):
            t = i - (count - 1) / 2  # bag index from the middle, in bag lengths
            if p.variant == "straight":
                lx, ly, turn = t * bl, 0.0, 0.0
            else:
                radius = n * bl / (math.pi / 2)  # arc length n*bl spans a quarter circle
                a = t * bl / radius
                lx, ly, turn = radius * math.sin(a), radius * (1 - math.cos(a)) - radius * 0.1, a
            x, y = f.at(lx, ly + rng.uniform(-0.02, 0.02))
            out.append(
                Box(
                    name="sandbag",
                    material=rng.choice(pr.sandbags),
                    center=(x, y, bh * (layer + 0.5)),
                    size=(bl, bw, bh),
                    rot_z=f.rot + turn + math.radians(rng.uniform(-4, 4)),
                    bevel=pr.sandbag_bevel_m,
                )
            )
    return out


def lamp(theme: Theme, p: LampParams, rng: random.Random) -> list[Primitive]:
    """Lamp post, light on top or on an arm. Stays within 1.0 m of the point."""
    pr, f, h = theme.props, _Frame(p), p.height
    base_x, base_y = f.at(0, 0)
    out: list[Primitive] = [
        Disc(
            name="lamp_base",
            material=pr.lamp_pole,
            center=(base_x, base_y, 0.06),
            radius=0.2,
            depth=0.12,
        ),
        Disc(
            name="lamp_pole",
            material=pr.lamp_pole,
            center=(base_x, base_y, h / 2),
            radius=0.06,
            depth=h,
        ),
    ]
    head_x, head_z = 0.0, h + 0.075
    if p.variant == "arm":
        ax, ay = f.at(0.3, 0)
        out.append(
            Box(
                name="lamp_arm",
                material=pr.lamp_pole,
                center=(ax, ay, h),
                size=(0.6, 0.06, 0.06),
                rot_z=f.rot,
            )
        )
        head_x, head_z = 0.6, h - 0.1
    hx, hy = f.at(head_x, 0)
    out.append(
        Box(
            name="lamp_light",
            material=pr.lamp_light,
            center=(hx, hy, head_z),
            size=(0.35, 0.35, 0.15),
            rot_z=f.rot,
            bevel=0.02,
        )
    )
    return out


def _rock_outline(f: _Frame, lx: float, ly: float, radius: float, rng: random.Random) -> list[Pt2]:
    """Irregular convex-ish outline around a local centre, in Blender space."""
    n = rng.randint(6, 9)
    step = 2 * math.pi / n
    pts = []
    for i in range(n):
        a = (i + rng.uniform(-0.35, 0.35)) * step
        r = radius * rng.uniform(0.65, 1.0)
        pts.append(f.at(lx + r * math.cos(a), ly + r * math.sin(a)))
    return pts


def rock(theme: Theme, p: RockParams, rng: random.Random) -> list[Primitive]:
    """Rock: two-tier boulder, low slab or cluster. Stays within 1.95 m of the point."""
    pr, f, r = theme.props, _Frame(p), p.radius
    material = rng.choice(pr.rocks)

    def tier(lx, ly, radius, z0, height) -> Primitive:
        return Prism(
            name="rock",
            material=material,
            points=_rock_outline(f, lx, ly, radius, rng),
            z0=z0,
            height=height,
            bevel=pr.rock_bevel_m,
        )

    if p.variant == "slab":
        return [tier(0, 0, r, 0, 0.35 * r)]
    if p.variant == "cluster":
        return [
            tier(0, 0, 0.7 * r, 0, 0.6 * r),
            tier(0.85 * r, 0.1 * r, 0.4 * r, 0, 0.35 * r),
            tier(-0.4 * r, 0.8 * r, 0.3 * r, 0, 0.25 * r),
        ]
    return [tier(0, 0, r, 0, 0.5 * r), tier(0.1 * r, -0.05 * r, 0.65 * r, 0.48 * r, 0.4 * r)]


PROPS: dict[str, Generator] = {
    g.name: g
    for g in (
        Generator("crate", CrateParams, crate),
        Generator("barrel", BarrelParams, barrel),
        Generator("sandbag_stack", SandbagParams, sandbag_stack),
        Generator("lamp", LampParams, lamp),
        Generator("rock", RockParams, rock),
    )
}

# Farthest a shape can stand from (x, y) for any params within the limits above.
PROP_REACH_M = {
    "crate": CRATE_REACH_M,
    "barrel": BARREL_REACH_M,
    "sandbag_stack": SANDBAG_REACH_M,
    "lamp": LAMP_REACH_M,
    "rock": ROCK_REACH_M,
}


def prop_tool_schemas() -> list[dict]:
    return [g.tool_schema() for g in PROPS.values()]
