"""Convert the spike's code traces of the two sample sketches to the layout contract (metres).

    cd backend && uv run python -m scripts.spike_to_layout        # rewrites tests/fixtures/

Input: docs/spikes/2026-11-sketch3d/results/*.layout.json (spike units: 0-1000 on each axis, x and
y scaled separately; stdlib only) plus the sample PNG size for the aspect ratio.
Scale: the photo is 80 m wide (the spike's map_width_m) and 80 * height / width deep.
Curation is only index lists into the spike output: which parts are letter strokes (dropped, and
their bounding-box centre becomes A, B or X) and which part is the paper edge (dropped), plus the
user's "outside the map" answers.
Nothing else is repaired; see docs/decisions/layout.md for the known defects.
"""

import json
import struct
from pathlib import Path

from app.layout import Layout

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "docs" / "spikes" / "2026-11-sketch3d" / "results"
SAMPLES = REPO / "docs" / "samples"
FIXTURES = REPO / "backend" / "tests" / "fixtures"

SPIKE_UNITS = 1000.0
MAP_WIDTH_M = 80.0

# Per sample: spike file, sample PNG, parts to drop, and where A, B and X are. A marker source
# is the bounding-box centre of the listed walls, blocks and spike "other" markers.
SAMPLES_CURATION = {
    "digital-sketch": {
        "raw": "01-code-trace-digital.layout.json",
        "drop_walls": [],
        "drop_blocks": [],
        "spawn_a": {"walls": [21, 22, 23, 24, 25, 26]},
        "spawn_b": {"blocks": [0]},
        "objective": {"walls": [15, 16, 17, 18]},
    },
    "paper-sketch": {
        "raw": "02-code-trace-paper.layout.json",
        "drop_walls": [0],  # the paper edge, left of the drawn wall
        "drop_blocks": [],
        "spawn_a": {"markers": [6]},
        "spawn_b": {"walls": [9, 10, 11], "blocks": [1]},
        "objective": {"markers": [7]},
        "outside": [[9.75, 46.75]],  # the user's answer: the ground behind the bottom-left gap
    },
}


def png_size(path: Path) -> tuple[int, int]:
    """Width and height from the PNG header."""
    width, height = struct.unpack(">II", path.read_bytes()[16:24])
    return width, height


def _source_points(raw: dict, src: dict) -> list[tuple[float, float]]:
    pts = []
    for i in src.get("walls", []):
        w = raw["walls"][i]
        pts += [(w["x1"], w["y1"]), (w["x2"], w["y2"])]
    for i in src.get("blocks", []):
        pts += [tuple(p) for p in raw["blocks"][i]["points"]]
    for i in src.get("markers", []):
        pts.append((raw["markers"][i]["x"], raw["markers"][i]["y"]))
    return pts


def convert(raw: dict, png: tuple[int, int], cur: dict) -> dict:
    """One spike layout to a validated layout dict in metres."""
    width_m = MAP_WIDTH_M
    depth_m = round(width_m * png[1] / png[0], 1)

    def m(p) -> list[float]:
        return [round(p[0] / SPIKE_UNITS * width_m, 1), round(p[1] / SPIKE_UNITS * depth_m, 1)]

    def centre(src: dict) -> list[float]:
        pts = _source_points(raw, src)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return m(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))

    letters = [cur[k] for k in ("spawn_a", "spawn_b", "objective")]
    drop_walls = set(cur["drop_walls"]) | {i for s in letters for i in s.get("walls", [])}
    drop_blocks = set(cur["drop_blocks"]) | {i for s in letters for i in s.get("blocks", [])}
    layout = {
        "version": 1,
        "size_m": [width_m, depth_m],
        "walls": [
            {"a": m((w["x1"], w["y1"])), "b": m((w["x2"], w["y2"]))}
            for i, w in enumerate(raw["walls"])
            if i not in drop_walls
        ],
        "covers": [
            {"points": [m(p) for p in b["points"]], "height": b["height"]}
            for i, b in enumerate(raw["blocks"])
            if i not in drop_blocks
        ],
        "markers": {k: centre(cur[k]) for k in ("spawn_a", "spawn_b", "objective")},
        "theme": None,
        "outside": cur.get("outside", []),
    }
    return Layout.model_validate(layout).model_dump(mode="json")


def build_all() -> dict[str, dict]:
    """Fixture name to layout dict, for both samples."""
    out = {}
    for name, cur in SAMPLES_CURATION.items():
        raw = json.loads((RESULTS / cur["raw"]).read_text())
        out[name] = convert(raw, png_size(SAMPLES / f"{name}.png"), cur)
    return out


def fixture_text(layout: dict) -> str:
    return json.dumps(layout, indent=2) + "\n"


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, layout in build_all().items():
        (FIXTURES / f"{name}.layout.json").write_text(fixture_text(layout))
        print(f"wrote {FIXTURES / f'{name}.layout.json'}")


if __name__ == "__main__":
    main()
