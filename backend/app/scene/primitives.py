"""What generators produce: plain shapes in Blender space (metres, z up).

Generators return these instead of touching Blender, so they are testable without it.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.scene.themes import Material


class _Shape(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    material: Material


class Box(_Shape):
    kind: Literal["box"] = "box"
    center: tuple[float, float, float]
    size: tuple[float, float, float]  # x, y, z extents before rotation
    rot_z: float = 0.0  # radians, counter-clockwise seen from above (Blender)
    bevel: float = 0.0


class Prism(_Shape):
    kind: Literal["prism"] = "prism"
    points: list[tuple[float, float]]  # footprint (Blender x, y)
    z0: float
    height: float
    bevel: float = 0.0


class Disc(_Shape):
    kind: Literal["disc"] = "disc"
    center: tuple[float, float, float]
    radius: float
    depth: float


Primitive = Annotated[Box | Prism | Disc, Field(discriminator="kind")]


class SceneSpec(BaseModel):
    """The JSON handed to the Blender script."""

    primitives: list[Primitive]
    size_m: tuple[float, float]  # map width and depth, for the preview camera
    sky: tuple[float, float, float]  # background colour of the preview
