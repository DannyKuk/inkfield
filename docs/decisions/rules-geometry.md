# Rules geometry: walk grid, line of sight, distances

**Decision (2026-11-25):** the geometry every rule needs lives in `backend/app/rules/` (`grid.py`, `sight.py`, `paths.py`; numpy and scipy). Details are in the module docstrings; tests in `backend/tests/test_rules_geometry.py`.

- **Grid:** 0.5 m cells over the whole `size_m`. A cell is blocked when a wall (centre line thickened to 0.4 m, round ends) or any cover (low or full) overlaps it with positive area. Not "cell centre inside": a 0.4 m wall can slip between two centres 0.5 m apart. Cost: obstacles look up to 0.5 m fatter, so a gap measured on the grid is up to ~0.5 m narrower than the real one (rule 9 should allow for it).
- **Moves:** 8 neighbours, no diagonal between two blocked cells (no corner cutting). Distances are octile along cell centres: up to ~8% over the straight-line walk, start and goal rounded to their cell. Thresholds in the rules config should be tuned with that in mind.
- **Distances:** scipy sparse Dijkstra, float64 metres, `inf` = unreachable; a marker on a blocked cell moves to the nearest free cell within 1.5 m, else nothing is reachable from it. Walkable areas (`components`) back rule 10.
- **Line of sight:** exact against the geometry, no grid. Walls (thick, as above) and full covers (polygon incl. border) block; low cover doesn't. Touching counts as blocked; a point inside a full cover is walled in. Eye height is ignored.
- **Map edge:** nothing walks outside `size_m`, and the edge blocks no sight. A gap in the drawn outline therefore lets the area outside the drawn map join the walkable area (the paper sample has such a gap): `app/rules/map_area.py` decides what counts as the map (bounding box of walls and markers), not this layer.
- **Speed:** grid, three distance fields and one sight map take about 10 ms on the samples (the whole rules run must stay under 200 ms, #63).
