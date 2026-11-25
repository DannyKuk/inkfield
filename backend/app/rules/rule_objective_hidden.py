"""Rule 5: the objective (X) is not visible from a spawn."""

from app.rules.base import RuleContext, RuleResult, rule


@rule(5)
def objective_hidden(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("objective_hidden")
    markers = ctx.layout.markers
    seeing = [
        (name, spawn)
        for name, spawn in (("A", markers.spawn_a), ("B", markers.spawn_b))
        if ctx.sight.visible(spawn, markers.objective)
    ]
    if seeing:
        names = " and ".join(f"spawn {name}" for name, _ in seeing)
        text = f"X is in plain view from {names}; block the line with a wall or tall cover."
    else:
        text = "Neither spawn can see X."
    return RuleResult(
        5, "X not visible from a spawn", cfg["type"], not seeing, float(len(seeing)), 0.0,
        "spawns that see X", text, [markers.objective, *(p for _, p in seeing)],
    )  # fmt: skip
