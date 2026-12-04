"""Prop generators (crate, barrel, sandbags, lamp, rock) with tool schemas; no placement rules."""

import math
import random
from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import Field, Strict

from app.scene.generators import Coord, Generator, _Params, to_blender
from app.scene.primitives import Box, Disc, Primitive, Prism
from app.scene.themes import Theme

Pt2 = tuple[float, float]


def _num(lo: float, hi: float):
    return Annotated[float, Strict(), Field(ge=lo, le=hi, allow_inf_nan=False)]


# Limits for model tool calls.
CRATE_SIZE_M = (0.4, 3.0)
BARREL_RADIUS_M = (0.2, 0.8)
BARREL_HEIGHT_M = (0.6, 2.0)
SANDBAG_LENGTH_M = (0.8, 6.0)
SANDBAG_LAYERS = (1, 3)
LAMP_HEIGHT_M = (2.0, 8.0)
ROCK_RADIUS_M = (0.3, 3.0)
LAMP_DETAIL_FROM_M = 5.0  # a lamp taller than this gets a thicker pole and a bigger light


# How far any shape can stand from (x, y) for a prop of that size, any turn or seed, as a text
# the model reads and as a formula; `reach_m` is the formula, `PROP_REACH_M` its value at the top.
REACH_TEXT = {
    "crate": "0.71 x size + 0.1 m",
    "barrel": "2.1 x radius + 0.02 m",
    "sandbag_stack": "0.5 x length + 0.5 m",
    "lamp": "1 m, or height / 5 m when taller than 5 m",
    "rock": "1.3 x radius",
}


def reach_m(name: str, params: Mapping[str, Any]) -> float:
    """The farthest any shape of this prop stands from its centre, for its size."""
    if name == "crate":
        return params["size"] * 0.71 + 0.1
    if name == "barrel":
        return params["radius"] * 2.1 + 0.02  # a pair, side by side
    if name == "sandbag_stack":
        return params["length"] * 0.5 + 0.5
    if name == "lamp":
        return lamp_detail(params["height"])
    if name == "rock":
        return params["radius"] * 1.3  # a cluster
    raise ValueError(f"Unknown prop {name!r}")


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
    """Crate: plain, strapped or stacked with a smaller one. Reach 0.71 x size + 0.1 m."""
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
    """Steel drum: plain, hooped or a pair. Reach 2.1 x radius + 0.02 m."""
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
    """Sandbags laid like bricks, straight or curved. Reach 0.5 x length + 0.5 m."""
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


def lamp_detail(height: float) -> float:
    """How much thicker than a 5 m lamp's the pole, base, arm and light are."""
    return max(1.0, height / LAMP_DETAIL_FROM_M)


def lamp(theme: Theme, p: LampParams, rng: random.Random) -> list[Primitive]:
    """Lamp post, light on top or on an arm. Reach 1 m, or height / 5 m over 5 m tall."""
    pr, f, h = theme.props, _Frame(p), p.height
    k = lamp_detail(h)
    base_x, base_y = f.at(0, 0)
    out: list[Primitive] = [
        Disc(
            name="lamp_base",
            material=pr.lamp_pole,
            center=(base_x, base_y, 0.06 * k),
            radius=0.2 * k,
            depth=0.12 * k,
        ),
        Disc(
            name="lamp_pole",
            material=pr.lamp_pole,
            center=(base_x, base_y, h / 2),
            radius=0.06 * k,
            depth=h,
        ),
    ]
    head_x, head_z = 0.0, h + 0.075 * k
    if p.variant == "arm":
        ax, ay = f.at(0.3 * k, 0)
        out.append(
            Box(
                name="lamp_arm",
                material=pr.lamp_pole,
                center=(ax, ay, h),
                size=(0.6 * k, 0.06 * k, 0.06 * k),
                rot_z=f.rot,
            )
        )
        head_x, head_z = 0.6 * k, h - 0.1 * k
    hx, hy = f.at(head_x, 0)
    out.append(
        Box(
            name="lamp_light",
            material=pr.lamp_light,
            center=(hx, hy, head_z),
            size=(0.35 * k, 0.35 * k, 0.15 * k),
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
    """Rock: two-tier boulder, low slab or cluster. Reach 1.3 x radius m."""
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

# The reach at the largest size of each tool: the most any call of it can need.
PROP_REACH_M = {
    "crate": round(reach_m("crate", {"size": CRATE_SIZE_M[1]}), 2),
    "barrel": round(reach_m("barrel", {"radius": BARREL_RADIUS_M[1]}), 2),
    "sandbag_stack": round(reach_m("sandbag_stack", {"length": SANDBAG_LENGTH_M[1]}), 2),
    "lamp": round(reach_m("lamp", {"height": LAMP_HEIGHT_M[1]}), 2),
    "rock": round(reach_m("rock", {"radius": ROCK_RADIUS_M[1]}), 2),
}


def prop_tool_schemas() -> list[dict]:
    return [g.tool_schema() for g in PROPS.values()]
