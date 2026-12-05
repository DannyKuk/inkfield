"""The known layouts the eval sketches are drawn from: the arena fixture and eight authored maps."""

import json
from math import hypot
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
SIZE = (80.0, 60.0)
LETTER_CLEAR_M = 1.0  # a letter's box keeps this far from every drawn stroke
LETTER_BOX_M = (3.3, 4.0)  # as the pen draws a letter


def box(x0, y0, x1, y1) -> list[dict]:
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return [{"a": list(a), "b": list(b)} for a, b in zip(pts, pts[1:], strict=False)]


def line(*pts) -> list[dict]:
    return [{"a": list(a), "b": list(b)} for a, b in zip(pts, pts[1:], strict=False)]


def cover(cx, cy, w, h, height) -> dict:
    pts = [[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2]]
    pts += [[cx + w / 2, cy + h / 2], [cx - w / 2, cy + h / 2]]
    return {"points": pts, "height": height}


def layout(walls, covers, a, b, x) -> dict:
    markers = {"spawn_a": list(a), "spawn_b": list(b), "objective": list(x)}
    return {
        "version": 1,
        "size_m": list(SIZE),
        "walls": walls,
        "covers": covers,
        "markers": markers,
    }


def authored() -> dict[str, dict]:
    outer = box(6, 6, 74, 54)
    return {
        "lanes": layout(
            outer + line((6, 22), (56, 22)) + line((74, 38), (24, 38)),
            [
                cover(30, 14, 4, 3.5, "low"),
                cover(62, 30, 4, 4, "low"),
                cover(20, 46, 4, 3.5, "low"),
                cover(44, 30, 12, 3.5, "full"),
            ],
            (13, 14),
            (67, 46),
            (40, 46),
        ),
        "rooms": layout(
            outer
            + line((40, 6), (40, 25))
            + line((40, 30), (40, 54))
            + line((6, 30), (20, 30))
            + line((26, 30), (54, 30))
            + line((60, 30), (74, 30)),
            [
                cover(22, 18, 4, 4, "low"),
                cover(22, 43, 4, 3.5, "low"),
                cover(58, 17, 12, 3.5, "full"),
                cover(58, 43, 4, 4, "low"),
            ],
            (14, 14),
            (66, 48),
            (47, 24),
        ),
        "courtyard": layout(
            outer
            + line((22, 26), (22, 20), (30, 20))
            + line((50, 20), (58, 20), (58, 26))
            + line((22, 34), (22, 40), (30, 40))
            + line((50, 40), (58, 40), (58, 34)),
            [
                cover(40, 30, 12.5, 4, "full"),
            ]
            + [cover(14, 30, 3.5, 3.5, "low"), cover(66, 30, 3.5, 3.5, "low")]
            + [cover(40, 12, 4, 3.5, "low"), cover(40, 48, 4, 3.5, "low")],
            (12, 12),
            (68, 48),
            (40, 22),
        ),
        "pillars": layout(
            outer + line((16, 19), (16, 41)) + line((64, 19), (64, 41)),
            [cover(x, y, 3.5, 3.5, "low") for x in (40, 50) for y in (12, 21, 39, 48)],
            (10, 30),
            (70, 30),
            (28, 30),
        ),
        "slabs": layout(
            outer + line((16, 19), (16, 41)) + line((64, 19), (64, 41)),
            [
                cover(30, 14, 12, 3, "full"),
                cover(30, 46, 12, 3, "full"),
                cover(46, 14, 12, 3, "full"),
                cover(46, 46, 12, 3, "full"),
                cover(60, 49, 12, 3, "full"),
            ],
            (10, 30),
            (70, 24),
            (56, 36),
        ),
        "zigzag": layout(
            outer + line((20, 10), (34, 28), (20, 46)) + line((60, 50), (46, 32), (60, 14)),
            [
                cover(40, 14, 4, 3.5, "low"),
                cover(12, 44, 4, 4, "low"),
                cover(68, 18, 4, 3.5, "low"),
                cover(40, 48, 12.5, 3.5, "full"),
            ],
            (12, 16),
            (68, 44),
            (40, 30),
        ),
        "bunker": layout(
            outer
            + line((20, 6), (20, 24), (34, 24))
            + line((46, 36), (60, 36), (60, 54))
            + line((28, 40), (28, 54))
            + line((52, 6), (52, 20)),
            [
                cover(40, 14, 4, 4, "low"),
                cover(14, 36, 12.5, 3.5, "full"),
                cover(66, 24, 12.5, 3.5, "full"),
                cover(40, 48, 4, 3.5, "low"),
            ],
            (12, 14),
            (68, 46),
            (40, 30),
        ),
        "ring": layout(
            outer
            + line((24, 16), (56, 16))
            + line((24, 44), (56, 44))
            + line((24, 16), (24, 26))
            + line((56, 44), (56, 34)),
            [
                cover(40, 30, 4, 4, "low"),
                cover(12, 30, 3.5, 4, "low"),
                cover(68, 30, 3.5, 4, "low"),
                cover(40, 10, 13, 3, "full"),
                cover(40, 50, 13, 3, "full"),
            ],
            (12, 12),
            (68, 48),
            (34, 30),
        ),
        "split": layout(
            outer + line((40, 6), (40, 22)) + line((40, 38), (40, 54)),
            [
                cover(24, 30, 4, 4, "low"),
                cover(56, 30, 4, 4, "low"),
                cover(22, 14, 12, 3.5, "full"),
                cover(58, 46, 12, 3.5, "full"),
            ],
            (12, 46),
            (68, 14),
            (40, 30),
        ),
    }


def all_layouts() -> dict[str, dict]:
    """Name to layout, in a fixed order: the arena fixture first."""
    out = {"arena": json.loads((FIXTURES / "arena.layout.json").read_text())}
    out.update(authored())
    return out


def _seg_dist(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1])


def narrowest_opening(lay: dict) -> float:
    """The shortest way from a free wall end to any other wall: the narrowest real gap."""
    walls = [(tuple(w["a"]), tuple(w["b"])) for w in lay["walls"]]
    best = float("inf")
    for i, (a, b) in enumerate(walls):
        for end in (a, b):
            others = [w for j, w in enumerate(walls) if j != i]
            dist = [_seg_dist(end, p, q) for p, q in others]
            if min(dist) > 0.05:  # not joined to another wall: a free end
                best = min(best, min(dist))
    return best


def stroke_points(lay: dict, step: float = 0.5) -> list[tuple[float, float]]:
    """Points along every wall and cover edge, metres."""
    pts = []
    edges = [(w["a"], w["b"]) for w in lay["walls"]]
    for c in lay["covers"]:
        ring = c["points"] + [c["points"][0]]
        edges += list(zip(ring, ring[1:], strict=False))
    for a, b in edges:
        n = max(1, int(hypot(b[0] - a[0], b[1] - a[1]) / step))
        pts += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
    return pts


def letter_clearance(lay: dict) -> float:
    """The least distance between a letter's box and a wall or cover stroke."""
    pts = stroke_points(lay)
    hw, hh = LETTER_BOX_M[0] / 2, LETTER_BOX_M[1] / 2
    worst = float("inf")
    for cx, cy in lay["markers"].values():
        for px, py in pts:
            dx, dy = max(abs(px - cx) - hw, 0.0), max(abs(py - cy) - hh, 0.0)
            worst = min(worst, hypot(dx, dy))
    return worst


def cover_clearance(lay: dict) -> float:
    """The least distance from a cover's outline to a wall or another cover's outline."""
    walls = [(tuple(w["a"]), tuple(w["b"])) for w in lay["walls"]]
    rings = [c["points"] + [c["points"][0]] for c in lay["covers"]]
    edges = [list(zip(r, r[1:], strict=False)) for r in rings]
    worst = float("inf")
    for i, ring in enumerate(rings):
        for p in ring:
            for a, b in walls:
                worst = min(worst, _seg_dist(p, a, b))
            for j, other in enumerate(edges):
                if j != i:
                    worst = min(worst, min(_seg_dist(p, a, b) for a, b in other))
    return worst


def _crossing(a, b, c, d) -> tuple[float, float] | None:
    """Where segments ab and cd cross (not just touch at an end), or None."""
    r, s = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if 0 < t < 1 and 0 < u < 1:
        return (a[0] + t * r[0], a[1] + t * r[1])
    return None


def wall_joints(lay: dict) -> list[tuple[float, float]]:
    """Every wall end and corner, and every place two walls cross: where a pen stroke is joined."""
    walls = [(tuple(w["a"]), tuple(w["b"])) for w in lay["walls"]]
    pts = [p for w in walls for p in w]
    for i, (a, b) in enumerate(walls):
        for c, d in walls[i + 1 :]:
            x = _crossing(a, b, c, d)
            if x:
                pts.append(x)
    return pts


def box_distance(p, centre) -> float:
    """How far a point is from a letter's box (0 inside it)."""
    dx = max(abs(p[0] - centre[0]) - LETTER_BOX_M[0] / 2, 0.0)
    dy = max(abs(p[1] - centre[1]) - LETTER_BOX_M[1] / 2, 0.0)
    return hypot(dx, dy)
