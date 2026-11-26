"""Rule 11: both spawns reach the objective (X) in similar time."""

import math

from app.rules.base import RuleContext, RuleResult, buried_text, rule
from app.rules.paths import walk_distance

NAME = "Similar timing to X"


@rule(11)
def timing_to_x(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("timing_to_x")
    markers = ctx.layout.markers
    where = [markers.spawn_a, markers.spawn_b, markers.objective]
    limit = round(100 * cfg["max_difference"], 1)

    def unmeasured(text: str) -> RuleResult:
        return RuleResult(11, NAME, cfg["type"], False, None, limit, "%", text, where)

    buried = ctx.unplaced(
        **{"spawn A": markers.spawn_a, "spawn B": markers.spawn_b, "X": markers.objective}
    )
    if buried:
        return unmeasured(buried_text(buried, "walking times can't be compared"))
    grid = ctx.map_grid
    metres = [
        walk_distance(grid, spawn, markers.objective)
        for spawn in (markers.spawn_a, markers.spawn_b)
    ]
    if any(math.isinf(m) for m in metres):
        return unmeasured("A spawn can't walk to X: something blocks the way.")
    time_a, time_b = (m / cfg["speed_m_s"] for m in metres)
    slower = max(time_a, time_b)
    gap = round(100 * abs(time_a - time_b) / slower, 1) if slower > 0 else 0.0  # compare as shown
    passed = gap <= limit
    times = f"Spawn A walks to X in {time_a:.1f} s and spawn B in {time_b:.1f} s"
    if passed:
        text = f"{times}, a difference of {gap:.1f}% (limit {limit:.1f}%)."
    else:
        nearer = "A" if time_a < time_b else "B"
        text = (
            f"{times}, a difference of {gap:.1f}% (limit {limit:.1f}%); spawn {nearer} is "
            "closer to X. Move X or a spawn so the walks even out."
        )
    return RuleResult(11, NAME, cfg["type"], passed, gap, limit, "%", text, where)
