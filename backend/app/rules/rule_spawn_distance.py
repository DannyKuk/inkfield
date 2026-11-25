"""Rule 1: spawns far apart (walking distance vs the map's longest walkable distance)."""

import math

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.paths import walk_distance

NAME = "Spawns far apart"


@rule(1)
def spawn_distance(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("spawn_distance")
    markers = ctx.layout.markers
    where = [markers.spawn_a, markers.spawn_b]

    def unmeasured(text: str) -> RuleResult:
        return RuleResult(1, NAME, cfg["type"], False, None, None, "m", text, where)

    buried = ctx.unplaced(**{"spawn A": markers.spawn_a, "spawn B": markers.spawn_b})
    if buried:
        return unmeasured(f"{' and '.join(buried)} sits inside a wall or cover, so no walk exists.")
    walk = walk_distance(ctx.map_grid, markers.spawn_a, markers.spawn_b)
    if math.isinf(walk):
        return unmeasured("The two spawns can't walk to each other: something blocks the way.")
    longest = ctx.longest_walk_m
    # Compare what is shown (0.1 m) so the numbers always agree with the verdict.
    walk = round(walk, 1)
    min_walk = round(cfg["min_fraction"] * longest, 1)
    passed = walk >= min_walk
    pct = round(100 * cfg["min_fraction"])
    if passed:
        text = (
            f"The spawns are {walk:.1f} m apart on foot, at least {min_walk:.1f} m "
            f"({pct}% of the longest walk, {longest:.1f} m)."
        )
    else:
        text = (
            f"The spawns are only {walk:.1f} m apart on foot; they should be at least "
            f"{min_walk:.1f} m ({pct}% of the longest walk, {longest:.1f} m)."
        )
    return RuleResult(1, NAME, cfg["type"], passed, walk, min_walk, "m", text, where)
