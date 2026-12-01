"""An approved fence builds as a railing over a hidden block of its footprint."""

import math

import pytest

from app.fixes.fences import AddBorder, border_pieces, fence_points
from app.layout import Layout
from app.scene.build import scene_spec
from app.scene.generators import GENERATORS
from app.scene.primitives import Box
from app.scene.themes import THEMES

GAP = fence_points((9.0, 14.0), (15.0, 14.0))
SLANTED = fence_points((6.0, 30.5), (8.0, 33.0))


def build(points, theme="industrial"):
    return GENERATORS["fence"].run(THEMES[theme], {"points": points})


def names(shapes) -> set[str]:
    return {s.name for s in shapes}


def box_corners(box: Box) -> list[tuple[float, float]]:
    """The box's footprint corners in layout metres."""
    (cx, cy, _), (sx, sy, _) = box.center, box.size
    c, s = math.cos(box.rot_z), math.sin(box.rot_z)
    out = []
    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        lx, ly = dx * sx / 2, dy * sy / 2
        out.append((cx + lx * c - ly * s, -(cy + lx * s + ly * c)))
    return out


def outside_by(p, poly) -> float:
    """How far p lies outside a convex polygon (0 inside)."""
    worst = 0.0
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1], strict=True))
    sign = 1 if area > 0 else -1
    for a, b in zip(poly, poly[1:] + poly[:1], strict=True):
        ex, ey = b[0] - a[0], b[1] - a[1]
        cross = (ex * (p[1] - a[1]) - ey * (p[0] - a[0])) * sign
        worst = max(worst, -cross / math.hypot(ex, ey))
    return worst


def scaled(points, factor):
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    return [(cx + (x - cx) * factor, cy + (y - cy) * factor) for x, y in points]


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize("points", [GAP, SLANTED], ids=["straight", "slanted"])
def test_a_fence_is_a_railing_inside_its_footprint_with_a_hidden_block_of_it(theme, points):
    shapes = build(points, theme)
    th = THEMES[theme]
    block, *parts = shapes
    assert block.name == "fence" and block.height == th.low_cover_height_m
    assert block.points == [(x, -y) for x, y in points]  # exactly the drawn footprint
    assert names(parts) == {"fence_post", "fence_rail"}
    for part in parts:
        assert all(outside_by(c, list(points)) < 1e-6 for c in box_corners(part)), part.name
    tops = [p.center[2] + p.size[2] / 2 for p in parts]
    assert max(tops) == pytest.approx(th.low_cover_height_m)
    assert min(p.center[2] - p.size[2] / 2 for p in parts) >= -1e-9


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_posts_stand_at_both_ends_and_no_farther_apart_than_the_theme_says(theme):
    f = THEMES[theme].fence
    posts = [s for s in build(GAP, theme) if s.name == "fence_post"]
    xs = sorted(p.center[0] for p in posts)
    assert xs[0] == pytest.approx(9.0 + f.post_m / 2) and xs[-1] == pytest.approx(
        15.0 - f.post_m / 2
    )
    assert max(b - a for a, b in zip(xs, xs[1:], strict=False)) <= f.post_spacing_m + 1e-9


@pytest.mark.parametrize(
    "points, railing",
    [
        (scaled(GAP, 1.5), True),  # resized: about 0.6 m wide, still a strip
        (scaled(GAP, 2.0), False),  # 0.8 m wide: no railing
        ([GAP[0], GAP[1], (GAP[2][0] + 0.5, GAP[2][1] + 0.3), GAP[3]], False),  # a corner dragged
        ([GAP[0], ((GAP[0][0] + GAP[1][0]) / 2, GAP[0][1]), *GAP[1:]], False),  # 5 corners
        (fence_points((9.0, 14.0), (9.1, 14.0)), False),  # shorter than two posts
        ([(p[0] + 3, p[1] - 2) for p in GAP], True),  # moved
    ],
    ids=["resized-1.5", "resized-2", "corner-dragged", "five-corners", "tiny", "moved"],
)
def test_only_a_narrow_rectangle_gets_a_railing_else_a_plain_low_block(points, railing):
    shapes = build(points)
    if railing:
        assert names(shapes) == {"fence", "fence_post", "fence_rail"}
    else:
        assert names(shapes) == {"low_cover"}
        assert shapes == GENERATORS["low_cover"].run(THEMES["industrial"], {"points": points})


def test_border_pieces_overlapping_at_a_corner_each_get_a_railing():
    border = AddBorder(points=[(2.0, 2.0), (12.0, 2.0), (12.0, 9.0)])
    for a, b in border_pieces(border):
        assert names(build(fence_points(a, b))) == {"fence", "fence_post", "fence_rail"}


def layout_with(cover: dict) -> Layout:
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [24, 16],
            "walls": [{"a": [2, 14], "b": [9, 14]}, {"a": [15, 14], "b": [22, 14]}],
            "covers": [cover],
            "markers": {"spawn_a": [5, 10], "spawn_b": [19, 10], "objective": [12, 7]},
        }
    )


def parts(layout: Layout) -> set[str]:
    return names(scene_spec(layout).primitives)


def test_the_scene_builds_a_flagged_low_cover_as_a_railing_and_nothing_else():
    fenced = layout_with({"points": GAP, "height": "low", "fence": True})
    assert {"fence", "fence_post", "fence_rail"} <= parts(fenced)
    assert "low_cover" not in parts(fenced)
    plain = layout_with({"points": GAP, "height": "low"})
    assert "low_cover" in parts(plain) and "fence" not in parts(plain)


def test_a_fence_raised_to_full_builds_as_full_cover():
    raised = layout_with({"points": GAP, "height": "full", "fence": True})
    assert "container" in parts(raised)
    assert not {"fence", "fence_post", "fence_rail", "low_cover"} & parts(raised)
