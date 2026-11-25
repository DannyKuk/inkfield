"""Rule 2: the two spawns can't see each other."""

from app.rules.base import RuleContext, RuleResult, rule


@rule(2)
def spawns_hidden(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("spawns_hidden")
    markers = ctx.layout.markers
    sees = ctx.sight.visible(markers.spawn_a, markers.spawn_b)
    text = (
        "The two spawns can see each other; put a wall or tall cover between them."
        if sees
        else "The two spawns can't see each other."
    )
    return RuleResult(
        2, "Spawns can't see each other", cfg["type"], not sees, float(sees), 0.0, "can see",
        text, [markers.spawn_a, markers.spawn_b],
    )  # fmt: skip
