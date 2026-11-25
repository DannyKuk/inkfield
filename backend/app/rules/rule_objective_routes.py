"""Rule 6: at least two routes to X that share little ground."""

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.route_guard import route_problem
from app.rules.routes import alternative_route, length_inside, shared_ground

NAME = "At least 2 routes to X"
UNIT = "m shared"


@rule(6)
def objective_routes(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("objective_routes")
    limit = float(cfg["max_shared_m"])
    m = ctx.layout.markers
    where = [m.spawn_a, m.spawn_b, m.objective]
    problem = route_problem(ctx)
    if problem:
        return RuleResult(6, NAME, cfg["type"], False, None, limit, UNIT, problem, where)
    grid = ctx.map_grid
    worst = None  # (shared metres, spawn, route, first, last) of the spawn with the most shared
    far_off: list[str] = []  # spawns whose second route is far longer than the first
    for name, route in ctx.main_routes.items():
        avoid = shared_ground(grid, route, cfg["corridor_m"], cfg["meet_m"])
        limit_m = cfg["max_detour"] * route.length_m
        other = alternative_route(grid, route, avoid, None)  # a way that shares nothing
        if other is not None and other.length_m <= limit_m:
            length, first, last = 0.0, 0, 0
        else:  # the best way that shares as little as it must
            other = alternative_route(grid, route, avoid, cfg["avoid_cost"])
            if other.length_m > limit_m:
                far_off.append(name)
                continue
            length, first, last = length_inside(grid, other, avoid)
        if worst is None or length > worst[0]:
            worst = (length, name, other, first, last)
    if far_off:
        names = " and ".join(f"spawn {n}" for n in far_off)
        text = f"The only other way from {names} to X is more than {cfg['max_detour']:g}x as long."
        return RuleResult(6, NAME, cfg["type"], False, None, limit, UNIT, text, where)
    length, name, other, first, last = worst
    length = round(length, 1)
    passed = length <= limit
    if passed:
        text = f"Each spawn has a second route to X; the routes share at most {length:g} m."
    else:
        text = (
            f"The two routes from spawn {name} to X share {length:g} m "
            f"(limit {limit:g} m): one way in."
        )
    if length > 0:
        where = [tuple(map(float, other.points[first])), tuple(map(float, other.points[last]))]
    return RuleResult(6, NAME, cfg["type"], passed, length, limit, UNIT, text, where)
