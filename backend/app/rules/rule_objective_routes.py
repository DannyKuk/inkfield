"""Rule 6: at least two routes to X that share little ground."""

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.route_guard import route_problem
from app.rules.routes import alternative_route, corridor, shared_share

NAME = "At least 2 routes to X"
UNIT = "% shared"


@rule(6)
def objective_routes(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("objective_routes")
    limit = round(100 * cfg["max_overlap"], 1)
    m = ctx.layout.markers
    where = [m.spawn_a, m.spawn_b, m.objective]
    problem = route_problem(ctx)
    if problem:
        return RuleResult(6, NAME, cfg["type"], False, None, limit, UNIT, problem, where)
    grid = ctx.map_grid
    overlaps: dict[str, float] = {}  # per spawn: share of the second route on the first
    no_second: set[str] = set()
    for name, route in ctx.main_routes.items():
        avoid = corridor(grid, route, cfg["corridor_m"])
        other = alternative_route(grid, route, avoid)
        if other is None or other.length_m > cfg["max_detour"] * route.length_m:
            overlaps[name] = 100.0  # no second way, or one far longer than the first
            no_second.add(name)
        else:
            share = shared_share(grid, other, avoid, cfg["end_zone_m"])
            overlaps[name] = round(100 * share, 1)
    worst_name = max(overlaps, key=overlaps.get)
    value = overlaps[worst_name]
    passed = value <= limit
    if passed:
        text = (
            f"Each spawn has two routes to X sharing at most {value:g}% of the ground "
            f"(limit {limit:g}%)."
        )
    elif worst_name in no_second:
        text = f"Spawn {worst_name} has no second route to X that isn't far longer than the first."
    else:
        text = (
            f"The two routes from spawn {worst_name} to X share {value:g}% of the ground "
            f"(limit {limit:g}%)."
        )
    return RuleResult(6, NAME, cfg["type"], passed, value, limit, UNIT, text, where)
