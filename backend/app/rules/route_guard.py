"""What stops a route rule from measuring: a buried marker or an unreachable X."""

from app.rules.base import RuleContext, buried_text


def route_problem(ctx: RuleContext) -> str | None:
    """A plain-English reason the main routes can't be walked, or None when both exist."""
    m = ctx.layout.markers
    buried = ctx.unplaced(**{"spawn A": m.spawn_a, "spawn B": m.spawn_b, "X": m.objective})
    if buried:
        return buried_text(buried, "no route can be walked")
    cut_off = [f"spawn {name}" for name, route in ctx.main_routes.items() if route is None]
    if cut_off:
        return f"{' and '.join(cut_off)} can't walk to X: something blocks the way."
    return None
