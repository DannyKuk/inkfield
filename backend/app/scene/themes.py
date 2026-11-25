"""Themes as data: colours, materials and sizes the generators read (nothing is hard-coded in them).

Colours are linear RGB 0-1. Heights and sizes are metres. A new theme (#69) is another entry in
`THEMES`; the generators in `generators.py` only read these fields.
"""

from pydantic import BaseModel, ConfigDict

RGB = tuple[float, float, float]


class Material(BaseModel):
    model_config = ConfigDict(frozen=True)

    rgb: RGB
    rough: float = 0.8
    metal: float = 0.0


class Theme(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    sky: RGB
    floor: Material
    floor_margin_m: float  # floor extends this far past the map on every side
    wall_panels: tuple[Material, ...]  # one is picked per panel
    wall_panel_m: float  # target panel length
    wall_height_m: float
    wall_thickness_m: float
    wall_trim: Material  # base strip
    wall_trim_height_m: float
    wall_rail: Material  # strip on top
    low_cover_items: tuple[Material, ...]  # crates
    low_cover_step_m: float
    low_cover_size_m: tuple[float, float]  # crate edge, min and max (max <= low_cover_height_m)
    low_cover_height_m: float  # total height of low cover: ~1 m, blocks movement, not sight
    full_cover_items: tuple[Material, ...]  # containers
    full_cover_height_m: float
    full_cover_roof: Material
    marker_radius_m: float
    marker_colors: dict[str, RGB]  # marker kind -> colour


INDUSTRIAL = Theme(
    name="industrial",
    sky=(0.55, 0.62, 0.70),
    floor=Material(rgb=(0.32, 0.33, 0.34), rough=0.95),
    floor_margin_m=4.0,
    wall_panels=(
        Material(rgb=(0.55, 0.56, 0.57), rough=0.9),
        Material(rgb=(0.50, 0.51, 0.52), rough=0.9),
        Material(rgb=(0.60, 0.60, 0.60), rough=0.9),
    ),
    wall_panel_m=2.5,
    wall_height_m=3.5,
    wall_thickness_m=0.4,
    wall_trim=Material(rgb=(0.85, 0.65, 0.10), rough=0.6),
    wall_trim_height_m=0.3,
    wall_rail=Material(rgb=(0.20, 0.22, 0.24), rough=0.4, metal=0.8),
    low_cover_items=(
        Material(rgb=(0.55, 0.38, 0.20), rough=0.85),
        Material(rgb=(0.48, 0.33, 0.18), rough=0.85),
        Material(rgb=(0.60, 0.43, 0.24), rough=0.85),
    ),
    low_cover_step_m=1.1,
    low_cover_size_m=(0.8, 1.0),
    low_cover_height_m=1.0,
    full_cover_items=(
        Material(rgb=(0.12, 0.35, 0.55), rough=0.5, metal=0.4),
        Material(rgb=(0.65, 0.20, 0.15), rough=0.5, metal=0.4),
        Material(rgb=(0.20, 0.45, 0.25), rough=0.5, metal=0.4),
    ),
    full_cover_height_m=2.6,
    full_cover_roof=Material(rgb=(0.20, 0.22, 0.24), rough=0.4, metal=0.8),
    marker_radius_m=2.0,
    marker_colors={
        "spawn_a": (0.15, 0.4, 0.95),
        "spawn_b": (0.9, 0.2, 0.15),
        "objective": (1.0, 0.8, 0.1),
    },
)

THEMES: dict[str, Theme] = {INDUSTRIAL.name: INDUSTRIAL}
