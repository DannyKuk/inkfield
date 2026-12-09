"""TEMP: each route's raw longest line on the mirrored maps, and numpy's AVX512 state, as JSON."""

import json
from pathlib import Path

import numpy as np
from numpy._core._multiarray_umath import __cpu_features__ as feats

from app.layout import Layout
from app.rules.base import RuleContext
from app.rules.rays import Scene, longest_line
from app.rules.rule_sightlines import map_bounds, sample_points

F = Path(__file__).parent / "fixtures"
MAPS = [
    "planted-no-cover-a.layout.json",
    "eval_maps/06-no-cover-a.layout.json",
    "eval_maps/07-x-near-b.layout.json",
    "eval_edge/hard-spawns-close.layout.json",
    "eval_edge/two-no-cover-a-sealed-room.layout.json",
    "eval_edge/walls-narrow-doors.layout.json",
]


def main() -> None:
    rows = []
    for name in MAPS:
        lay = Layout.model_validate_json((F / name).read_text())
        ctx = RuleContext(lay)
        scene, seen = Scene(lay, map_bounds(ctx)), set()
        for r, route in ctx.main_routes.items():
            spots = sample_points(route, ctx.section("sightlines")["sample_every_m"])
            fresh = [tuple(p) for p in spots.tolist() if tuple(p) not in seen]
            seen.update(fresh)
            n, s, e = longest_line(scene, np.array(fresh).reshape(-1, 2))
            rows.append([name, r, repr(n), [repr(v) for v in s], [repr(v) for v in e]])
    on = sorted(k for k, v in feats.items() if k.startswith("AVX512") and v)
    print(json.dumps({"avx512_on": on, "rows": rows}))


if __name__ == "__main__":
    main()
