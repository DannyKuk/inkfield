"""What a letter-on-wall rule changes on the real sketches: cutouts and walls per sketch.

    cd backend && uv run python -m scripts.letter_on_wall_sketches RULE > out.txt

Reads the 48 eval sketches, the 4 app samples and the 12 injection sketches with the reader
patched by `scripts.letter_on_wall_rule` (RULE main, lifted or grouped) and prints, per sketch,
its walls, covers and cutouts (box and what each was read as), then every piece a lifted stroke
joined. Diff two runs to see what changes. No model call.
"""

import sys
from pathlib import Path

import scripts.letter_on_wall_rule as rule
from app.evals.sketch_eval import REPO, generated_cases, hand_cases
from app.reader import load_image, read_sketch


def images() -> list[tuple[str, Path]]:
    cases = [(c.id, c.image) for c in generated_cases() + hand_cases() if c.image is not None]
    samples = [(p.stem, p) for p in sorted((REPO / "docs" / "samples").glob("*.png"))]
    injection = REPO / "backend" / "tests" / "fixtures" / "eval_injection"
    return cases + samples + [(p.stem, p) for p in sorted(injection.glob("*.png"))]


def main() -> None:
    rule.install(sys.argv[1])
    for name, path in images():
        rule.LOG.clear()
        reading = read_sketch(load_image(path))
        cuts = sorted(f"{c.read_as} {list(c.box_px)}" for c in reading.cutouts)
        print(
            f"{name}: {len(reading.walls)} walls, {len(reading.covers)} covers; {', '.join(cuts)}"
        )
        for line in rule.LOG:
            print(f"  lifted: {line}")


if __name__ == "__main__":
    main()
