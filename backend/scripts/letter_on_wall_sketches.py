"""What the letter splitter changes on the real sketches: walls, covers and cutouts per sketch.

    cd backend && uv run python -m scripts.letter_on_wall_sketches [--at REF] > out.txt

Reads the 48 eval sketches, the 4 app samples and the 12 injection sketches and prints, per
sketch, its walls, covers and cutouts (box and what each was read as), then each piece a lifted
stroke joined. `--at REF` reads them with the reader of the merge base with REF, exported to a
temp folder, so a run with `--at main` and one without diff main against this branch. The
images always come from this checkout. No model call.
"""

import argparse
import atexit
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def use_reader_at(ref: str) -> None:
    """Import `app` from the merge base with `ref` instead of this checkout."""
    git = ["git", "-C", str(REPO)]
    base = subprocess.run([*git, "merge-base", "HEAD", ref], capture_output=True, text=True)
    commit = base.stdout.strip()
    if base.returncode or not commit:
        raise SystemExit(f"no merge base with {ref}")
    folder = Path(tempfile.mkdtemp(prefix="reader-at-"))
    atexit.register(shutil.rmtree, folder, True)
    archive = folder / "app.tar"
    paths = ["backend/app", "config"]  # `app` reads its settings from config/ on import
    subprocess.run([*git, "archive", "-o", str(archive), commit, *paths], check=True)
    with tarfile.open(archive) as tar:
        tar.extractall(folder, filter="data")
    sys.path.insert(0, str(folder / "backend"))
    print(f"reader at {ref} ({commit[:8]})", file=sys.stderr)


def images() -> list[tuple[str, Path]]:
    from app.evals.sketch_eval import generated_cases, hand_cases  # noqa: PLC0415

    fixtures = REPO / "backend" / "tests" / "fixtures"
    cases = generated_cases(fixtures / "eval_sketches") + hand_cases(
        fixtures / "eval_maps", REPO / "docs" / "evals" / "photos"
    )
    samples = [(p.stem, p) for p in sorted((REPO / "docs" / "samples").glob("*.png"))]
    injection = sorted((fixtures / "eval_injection").glob("*.png"))
    return (
        [(c.id, c.image) for c in cases if c.image is not None]
        + samples
        + [(p.stem, p) for p in injection]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--at", help="read with the reader of the merge base with this ref")
    args = parser.parse_args()
    if args.at:
        use_reader_at(args.at)
    import app.reader.letters as letters  # noqa: PLC0415
    from app.reader import load_image, read_sketch  # noqa: PLC0415

    print(f"letters: {letters.__file__}", file=sys.stderr)
    log: list[str] = []
    if not args.at:  # an older reader's splitter may have no `_lifted`, or another one
        shipped = letters._lifted

        def logged(piece, strokes):
            got = shipped(piece, strokes)
            if got:
                log.append(f"piece {piece.w}x{piece.h}: {len(got)} lifted stroke(s)")
            return got

        letters._lifted = logged
    for name, path in images():
        log.clear()
        reading = read_sketch(load_image(path))
        cuts = sorted(f"{c.read_as} {list(c.box_px)}" for c in reading.cutouts)
        print(
            f"{name}: {len(reading.walls)} walls, {len(reading.covers)} covers; {', '.join(cuts)}"
        )
        for line in log:
            print(f"  lifted: {line}")


if __name__ == "__main__":
    main()
