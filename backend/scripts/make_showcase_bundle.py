"""Writes the showcase sample bundle from the digital-sample fixtures (rules run, no model).

    cd backend && uv run python -m scripts.make_showcase_bundle

Saved runs from the app replace this once the generator reads them.
"""

import json
import shutil
from pathlib import Path

from app.agent.check_stage import check_layout

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "backend" / "tests" / "fixtures"
OUT = REPO / "frontend" / "showcase" / "bundles" / "digital-sample"


def main() -> None:
    layout = json.loads((FIXTURES / "digital-sketch.layout.json").read_text())
    check = check_layout(layout)
    # Only the first playtest was played on this map; the other two are other maps.
    playtest = json.loads((FIXTURES / "pipeline" / "playtest.json").read_text())[0]
    bundle = {
        "format": "inkfield-showcase-run",
        "version": 1,
        "id": "digital-sample",
        "title": "Digital sample",
        "recorded": "2026-12-04",
        "source": (
            "The digital sample sketch, read, checked against the rules and played by the bots"
            " once; the saved results."
        ),
        "sketch": "sketch.png",
        "cost_usd": 0.0,
        "steps": [
            {
                "version": 1,
                "stage": "read",
                "note": "Read from the sketch",
                "layout": layout,
                "check": {**check, "layout_version": 1},
                "playtest": {**playtest, "layout_version": 1},
            }
        ],
        "decisions": [],
        "scene": None,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "bundle.json").write_text(json.dumps(bundle, indent=1) + "\n")
    shutil.copyfile(REPO / "docs" / "samples" / "digital-sketch.png", OUT / "sketch.png")
    print("wrote", OUT.relative_to(REPO))


if __name__ == "__main__":
    main()
