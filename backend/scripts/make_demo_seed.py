"""Makes the demo's saved runs from recorded answers (no model call, $0) into demo/seed.

    cd backend && uv run python -m scripts.make_demo_seed [--blender /path/to/blender]

Needs Blender on this machine. The runs are made in a fresh folder, so a run that misses a
recording stops the script before anything is copied.
"""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
SEED = REPO / "demo" / "seed"
FIXTURES = BACKEND / "tests" / "fixtures"
PORT = 8077

# (fixture, how it starts, fix rounds, title, note): the Luna runs replay a recorded session.
RUNS = [
    (
        "paper-sketch.layout.json",
        "layout",
        "luna",
        "Paper sketch: three fix rounds",
        "Spawns are far from fair; the bots' fix rounds move both spawns, X, then add a cover.",
    ),
    (
        "planted-x-near-b.layout.json",
        "layout",
        "luna",
        "X too close to team B: two fix rounds",
        "A spawn and then X move until the play is even.",
    ),
    (
        str(REPO / "frontend" / "public" / "samples" / "whiteboard-sketch.png"),
        "photo",
        "stub",
        "Whiteboard photo: from picture to scene",
        "Read from a photo. Its fix cards are canned samples, not checked against the map.",
    ),
]


def call(path: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> dict:
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", body, headers or {})
    with urllib.request.urlopen(request) as response:
        return json.load(response)


def post_json(path: str, body: dict) -> dict:
    return call(path, json.dumps(body).encode(), {"Content-Type": "application/json"})


def post_photo(path: Path) -> dict:
    boundary = uuid.uuid4().hex
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="s.png"\r\n'
    body = f"{head}Content-Type: image/png\r\n\r\n".encode() + path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()
    return call("/runs", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def finish(run_id: str) -> dict:
    """Answers each question as a user who takes the first card would; returns the done run."""
    while True:
        run = call(f"/runs/{run_id}")
        if run["status"] in ("done", "failed", "stalled"):
            return run
        question = run["question"]
        if run["status"] == "waiting" and question:
            kind = question.get("kind")
            options = question["options"]
            take_card = kind == "fix_round" and options
            answer = options[0]["id"] if take_card else question["skip"]
            post_json(
                f"/runs/{run_id}/answer",
                {"interrupt_id": question["interrupt_id"], "answer": answer},
            )
        time.sleep(1)


def serve(data: Path, fix_rounds: str, blender: str) -> subprocess.Popen:
    env = {
        **os.environ,
        "MODEL_MODE": "replay",  # a missing recording fails the run; nothing is sent anywhere
        "FIX_ROUNDS": fix_rounds,
        "FIX_MEMORY": "off",
        "DEMO": "off",
        "DATA_DIR": str(data),
        "BLENDER_PATH": blender,
    }
    command = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)]
    server = subprocess.Popen(command, cwd=BACKEND, env=env, stdout=subprocess.DEVNULL)
    for _ in range(60):
        try:
            call("/health")
            return server
        except OSError:
            time.sleep(0.5)
    server.terminate()
    raise SystemExit("the server did not start")


def compact(db: Path) -> None:
    """One file, no write-ahead log, no free pages that still hold old text."""
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("PRAGMA journal_mode=DELETE")
    conn = sqlite3.connect(db)
    conn.execute("VACUUM")
    conn.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", default="blender")
    blender = parser.parse_args().blender
    data = Path(tempfile.mkdtemp(prefix="demo-seed-"))
    made: list[tuple[int, dict]] = []
    for fix_rounds in ("luna", "stub"):
        server = serve(data, fix_rounds, blender)
        try:
            for index, (source, start, rounds, title, note) in enumerate(RUNS):
                if rounds != fix_rounds:
                    continue
                if start == "layout":
                    layout = json.loads((FIXTURES / source).read_text())
                    run = post_json("/runs", {"layout": layout})
                else:
                    run = post_photo(Path(source))
                done = finish(run["id"])
                if done["status"] != "done":
                    raise SystemExit(f"{title}: {done['status']}: {done['error']}")
                made.append((index, {"id": run["id"], "title": title, "note": note}))
        finally:
            server.terminate()
            server.wait()
    listed = [entry for _, entry in sorted(made, key=lambda m: m[0])]
    shutil.rmtree(SEED, ignore_errors=True)
    runs = SEED / "runs"
    runs.mkdir(parents=True)
    for name in ("runs.sqlite", "checkpoints.sqlite"):
        compact(data / "runs" / name)
        shutil.copy2(data / "runs" / name, runs / name)
    shutil.copytree(data / "runs" / "files", runs / "files")
    (SEED / "demo.json").write_text(json.dumps(listed, indent=2) + "\n")
    shutil.rmtree(data)
    print(f"{len(listed)} runs in {SEED}")


if __name__ == "__main__":
    main()
