"""Rule 1: spawns far apart (walking distance vs the map's longest walkable distance)."""

import math

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.paths import walk_distance


@rule(1)
def spawn_distance(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("spawn_distance")
    markers = ctx.layout.markers
    walk = walk_distance(ctx.grid, markers.spawn_a, markers.spawn_b)
    longest = ctx.longest_walk_m
    min_walk = cfg["min_fraction"] * longest
    where = [markers.spawn_a, markers.spawn_b]
    if math.isinf(walk):
        return RuleResult(
            1, "Spawns far apart", cfg["type"], False, None, round(min_walk, 1), "m",
            "The two spawns can't walk to each other: a wall seals one off.", where,
        )  # fmt: skip
    passed = walk >= min_walk
    pct = round(100 * cfg["min_fraction"])
    if passed:
        text = (
            f"The spawns are {walk:.0f} m apart on foot, at least {pct}% of the longest walk "
            f"({longest:.0f} m)."
        )
    else:
        text = (
            f"The spawns are only {walk:.0f} m apart on foot; they should be at least "
            f"{min_walk:.0f} m ({pct}% of the longest walk, {longest:.0f} m)."
        )
    return RuleResult(
        1,
        "Spawns far apart",
        cfg["type"],
        passed,
        round(walk, 1),
        round(min_walk, 1),
        "m",
        text,
        where,
    )
