"""Rule 10: no sealed areas (a large walled-in area nobody can reach is a missing door)."""

import numpy as np
from scipy.ndimage import binary_dilation

from app.rules.base import RuleContext, RuleResult, buried_text, rule
from app.rules.grid import Grid
from app.rules.paths import components

NAME = "No sealed areas"
UNIT = "m²"


@rule(10)
def sealed_areas(ctx: RuleContext) -> RuleResult:
    cfg = ctx.section("sealed_areas")
    min_area = cfg["min_area_m2"]
    markers = ctx.layout.markers
    grid = ctx.map_grid
    spawns = {"spawn A": markers.spawn_a, "spawn B": markers.spawn_b}
    cells = {name: grid.nearest_walkable(p) for name, p in spawns.items()}
    if all(cell is None for cell in cells.values()):
        text = buried_text(list(spawns), "no area can be called reachable")
        return RuleResult(
            10, NAME, cfg["type"], False, None, min_area, UNIT, text, [*spawns.values()]
        )

    # Covers never wall anything in: areas come from walls alone; floor is counted without covers.
    walls = ctx
    if ctx.layout.covers:
        walls = RuleContext(ctx.layout.model_copy(update={"covers": []}), ctx.config)
        walls.on_map = ctx.on_map  # a cover can keep ground on the map, so take the full layout's
    wall_grid = walls.map_grid
    labels, count = components(wall_grid)
    spawn_cells = [wall_grid.nearest_walkable(p) for p in spawns.values()]
    reached = {int(labels[cell]) for cell in spawn_cells if cell is not None}
    open_to_outside = _touching_outside(walls, labels)
    floor = (labels >= 0) & ~grid.blocked
    sizes = np.bincount(labels[floor], minlength=count) * grid.cell_m**2
    # Walled in by walls only: not the cut-off margin, not a spawn's own area.
    sealed = sorted(
        (i for i in range(count) if i not in reached and i not in open_to_outside),
        key=lambda i: -sizes[i],
    )
    areas = {i: round(float(sizes[i]), 1) for i in sealed}
    large = [i for i in sealed if areas[i] >= min_area]
    biggest = areas[sealed[0]] if sealed else 0.0
    where = [_inside_point(grid, labels, floor, i) for i in large]
    if not large:
        text = "No large walled-in area is cut off from the spawns."
        if sealed:
            text += " Small closed shapes are treated as solid blocks."
        return RuleResult(10, NAME, cfg["type"], True, biggest, min_area, UNIT, text, [])
    if len(large) == 1:
        text = f"A walled-in area of {areas[large[0]]:.0f} m² near ({where[0][0]}, {where[0][1]}) "
    else:
        text = f"{len(large)} walled-in areas, the biggest {biggest:.0f} m², "
    text += "can't be reached from the spawns. Is it a room with a missing door, or a solid block?"
    return RuleResult(10, NAME, cfg["type"], False, biggest, min_area, UNIT, text, where)


def _touching_outside(ctx: RuleContext, labels: np.ndarray) -> set[int]:
    """Areas open to the cut-off margin or the map edge: the outside of the map, not a room."""
    cut = ctx.map_grid.blocked & ~ctx.grid.blocked
    edge = binary_dilation(cut)
    edge[[0, -1], :] = True
    edge[:, [0, -1]] = True
    return {int(i) for i in np.unique(labels[edge & (labels >= 0)])}


def _inside_point(
    grid: Grid, labels: np.ndarray, floor: np.ndarray, label: int
) -> tuple[float, float]:
    """The centre of the area's floor cell nearest its average, so the point lies in the area."""
    rows, cols = np.nonzero((labels == label) & floor)
    centres = grid.centres[rows, cols]
    mean = centres.mean(axis=0)
    best = int(np.argmin(np.hypot(*(centres - mean).T)))
    return round(float(centres[best][0]), 1), round(float(centres[best][1]), 1)
