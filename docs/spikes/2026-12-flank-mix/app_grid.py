"""#641's grid (X at 0.25 m steps, +-1 m round v2's X) and the samples, with whatever `app` is on
PYTHONPATH: a fix round's re-test (seed 1250, 4000 rounds per side), one process per map."""

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from app.bots import run
from app.layout import Layout

FIX = Path("tests/fixtures")
V2 = FIX / "walkthrough-round2.layout.json"
X0 = (39.307, 33.093)
STEPS = [-1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0]


def job(args):
    name, path, x = args
    t = time.time()
    lay = Layout.model_validate_json(Path(path).read_text())
    if x is not None:
        lay = lay.model_copy(update={"markers": lay.markers.model_copy(update={"objective": x})})
    r = run(lay, rounds=4000, seed=1250, workers=1)
    return {
        "name": name,
        "x": x,
        "share": r.spawn_a_win_rate,
        "likely": r.spawn_a_likely,
        "s": round(time.time() - t, 1),
    }


def main():
    what = sys.argv[1]
    jobs = []
    if what in ("grid", "all"):
        for dy in STEPS:
            for dx in STEPS:
                jobs.append((f"grid {dx:+.2f} {dy:+.2f}", V2, (X0[0] + dx, X0[1] + dy)))
    if what in ("samples", "all"):
        jobs += [
            ("digital", FIX / "digital-sketch.layout.json", None),
            ("paper", FIX / "paper-sketch.layout.json", None),
            ("whiteboard", FIX / "whiteboard-sketch.layout.json", None),
            ("arena fixture", FIX / "arena.layout.json", None),
            ("v2", V2, None),
            ("v3", V2, (39.90, 32.80)),
        ]
    with ProcessPoolExecutor(8) as ex:
        for r in ex.map(job, jobs):
            print(json.dumps(r), flush=True)


if __name__ == "__main__":
    main()
