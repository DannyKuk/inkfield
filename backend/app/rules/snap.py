"""A layout's coordinates rounded to 1e-9 m, for rules code that must read float noise as drawn."""

from app.layout import Layout

Point = tuple[float, float]

SNAP_DECIMALS = 9  # a drawn value rounds to itself; 1–3 ulps off it round back to it


def snap(v: float) -> float:
    return round(v, SNAP_DECIMALS)


def snapped(layout: Layout) -> Layout:
    """A copy with the sheet size and every wall end, cover corner, marker and outside point
    rounded to 1e-9 m."""

    def pt(p: Point) -> Point:
        return (snap(p[0]), snap(p[1]))

    m = layout.markers
    return layout.model_copy(
        update={
            "size_m": pt(layout.size_m),  # alike, so a point on the sheet's edge stays on it
            "walls": [w.model_copy(update={"a": pt(w.a), "b": pt(w.b)}) for w in layout.walls],
            "covers": [
                c.model_copy(update={"points": [pt(q) for q in c.points]}) for c in layout.covers
            ],
            "markers": m.model_copy(
                update={k: pt(getattr(m, k)) for k in ("spawn_a", "spawn_b", "objective")}
            ),
            "outside": [pt(q) for q in layout.outside],
        }
    )
