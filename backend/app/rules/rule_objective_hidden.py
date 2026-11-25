"""Rule 5: the objective (X) is not visible from a spawn."""

from app.rules.base import RuleContext, RuleResult, rule

NAME = "X not visible from a spawn"
UNIT = "spawns that see X"


@rule(5)
def objective_hidden(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("objective_hidden")
    markers = ctx.layout.markers
    buried = ctx.unplaced(
        **{"spawn A": markers.spawn_a, "spawn B": markers.spawn_b, "X": markers.objective}
    )
    if buried:
        text = f"{' and '.join(buried)} sits inside a wall or cover, so sight can't be checked."
        where = [markers.objective, markers.spawn_a, markers.spawn_b]
        return RuleResult(5, NAME, cfg["type"], False, None, 0.0, UNIT, text, where)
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
    where = [markers.objective, *(p for _, p in seeing)]
    return RuleResult(5, NAME, cfg["type"], not seeing, float(len(seeing)), 0.0, UNIT, text, where)
