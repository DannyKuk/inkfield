"""Rule 8: no extreme sightlines along the main routes."""

import numpy as np

from app.rules.base import RuleContext, RuleResult, rule
from app.rules.grid import Grid
from app.rules.route_guard import route_problem
from app.rules.routes import Route

NAME = "No extreme sightlines"

DIRECTIONS = 72  # one ray every 5 degrees
STEP_M = 0.25  # finer than a cell, so a ray can't slip through a one-cell wall
SAMPLE_EVERY_M = 2.0  # look from a spot every 2 m along each route


def blocks_sight(ctx: RuleContext) -> Grid:
    """The map grid with walls and full covers blocked; low cover and the area outside the map's
    drawn outline are not (a line may run over low cover, and ends at the outline)."""
    layout = ctx.layout
    full_only = layout.model_copy(
        update={"covers": [c for c in layout.covers if c.height == "full"]}
    )
    outside = ctx.map_grid.blocked & ~ctx.grid.blocked
    return Grid.from_layout(full_only).with_blocked(outside)


def longest_lines(grid: Grid, origins: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each (n, 2) origin: the longest free straight run in metres and its direction (n, 2)."""
    angles = np.linspace(0, 2 * np.pi, DIRECTIONS, endpoint=False)
    dirs = np.stack([np.cos(angles), np.sin(angles)], axis=-1)  # (D, 2)
    n = len(origins)
    start = np.repeat(origins, DIRECTIONS, axis=0)  # (n * D, 2)
    step = np.tile(dirs, (n, 1)) * STEP_M
    run = np.zeros(n * DIRECTIONS)
    alive = np.arange(n * DIRECTIONS)
    rows, cols = grid.shape
    k = 0
    while alive.size:
        k += 1
        pos = start[alive] + step[alive] * k
        col = np.floor(pos[:, 0] / grid.cell_m).astype(int)
        row = np.floor(pos[:, 1] / grid.cell_m).astype(int)
        inside = (row >= 0) & (row < rows) & (col >= 0) & (col < cols)
        free = np.zeros(alive.size, bool)
        free[inside] = ~grid.blocked[row[inside], col[inside]]
        run[alive[free]] = k * STEP_M
        alive = alive[free]
    best = run.reshape(n, DIRECTIONS).argmax(axis=1)
    return run.reshape(n, DIRECTIONS).max(axis=1), dirs[best]


def sample_points(route: Route) -> np.ndarray:
    """Route points about every SAMPLE_EVERY_M along it, the start and X included."""
    cum = route.cumulative
    marks = np.arange(0.0, cum[-1], SAMPLE_EVERY_M)
    keep = np.unique(np.searchsorted(cum, marks))
    return route.points[np.union1d(keep, [len(cum) - 1])]


@rule(8)
def sightlines(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("sightlines")
    limit = cfg["max_line_m"]
    m = ctx.layout.markers
    where = [m.spawn_a, m.spawn_b, m.objective]
    problem = route_problem(ctx)
    if problem:
        return RuleResult(8, NAME, cfg["type"], False, None, float(limit), "m", problem, where)
    grid = blocks_sight(ctx)
    worst: tuple[float, str, np.ndarray, np.ndarray] | None = None
    for name, route in ctx.main_routes.items():
        origins = sample_points(route)
        lengths, dirs = longest_lines(grid, origins)
        i = int(np.argmax(lengths))
        if worst is None or lengths[i] > worst[0]:
            worst = (float(lengths[i]), name, origins[i], dirs[i])
    length, name, origin, direction = worst
    length = round(length, 1)
    passed = length <= limit
    if passed:
        text = (
            f"No open line along the routes to X is longer than {limit:g} m "
            f"(longest: {length:.1f} m)."
        )
    else:
        text = (
            f"The walk from spawn {name} to X has a clear line of sight {length:.1f} m long; "
            f"keep it under {limit:g} m."
        )
    end = origin + direction * length
    where = [(float(origin[0]), float(origin[1])), (float(end[0]), float(end[1]))]
    return RuleResult(8, NAME, cfg["type"], passed, length, float(limit), "m", text, where)
