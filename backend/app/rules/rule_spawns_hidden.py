"""Rule 2: the two spawns can't see each other."""

from app.rules.base import RuleContext, RuleResult, rule

NAME = "Spawns can't see each other"


@rule(2)
def spawns_hidden(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("spawns_hidden")
    markers = ctx.layout.markers
    where = [markers.spawn_a, markers.spawn_b]
    buried = ctx.unplaced(**{"spawn A": markers.spawn_a, "spawn B": markers.spawn_b})
    if buried:
        text = f"{' and '.join(buried)} sits inside a wall or cover, so sight can't be checked."
        return RuleResult(2, NAME, cfg["type"], False, None, 0.0, "can see", text, where)
    sees = ctx.sight.visible(markers.spawn_a, markers.spawn_b)
    text = (
        "The two spawns can see each other; put a wall or tall cover between them."
        if sees
        else "The two spawns can't see each other."
    )
    return RuleResult(2, NAME, cfg["type"], not sees, float(sees), 0.0, "can see", text, where)
