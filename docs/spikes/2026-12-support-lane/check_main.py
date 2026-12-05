"""Does the spike's "main" rule play exactly what `playtest.run` plays? run: check_main.py <layout> <npz> <rounds>."""

import sys

import numpy as np

from app.bots.playtest import run
from app.layout import Layout

lay = Layout.model_validate_json(open(sys.argv[1]).read())
r = run(lay, int(sys.argv[3]), 0, workers=1)
d = np.load(sys.argv[2])
w = d["main_win"]
print("run:       ", r.spawn_a_win_rate, r.normal.kills + r.swapped.kills, round(r.round_s, 4))
share = ((w[0] == 1).sum() + (w[1] == -1).sum()) / (w != 0).sum()
print("spike main:", share, len(d["main_kills"]), round(float(d["main_t"].mean()), 4))
