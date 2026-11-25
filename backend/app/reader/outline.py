"""Drop ink outside the outer outline, so the paper edge and the desk are not walls.

The outline is a frame: a part that spans a good part of the page with ink along at least three of
its four sides. A frame drawn on all four sides is the outline; one with an open side (a U-shaped
building on a map without a frame) only if it encloses a good share of the other ink, else its
neighbours would be dropped. A frame close to the photo border and round another frame is the
paper edge, not the outline. Of the rest the outermost wins. A page without an outline drops
nothing. Sizes are shares of the image.
"""

from dataclasses import dataclass

from app.reader.parts import Part

OUTLINE_MIN_SPAN = 0.3  # a frame spans at least this share of the page, both ways
SIDE_COVER = 0.6  # a side counts if ink covers this share of its length
SIDES_MIN = 3  # a frame has at least this many sides
ENCLOSE_SHARE = 0.3  # a frame with an open side encloses at least this share of the other ink
EDGE_BAND = 0.15  # near the photo border: within this share of the image size
MARGIN = 0.015  # of the image width (1.2 m): a side drawn a little off the frame still counts
KEEP_SHARE = 0.5  # a part is kept if this share of its ink lies within the region

Box = tuple[int, int, int, int]  # left, top, right, bottom (px)


@dataclass(frozen=True)
class Frame:
    part: Part
    sides: int


def _frame(part: Part, width: int, height: int) -> Frame | None:
    if part.w < OUTLINE_MIN_SPAN * width or part.h < OUTLINE_MIN_SPAN * height:
        return None
    box = part.mask[part.y : part.y + part.h, part.x : part.x + part.w]
    bw, bh = max(3, round(0.1 * part.w)), max(3, round(0.1 * part.h))
    covers = (
        box[:bh].any(axis=0).mean(),
        box[-bh:].any(axis=0).mean(),
        box[:, :bw].any(axis=1).mean(),
        box[:, -bw:].any(axis=1).mean(),
    )
    sides = sum(c >= SIDE_COVER for c in covers)
    return Frame(part, sides) if sides >= SIDES_MIN else None


def _region(part: Part, margin: int) -> Box:
    return part.x - margin, part.y - margin, part.x + part.w + margin, part.y + part.h + margin


def _share_inside(part: Part, box: Box) -> float:
    left, top, right, bottom = (max(0, v) for v in box)
    return float(part.mask[top:bottom, left:right].sum()) / max(1, int(part.mask.sum()))


def _near_border(part: Part, width: int, height: int) -> bool:
    gaps = (
        part.x / width,
        part.y / height,
        (width - part.x - part.w) / width,
        (height - part.y - part.h) / height,
    )
    return sum(g <= EDGE_BAND for g in gaps) >= SIDES_MIN


def _inside(inner: Part, outer: Part) -> bool:
    return (
        inner.x >= outer.x
        and inner.y >= outer.y
        and inner.x + inner.w <= outer.x + outer.w
        and inner.y + inner.h <= outer.y + outer.h
    )


def keeps(part: Part, box: Box) -> bool:
    return _share_inside(part, box) >= KEEP_SHARE


def contains(box: Box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def outline_box(parts: list[Part], width: int, height: int) -> Box | None:
    """The region inside which ink counts, or None if the page has no outer outline."""
    frames = [f for p in parts if (f := _frame(p, width, height)) is not None]
    others = [p for p in parts if not any(p is f.part for f in frames)]
    total = sum(int(p.mask.sum()) for p in others)
    margin = round(MARGIN * width)
    best: Frame | None = None
    for frame in frames:
        part = frame.part
        if _near_border(part, width, height) and any(
            f is not frame and _inside(f.part, part) for f in frames
        ):
            continue  # the paper edge round the real frame
        if frame.sides < 4:
            box = _region(part, margin)
            enclosed = sum(_share_inside(p, box) * int(p.mask.sum()) for p in others)
            if total == 0 or enclosed / total < ENCLOSE_SHARE:
                continue
        if best is None or part.w * part.h > best.part.w * best.part.h:
            best = frame
    return None if best is None else _region(best.part, margin)
