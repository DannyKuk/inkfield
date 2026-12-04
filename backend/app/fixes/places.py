"""Covers and walls named by their place on the map, for text the user reads, never by index."""

import math
import re
from collections import Counter
from collections.abc import Callable, Sequence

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


def _centre(points: Sequence[Point]) -> Point:
    xs, ys = zip(*points, strict=True)
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def _names(layout: Layout, shapes: list[tuple[str, Sequence[Point], bool]]) -> list[str]:
    """Each shape as "the <kind> <direction> <marker>"; shapes that share that name get the
    distance, and shapes that still share it their centre."""
    markers = layout.markers.model_dump()
    short, long, at = [], [], []
    for kind, points, closed in shapes:
        near = [(nearest(markers[key], points, closed), key, word) for key, word in MARKERS]
        point, key, word = min(near, key=lambda n: math.dist(markers[n[1]], n[0]))
        far = math.dist(markers[key], point)
        if far < AT_M:
            short.append(f"the {kind} at {word}")
            long.append(short[-1])
        else:
            where = f"{_direction(markers[key], point)} {word}"
            short.append(f"the {kind} {where}")
            long.append(f"the {kind} {_m(far)} m {where}")
        x, y = _centre(points)
        at.append(f"the {kind} at ({_m(x)}, {_m(y)})")
    shorts, longs = Counter(short), Counter(long)
    return [
        s if shorts[s] == 1 else (lg if longs[lg] == 1 else a)
        for s, lg, a in zip(short, long, at, strict=True)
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
        """`text` with "cover 2", "the covers 1 and 2", "walls 5-7" or "changed wall 9" named by
        place; "cover 2 m wide" and "cover 1x4 m" are sizes and stay. A capital stays."""

        def named(m: re.Match[str]) -> str:
            wall = m.group(3).lower() == "wall"
            one: Callable[[int], str] = self.wall if wall else self.cover
            indices = _indices(m.group(5))
            if indices is None or (m.group(4) and len(indices) < 2):
                return m.group(0)  # "covers 3 of the spots" is a verb, "walls 5 and 6 m" a size
            if any(not 0 <= i < len(self.walls if wall else self.covers) for i in indices):
                return m.group(0)  # "to cover 2 approaches" with no cover 2 is a verb
            names = [one(i) for i in indices]
            if m.group(2):
                names = [n.replace("the ", "the changed ", 1) for n in names]
            out = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
            return out[:1].upper() + out[1:] if m.group(0)[:1].isupper() else out

        return _SHAPES.sub(named, text)


_UNIT = r"(?:%|°|x\b|(?:c?m|km|s|metres?|meters?|seconds?|spots?|cells?|of|more|players?|sides?)\b)"
_SIZE = rf"\s*(?:x\s*\d|[-–]\s*\d+(?:\.\d+)?\s*{_UNIT})"  # "1x4", "0-1 m": a size, no index
_INDEX = rf"#?\d{{1,3}}(?!\d)(?!\.\d)(?!\s*{_UNIT})(?!{_SIZE})"
_ITEM = rf"{_INDEX}(?:\s*[-–]\s*{_INDEX})?"
_SHAPES = re.compile(
    rf"\b(the\s+)?(changed\s+)?(cover|wall)(s?)\s+"
    rf"({_ITEM}(?:\s*(?:,\s*(?:and|or)?|and|or|&)\s*{_ITEM})*)",
    re.IGNORECASE,
)
MAX_RANGE = 6  # a longer "covers 1-40" is not expanded


def _indices(listed: str) -> list[int] | None:
    """The indices of "1, 2 and 5-7"; None for a range too long or backwards to spell out."""
    out: list[int] = []
    for item in re.split(r"\s*(?:,\s*(?:and|or)?|and|or|&)\s*", listed.strip()):
        ends = [int(n) for n in re.findall(r"\d+", item)]
        if len(ends) == 2 and not 0 <= ends[1] - ends[0] < MAX_RANGE:
            return None
        out += range(ends[0], ends[-1] + 1)
    return out
