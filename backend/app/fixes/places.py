"""Covers and walls named by their place on the map, for text the user reads, never by index."""

import math
import re
from collections import Counter
from collections.abc import Sequence

from app.layout import Layout, Point

MARKERS = (("spawn_a", "spawn A"), ("spawn_b", "spawn B"), ("objective", "X"))
AT_M = 0.5  # nearer a marker than this, a shape is "at" it
# Counter-clockwise from the right, on the map as drawn (y down: "above" is a smaller y).
_SECTORS = ("right of", "above-right of", "above", "above-left of", "left of", "below-left of")
_SECTORS += ("below", "below-right of")


def _m(value: float) -> str:
    return f"{round(value, 1) + 0.0:g}"


def _on_segment(p: Point, a: Point, b: Point) -> Point:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2
    t = min(1.0, max(0.0, t))
    return (a[0] + t * dx, a[1] + t * dy)


def _inside(p: Point, outline: Sequence[Point]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(outline, [*outline[1:], outline[0]], strict=True):
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def nearest(p: Point, points: Sequence[Point], closed: bool) -> Point:
    """The shape's point nearest `p`: a polygon (`closed`, `p` inside is its own) or a segment."""
    if closed and _inside(p, points):
        return p
    edges = zip(points, [*points[1:], points[0]] if closed else points[1:], strict=False)
    return min((_on_segment(p, a, b) for a, b in edges), key=lambda q: math.dist(p, q))


def _direction(frm: Point, to: Point) -> str:
    angle = math.degrees(math.atan2(frm[1] - to[1], to[0] - frm[0]))
    return _SECTORS[round(angle / 45) % 8]


def _names(layout: Layout, shapes: list[tuple[str, Sequence[Point], bool]]) -> list[str]:
    """Each shape as "the <kind> <direction> <marker>"; shapes that share that name get the
    distance, and shapes that still share it are "one of the <kinds> ..."."""
    markers = layout.markers.model_dump()
    short, long, some = [], [], []
    for kind, points, closed in shapes:
        near = [(nearest(markers[key], points, closed), key, word) for key, word in MARKERS]
        point, key, word = min(near, key=lambda n: math.dist(markers[n[1]], n[0]))
        far = math.dist(markers[key], point)
        if far < AT_M:
            where = f"at {word}"
            short.append(f"the {kind} {where}")
            long.append(short[-1])
        else:
            where = f"{_m(far)} m {_direction(markers[key], point)} {word}"
            short.append(f"the {kind} {_direction(markers[key], point)} {word}")
            long.append(f"the {kind} {where}")
        some.append(f"one of the {kind}s {where}")
    shorts, longs = Counter(short), Counter(long)
    return [
        s if shorts[s] == 1 else (lg if longs[lg] == 1 else a)
        for s, lg, a in zip(short, long, some, strict=True)
    ]


class Places:
    """The names of one layout's covers and walls."""

    def __init__(self, layout: Layout) -> None:
        self.covers = _names(
            layout,
            [
                (f"{c.height} {'fence' if c.fence else 'cover'}", c.points, True)
                for c in layout.covers
            ],
        )
        self.walls = _names(layout, [("wall", [w.a, w.b], False) for w in layout.walls])

    def cover(self, index: int) -> str:
        return self.covers[index] if 0 <= index < len(self.covers) else "a cover"

    def wall(self, index: int) -> str:
        return self.walls[index] if 0 <= index < len(self.walls) else "a wall"

    def text(self, text: str) -> str:
        """A snap note with "cover 1", "wall 8" and "changed cover 1" named by place, a new
        shape without its coordinates."""

        def named(m: re.Match[str]) -> str:
            shapes = self.walls if m.group(2) == "wall" else self.covers
            i = int(m.group(3))
            if i >= len(shapes):
                return m.group(0)
            return shapes[i].replace("the ", "the changed ", 1) if m.group(1) else shapes[i]

        return _NEW_AT.sub("", _SHAPE.sub(named, text))


_SHAPE = re.compile(r"\b(changed\s+)?(cover|wall)\s+(\d{1,3})(?!\d)")
# A new shape's coordinates in a snap note: "the new cover at (3, 4)", "the new wall (1, 2)–(3, 4)".
_NEW_AT = re.compile(r"(?<=\bthe new cover) at \([^)]*\)|(?<=\bthe new wall) \([^)]*\)–\([^)]*\)")
