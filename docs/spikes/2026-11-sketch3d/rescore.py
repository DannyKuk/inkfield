"""Re-score saved rounds with the current ink detector (no Claude calls)."""
import json, sys
from pathlib import Path
import numpy as np
from PIL import Image
import spike
sketch, o = Path(sys.argv[1]), Path(sys.argv[2])
im = spike.load_image(sketch); ink = spike.ink_mask(im)
Image.fromarray(ink.astype(np.uint8) * 255).save(o / "ink.png")
rep = json.loads((o / "report.json").read_text()); best = None
for e in rep["rounds"]:
    r = e["round"]; lay = json.loads((o / f"round{r}.json").read_text())
    sc, ok, ex, mi = spike.score(lay, ink); e.update(sc)
    spike.overlay(im, lay, ok, ex, mi).save(o / f"round{r}.png"); print("round", r, sc)
    if best is None or sc["f1"] > best[1]["f1"]: best = (lay, sc, r)
rep["best_round"] = best[2]; rep["checks"] = spike.checks(best[0], im.size[1] / im.size[0])
(o / "report.json").write_text(json.dumps(rep, indent=1)); (o / "layout.json").write_text(json.dumps(best[0], indent=1))
spike.write_viewer(o / "map.html", im, best[0], rep); print("checks", rep["checks"])
