"""A map with no second route plays the same rounds with and without the mix: a short playtest's
whole result (hash and share) on the hand-built maps, for whatever `app` is on PYTHONPATH."""

import hashlib
import json
import sys
from pathlib import Path

from app.bots import run
from app.layout import Layout

HERE = Path(__file__).parent

if __name__ == "__main__":
    for name in sys.argv[1:] or ["one-door", "open-crate", "one-door-pillar", "open-pillar"]:
        lay = Layout.model_validate_json((HERE / f"{name}.layout.json").read_text())
        r = run(lay, rounds=200, seed=0, workers=1)
        digest = hashlib.sha256(json.dumps(r.to_dict(), sort_keys=True).encode()).hexdigest()[:16]
        print(name, digest, r.spawn_a_win_rate, r.normal.a_wins, r.swapped.a_wins, flush=True)
