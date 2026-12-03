"""Rule 3: no spawn camping (an enemy needs time to reach any spot that sees a spawn)."""

import numpy as np

from app.rules.base import RuleContext, RuleResult, buried_text, rule
from app.rules.paths import distance_field

NAME = "No spawn camping"


@rule(3)
def spawn_camping(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("spawn_camping")
    markers = ctx.layout.markers
    spawns = {"A": markers.spawn_a, "B": markers.spawn_b}
    where = list(spawns.values())
    minimum = cfg["min_seconds"]

    def result(passed, seconds, text, location):
        return RuleResult(3, NAME, cfg["type"], passed, seconds, minimum, "s", text, location)

    buried = ctx.unplaced(**{"spawn A": markers.spawn_a, "spawn B": markers.spawn_b})
    if buried:
        return result(False, None, buried_text(buried, "camping can't be checked"), where)

    grid = ctx.map_grid
    # the quickest enemy arrival at a spot that sees a spawn: (seconds, victim, enemy, spot)
    worst: tuple[float, str, str, tuple[float, float]] | None = None
    for victim, enemy in (("A", "B"), ("B", "A")):
        seen = ctx.sight.visible_cells(spawns[victim], grid) & grid.walkable
        walk = np.where(seen, distance_field(grid, spawns[enemy]), np.inf)
        cell = np.unravel_index(int(np.argmin(walk)), walk.shape)
        if not np.isfinite(walk[cell]):
            continue  # the enemy can't reach any spot that sees this spawn
        seconds = float(walk[cell]) / cfg["speed_m_s"]
        if worst is None or seconds < worst[0]:
            worst = (seconds, victim, enemy, grid.centre_of((int(cell[0]), int(cell[1]))))

    if worst is None:
        return result(True, None, "No enemy can walk to a spot that sees a spawn.", where)
    seconds = round(worst[0], 1)  # compare what is shown
    _, victim, enemy, spot = worst
    passed = seconds >= minimum
    who = f"An enemy from spawn {enemy}"
    spot_text = f"a spot that sees spawn {victim}"
    if passed:
        text = f"{who} needs at least {seconds:.1f} s to reach {spot_text} (limit {minimum:.1f} s)."
    else:
        if seconds == 0:
            text = f"An enemy sees spawn {victim} right from spawn {enemy} (needs {minimum:.1f} s)."
        else:
            text = f"{who} reaches {spot_text} in only {seconds:.1f} s (needs {minimum:.1f} s)."
        text += " Block that view with a wall or tall cover."
    return result(passed, seconds, text, [spawns[victim], spot])
