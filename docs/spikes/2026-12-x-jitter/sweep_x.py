"""One row per map: X moved -1..+1 m along x in 0.25 m steps, spawn_a share at re-test settings."""

import sys

from sweep import play

from app.layout import Layout


def main() -> None:
    for path in sys.argv[1:]:
        layout = Layout.model_validate_json(open(path).read())
        x, y = layout.markers.objective
        row = [play(layout, (x + 0.25 * i, y), 4000, 1250, 8)["pooled"] * 100 for i in range(-4, 5)]
        name = path.rsplit("/", 1)[-1]
        print(name, f"X=({x:.2f},{y:.2f})", " ".join(f"{v:5.1f}" for v in row), flush=True)


if __name__ == "__main__":
    main()
