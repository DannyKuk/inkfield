"""Themes as data: colours (linear RGB 0-1), materials and sizes (metres) the generators read."""

from pydantic import BaseModel, ConfigDict

RGB = tuple[float, float, float]


def sky_hex(rgb: RGB) -> str:
    """A linear colour as sRGB hex (`#rrggbb`), the way a browser shows it."""

    def encode(c: float) -> int:
        c = min(1.0, max(0.0, c))
        s = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        return round(s * 255)

    return "#" + "".join(f"{encode(c):02x}" for c in rgb)


class Material(BaseModel):
    model_config = ConfigDict(frozen=True)

    rgb: RGB
    rough: float = 0.8
    metal: float = 0.0
    emit: float = 0.0  # glow strength; 0 is none


class Lighting(BaseModel):
    """Sun and sky of the preview; `Theme.sky` is the background colour."""

    model_config = ConfigDict(frozen=True)

    sun_color: RGB
    sun_energy: float
    sun_softness_deg: float  # larger blurs shadow edges
    sun_elevation_deg: float  # above the horizon
    sun_azimuth_deg: float  # turn around the vertical axis
    ambient: float  # strength of the sky light
    exposure: float  # stops added to the image


class Props(BaseModel):
    """Look of the props (crate, barrel, sandbags, lamp, rock) in one theme."""

    model_config = ConfigDict(frozen=True)

    crates: tuple[Material, ...]  # one is picked per crate
    crate_strap: Material
    crate_bevel_m: float
    barrels: tuple[Material, ...]
    barrel_band: Material
    sandbags: tuple[Material, ...]
    sandbag_size_m: tuple[float, float, float]  # one bag: length, width, height
    sandbag_bevel_m: float
    lamp_pole: Material
    lamp_light: Material
    rocks: tuple[Material, ...]
    rock_bevel_m: float


class Fence(BaseModel):
    """Look of an approved fence's railing in one theme."""

    model_config = ConfigDict(frozen=True)

    post: Material
    post_m: float  # square post side; narrower if the strip is
    post_spacing_m: float  # at most this far apart, centre to centre
    post_bevel_m: float
    rail: Material
    rails: tuple[tuple[float, float, float], ...]  # each rail: top, width across, height (m)
    rail_bevel_m: float


class Theme(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    sky: RGB
    floor: Material
    floor_margin_m: float  # floor extends this far past the map on every side
    wall_panels: tuple[Material, ...]  # one is picked per panel
    wall_panel_m: float  # target panel length
    wall_panel_gap_m: float  # panels are this much shorter than their slot
    wall_panel_bevel_m: float
    wall_height_m: float
    wall_height_jitter_m: float  # each panel is up to this much lower (weathered tops)
    wall_thickness_m: float
    wall_trim: Material  # base strip
    wall_trim_height_m: float
    wall_rail: Material  # band along the wall
    wall_rail_height_m: float
    wall_rail_overhang_m: float  # extra width over the wall thickness
    wall_rail_drop_m: float  # how far the band sits below the top of the wall
    wall_rail_bevel_m: float
    low_cover_items: tuple[Material, ...]  # one is picked per block
    low_cover_height_m: float  # total height of low cover: ~1 m, blocks movement, not sight
    low_cover_bevel_m: float
    fence: Fence
    full_cover_items: tuple[Material, ...]  # containers
    full_cover_height_m: float
    full_cover_bevel_m: float
    full_cover_roof: Material
    full_cover_roof_inset_m: float  # roof outline sits this far inside the block's
    full_cover_roof_height_m: float
    marker_radius_m: float
    marker_colors: dict[str, RGB]  # marker kind -> colour
    lighting: Lighting
    props: Props


INDUSTRIAL = Theme(
    name="industrial",
    sky=(0.42, 0.50, 0.62),
    floor=Material(rgb=(0.23, 0.24, 0.25), rough=0.9),
    floor_margin_m=4.0,
    wall_panels=(
        Material(rgb=(0.62, 0.62, 0.60), rough=0.85),
        Material(rgb=(0.54, 0.55, 0.55), rough=0.85),
        Material(rgb=(0.68, 0.67, 0.64), rough=0.85),
    ),
    wall_panel_m=2.5,
    wall_panel_gap_m=0.04,
    wall_panel_bevel_m=0.02,
    wall_height_m=3.5,
    wall_height_jitter_m=0.0,
    wall_thickness_m=0.4,
    wall_trim=Material(rgb=(0.95, 0.68, 0.05), rough=0.55),
    wall_trim_height_m=0.3,
    wall_rail=Material(rgb=(0.20, 0.22, 0.24), rough=0.4, metal=0.8),
    wall_rail_height_m=0.1,
    wall_rail_overhang_m=0.08,
    wall_rail_drop_m=0.0,
    wall_rail_bevel_m=0.0,
    low_cover_items=(
        Material(rgb=(0.60, 0.38, 0.18), rough=0.8),
        Material(rgb=(0.52, 0.32, 0.15), rough=0.8),
        Material(rgb=(0.66, 0.44, 0.22), rough=0.8),
    ),
    low_cover_height_m=1.0,
    low_cover_bevel_m=0.0,
    fence=Fence(  # steel safety railing: dark posts, yellow rails and kick plate
        post=Material(rgb=(0.20, 0.22, 0.24), rough=0.4, metal=0.8),
        post_m=0.08,
        post_spacing_m=1.5,
        post_bevel_m=0.01,
        rail=Material(rgb=(0.95, 0.68, 0.05), rough=0.5, metal=0.3),
        rails=((1.0, 0.06, 0.06), (0.55, 0.05, 0.05), (0.15, 0.03, 0.15)),
        rail_bevel_m=0.01,
    ),
    full_cover_items=(
        Material(rgb=(0.08, 0.30, 0.60), rough=0.45, metal=0.5),
        Material(rgb=(0.70, 0.15, 0.10), rough=0.45, metal=0.5),
        Material(rgb=(0.14, 0.45, 0.22), rough=0.45, metal=0.5),
    ),
    full_cover_height_m=2.6,
    full_cover_bevel_m=0.03,
    full_cover_roof=Material(rgb=(0.20, 0.22, 0.24), rough=0.4, metal=0.8),
    full_cover_roof_inset_m=0.05,
    full_cover_roof_height_m=0.08,
    marker_radius_m=2.0,
    marker_colors={
        "spawn_a": (0.15, 0.4, 0.95),
        "spawn_b": (0.9, 0.2, 0.15),
        "objective": (1.0, 0.8, 0.1),
    },
    lighting=Lighting(
        sun_color=(1.0, 0.96, 0.88),
        sun_energy=4.0,
        sun_softness_deg=2.0,
        sun_elevation_deg=36.0,
        sun_azimuth_deg=40.0,
        ambient=0.75,
        exposure=0.0,
    ),
    props=Props(
        crates=(
            Material(rgb=(0.50, 0.36, 0.20), rough=0.9),
            Material(rgb=(0.42, 0.30, 0.17), rough=0.9),
            Material(rgb=(0.36, 0.40, 0.30), rough=0.7, metal=0.2),
        ),
        crate_strap=Material(rgb=(0.20, 0.22, 0.24), rough=0.4, metal=0.8),
        crate_bevel_m=0.02,
        barrels=(
            Material(rgb=(0.65, 0.20, 0.15), rough=0.5, metal=0.5),
            Material(rgb=(0.12, 0.35, 0.55), rough=0.5, metal=0.5),
            Material(rgb=(0.30, 0.32, 0.34), rough=0.5, metal=0.6),
        ),
        barrel_band=Material(rgb=(0.16, 0.17, 0.18), rough=0.4, metal=0.8),
        sandbags=(
            Material(rgb=(0.42, 0.40, 0.30), rough=1.0),
            Material(rgb=(0.36, 0.35, 0.26), rough=1.0),
        ),
        sandbag_size_m=(0.5, 0.3, 0.2),
        sandbag_bevel_m=0.06,
        lamp_pole=Material(rgb=(0.20, 0.22, 0.24), rough=0.4, metal=0.8),
        lamp_light=Material(rgb=(1.0, 0.85, 0.5), rough=0.3, emit=6.0),
        rocks=(
            Material(rgb=(0.40, 0.40, 0.41), rough=1.0),
            Material(rgb=(0.34, 0.34, 0.35), rough=1.0),
        ),
        rock_bevel_m=0.04,
    ),
)

# Sandstone walls with a weathered top, sandbag-brown low cover, adobe blocks.
DESERT = Theme(
    name="desert",
    sky=(0.95, 0.80, 0.62),
    floor=Material(rgb=(0.60, 0.42, 0.22), rough=1.0),
    floor_margin_m=4.0,
    wall_panels=(
        Material(rgb=(0.88, 0.70, 0.50), rough=0.95),
        Material(rgb=(0.80, 0.62, 0.44), rough=0.95),
        Material(rgb=(0.92, 0.76, 0.56), rough=0.95),
    ),
    wall_panel_m=1.2,
    wall_panel_gap_m=0.02,
    wall_panel_bevel_m=0.03,
    wall_height_m=3.5,
    wall_height_jitter_m=0.35,
    wall_thickness_m=0.4,
    wall_trim=Material(rgb=(0.50, 0.34, 0.20), rough=0.95),
    wall_trim_height_m=0.25,
    wall_rail=Material(rgb=(0.50, 0.34, 0.20), rough=0.9),
    wall_rail_height_m=0.12,
    wall_rail_overhang_m=0.08,
    wall_rail_drop_m=0.5,
    wall_rail_bevel_m=0.02,
    low_cover_items=(
        Material(rgb=(0.62, 0.52, 0.28), rough=1.0),
        Material(rgb=(0.55, 0.46, 0.25), rough=1.0),
        Material(rgb=(0.68, 0.58, 0.32), rough=1.0),
    ),
    low_cover_height_m=1.0,
    low_cover_bevel_m=0.04,
    fence=Fence(  # weathered timber: thick posts, three rough rails
        post=Material(rgb=(0.26, 0.17, 0.10), rough=0.95),
        post_m=0.14,
        post_spacing_m=2.0,
        post_bevel_m=0.02,
        rail=Material(rgb=(0.36, 0.25, 0.15), rough=0.95),
        rails=((0.95, 0.06, 0.12), (0.62, 0.06, 0.12), (0.29, 0.06, 0.12)),
        rail_bevel_m=0.015,
    ),
    full_cover_items=(
        Material(rgb=(0.78, 0.52, 0.34), rough=0.95),
        Material(rgb=(0.72, 0.46, 0.30), rough=0.95),
    ),
    full_cover_height_m=3.0,
    full_cover_bevel_m=0.04,
    full_cover_roof=Material(rgb=(0.50, 0.34, 0.20), rough=0.95),
    full_cover_roof_inset_m=0.1,
    full_cover_roof_height_m=0.2,
    marker_radius_m=2.0,
    marker_colors={
        "spawn_a": (0.15, 0.4, 0.95),
        "spawn_b": (0.9, 0.2, 0.15),
        "objective": (1.0, 0.8, 0.1),
    },
    lighting=Lighting(
        sun_color=(1.0, 0.82, 0.58),
        sun_energy=5.0,
        sun_softness_deg=3.0,
        sun_elevation_deg=28.0,
        sun_azimuth_deg=55.0,
        ambient=0.55,
        exposure=-0.2,
    ),
    props=Props(
        crates=(
            Material(rgb=(0.55, 0.40, 0.22), rough=0.95),
            Material(rgb=(0.48, 0.34, 0.19), rough=0.95),
        ),
        crate_strap=Material(rgb=(0.30, 0.22, 0.14), rough=0.9),
        crate_bevel_m=0.03,
        barrels=(
            Material(rgb=(0.45, 0.30, 0.17), rough=0.9),
            Material(rgb=(0.52, 0.36, 0.20), rough=0.9),
        ),
        barrel_band=Material(rgb=(0.24, 0.18, 0.12), rough=0.7, metal=0.4),
        sandbags=(
            Material(rgb=(0.66, 0.56, 0.36), rough=1.0),
            Material(rgb=(0.60, 0.50, 0.32), rough=1.0),
        ),
        sandbag_size_m=(0.55, 0.32, 0.22),
        sandbag_bevel_m=0.07,
        lamp_pole=Material(rgb=(0.30, 0.22, 0.14), rough=0.8),
        lamp_light=Material(rgb=(1.0, 0.75, 0.35), rough=0.3, emit=6.0),
        rocks=(
            Material(rgb=(0.66, 0.52, 0.36), rough=1.0),
            Material(rgb=(0.58, 0.45, 0.31), rough=1.0),
            Material(rgb=(0.72, 0.58, 0.40), rough=1.0),
        ),
        rock_bevel_m=0.05,
    ),
)

THEMES: dict[str, Theme] = {t.name: t for t in (INDUSTRIAL, DESERT)}
