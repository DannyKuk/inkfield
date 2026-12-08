"""Records one demo path (a sketch photo and one choice in its branch round) into demo/seed.

    cd backend && uv run python -m scripts.make_demo_paths --sketch paper --choice first
    cd backend && uv run python -m scripts.make_demo_paths --sketch paper --choice skip

Each path is a fresh run from the photo in `record_missing` mode: real bots, host Blender, and a
live model call only where no recording is kept. The new recordings' cost is summed in
demo/seed/spend.json, and the server is stopped before the total passes `--cap`.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
SEED = REPO / "demo" / "seed"
RECORDED = BACKEND / "tests" / "fixtures" / "recorded"
SPEND = SEED / "spend.json"
KEYS = SEED / "keys.txt"
PORT = 8077
MARGIN_USD = 0.02  # a few calls may be in flight when the server is stopped

# The reader's prepared answers per sketch; a question kind not listed stops the script.
# `branch` is the fix round where the visitor chooses; rounds before it take the first card or Skip.
SKETCHES: dict[str, dict[str, Any]] = {
    "paper": {
        "photo": REPO / "docs" / "samples" / "paper-sketch.png",
        "title": "Paper sketch",
        "shown": "/samples/paper-sketch.png",
        "note": "A map drawn in pen on paper.",
        "answers": {"letter_wall": "letter", "outside": "outside"},
        "branch": 1,
    },
    "whiteboard": {
        "photo": REPO / "docs" / "samples" / "whiteboard-sketch.png",
        "title": "Whiteboard photo",
        "shown": "/samples/whiteboard-sketch.png",
        "note": "Read from a photo with glare and notes around the drawing.",
        "answers": {"letter_wall": "letter"},
        "branch": 2,  # round 1 finds no safe change
    },
}

DATA_URI = re.compile(r"data:[a-z/+]+;base64,[A-Za-z0-9+/=]+")
HOST_PATH = re.compile(r"(?:/private|/var|/tmp|/Users|/home|/opt|/Volumes)/|[A-Za-z]:\\")


def call(path: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> Any:
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", body, headers or {})
    with urllib.request.urlopen(request, timeout=600) as response:
        raw = response.read()
        kind = response.headers.get("content-type", "")
    return json.loads(raw) if kind.startswith("application/json") else raw


def maybe(path: str) -> Any:
    """A GET that may not be ready yet: None on a 404 or 409."""
    try:
        return call(path)
    except urllib.error.HTTPError as error:
        if error.code in (404, 409):
            return None
        raise


def post_json(path: str, body: dict) -> Any:
    return call(path, json.dumps(body).encode(), {"Content-Type": "application/json"})


def post_photo(path: Path) -> dict:
    boundary = uuid.uuid4().hex
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="s.png"\r\n'
    body = f"{head}Content-Type: image/png\r\n\r\n".encode() + path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()
    return call("/runs", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def main_env_file() -> Path | None:
    """The first .env of this checkout or the main one it belongs to; it is never read here."""
    sys.path.insert(0, str(BACKEND))
    from app.settings import repo_roots

    return next((root / ".env" for root in repo_roots() if (root / ".env").is_file()), None)


def serve_logged() -> None:
    """The app with every recording looked up written to DEMO_KEY_LOG; run in the server process."""
    import uvicorn

    from app import settings as settings_module
    from app.llm import recording

    env_file = os.environ.get("DEMO_ENV_FILE")
    if env_file:
        settings_module.Settings.model_config["env_file"] = env_file
    log = Path(os.environ["DEMO_KEY_LOG"])
    looked_up = recording.Cassette.get

    def get(self: Any, key: str) -> Any:
        with log.open("a") as out:
            out.write(key + "\n")
        return looked_up(self, key)

    recording.Cassette.get = get  # type: ignore[method-assign]
    uvicorn.run("app.main:app", host="127.0.0.1", port=PORT, log_level="warning")


def serve(data: Path, key_log: Path, blender: str, mode: str, budget: float) -> subprocess.Popen:
    env = {
        **os.environ,
        "MODEL_MODE": mode,
        "FIX_ROUNDS": "luna",
        "FIX_MEMORY": "off",
        "SCENE_DRESSING": "off",
        "LANGSMITH_TRACING": "false",
        "LLM_PROVIDER": "openrouter",
        "MODEL": "openai/gpt-6-luna",
        "DECISION_MODEL": "typesafe/jev-1.14",
        "USAGE_DASHBOARD": "off",
        "RUN_BUDGET_USD": f"{budget:.4f}",
        "DATA_DIR": str(data),
        "BLENDER_PATH": blender,
        "DEMO_KEY_LOG": str(key_log),
    }
    env_file = main_env_file()
    if env_file and mode != "replay":
        env["DEMO_ENV_FILE"] = str(env_file)
    command = [sys.executable, "-m", "scripts.make_demo_paths", "--serve"]
    server = subprocess.Popen(command, cwd=BACKEND, env=env, start_new_session=True)
    for _ in range(120):
        try:
            call("/health")
            return server
        except OSError:
            time.sleep(0.5)
    stop(server)
    raise SystemExit("the server did not start")


def stop(server: subprocess.Popen) -> None:
    if server.poll() is None:
        os.killpg(server.pid, signal.SIGTERM)
        try:
            server.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(server.pid, signal.SIGKILL)
            server.wait()


def recordings() -> dict[str, Path]:
    return {path.stem: path for path in RECORDED.rglob("*.json")}


def cost_of(paths: list[Path]) -> float:
    total = 0.0
    for path in paths:
        usage = json.loads(path.read_text()).get("usage") or {}
        total += float(usage.get("cost") or 0)
    return total


def spent_so_far() -> list[dict]:
    return json.loads(SPEND.read_text()) if SPEND.is_file() else []


class Guard:
    """Stops the server before the new recordings' cost passes the cap."""

    def __init__(self, server: subprocess.Popen, before: set[str], already: float, cap: float):
        self.server, self.before, self.already, self.cap = server, before, already, cap

    def new(self) -> list[Path]:
        return [path for key, path in recordings().items() if key not in self.before]

    def check(self) -> None:
        cost = cost_of(self.new())
        if self.already + cost >= self.cap - MARGIN_USD:
            stop(self.server)
            spent = self.already + cost
            raise SystemExit(f"stopped: ${spent:.4f} of the ${self.cap:.2f} cap spent")


def wait_pause(run_id: str, guard: Guard, answered: str | None) -> dict:
    """Waits until the run asks something new or ends, checking the spend each second."""
    while True:
        guard.check()
        run = call(f"/runs/{run_id}")
        if run["status"] in ("done", "failed", "stalled"):
            return run
        question = run["question"]
        if run["status"] == "waiting" and question and question["interrupt_id"] != answered:
            return run
        time.sleep(1)


def reader_answer(question: dict, answers: dict[str, str]) -> str:
    kind = question.get("kind")
    if kind not in answers:
        raise SystemExit(f"no prepared answer for a reader question of kind {kind!r}")
    if kind == "letter_wall":
        return json.dumps({option["id"]: answers[kind] for option in question["options"]})
    return answers[kind]


def digest_of(question: dict) -> str:
    """The branch question as compared across forks: no interrupt id."""
    plain = json.dumps({k: v for k, v in question.items() if k != "interrupt_id"}, sort_keys=True)
    return hashlib.sha256(plain.encode()).hexdigest()


def index_entry(name: str) -> dict | None:
    index_file = SEED / "index.json"
    index = json.loads(index_file.read_text()) if index_file.is_file() else {"sketches": []}
    return next((s for s in index["sketches"] if s["id"] == name), None)


def check_fork(name: str, question: dict, guard: Guard) -> None:
    """Stops a fork before its choice is paid for if its run up to the branch differs."""
    entry = index_entry(name)
    if not entry or not entry.get("branch"):
        return
    if entry["branch"] != digest_of(question):
        stop(guard.server)
        raise SystemExit("this fork's branch question differs from the first path's: stopped")
    if new := guard.new():
        stop(guard.server)
        raise SystemExit(f"this fork recorded {len(new)} new answers before its branch: stopped")


def snapshot(run_id: str, kept: dict) -> None:
    """The newest check, playtest and watchable rounds, kept per map version."""
    check = maybe(f"/runs/{run_id}/check")
    if check:
        kept["checks"][str(check["layout_version"])] = check
    playtest = maybe(f"/runs/{run_id}/playtest")
    if playtest:
        version = str(playtest["layout_version"])
        kept["playtests"][version] = playtest
        if version not in kept["rounds"]:
            rounds = call(f"/runs/{run_id}/rounds")
            kept["rounds"][version] = rounds
            for pick in rounds["rounds"]:
                frames = call(f"/runs/{run_id}/rounds/{pick['id']}/frames")
                kept["frames"][f"{version}/{pick['id']}"] = frames


def card_barriers(question: dict) -> dict[str, Any]:
    """Each card's After map's barriers, as the 3D preview asks for them."""
    found = {}
    for option in question.get("options", []):
        if isinstance(option.get("after"), dict):
            check = post_json("/check", {"layout": option["after"]})
            found[option["id"]] = check.get("barriers") or []
    return found


def drive(run_id: str, name: str, choice: str, guard: Guard, kept: dict) -> tuple[dict, str]:
    """Answers each question as the path says; returns the done run and the chosen answer."""
    sketch = SKETCHES[name]
    chosen, answered = "", None
    while True:
        run = wait_pause(run_id, guard, answered)
        snapshot(run_id, kept)
        if run["status"] != "waiting":
            return run, chosen
        question = run["question"]
        kind = question.get("kind")
        if kind in ("fix_round", "openings"):
            kept["barriers"][question["interrupt_id"]] = card_barriers(question)
        if kind == "fix_round" and question["round"] == sketch["branch"]:
            check_fork(name, question, guard)
            kept["branch"] = question
            ids = [option["id"] for option in question["options"]]
            if choice == "first":
                choice = ids[0] if ids else question["skip"]
            if choice not in ids and choice != question["skip"]:
                offered = f"round {question['round']} offers {ids} and skip"
                raise SystemExit(f"no choice {choice!r}: {offered}")
            answer = chosen = choice
        elif kind == "fix_round":
            if question.get("problem") == "failed":
                raise SystemExit(f"fix round {question['round']} failed")
            answer = question["options"][0]["id"] if question["options"] else question["skip"]
        elif kind == "openings":
            answer = question["skip"]
        else:
            answer = reader_answer(question, sketch["answers"])
        answered = question["interrupt_id"]
        kept["answers"][answered] = answer
        post_json(
            f"/runs/{run_id}/answer", {"interrupt_id": question["interrupt_id"], "answer": answer}
        )
        time.sleep(0.5)


def events_of(data: Path, run_id: str) -> list[dict]:
    with closing(sqlite3.connect(data / "runs" / "runs.sqlite")) as db:
        rows = db.execute(
            "SELECT id, event, data FROM run_events WHERE run_id = ? ORDER BY id", (run_id,)
        ).fetchall()
    return [{"id": i, "event": e, "data": json.loads(d)} for i, e, d in rows]


def steps_of(events: list[dict], stages: list[dict], answers: dict[str, str]) -> list[dict]:
    """The step-through: cut points into the events, each with what was current then."""
    cuts: list[dict] = [{"kind": "photo", "cut": 0}]
    seen: set[str] = set()
    result_due = False
    before = {"check": "read", "playtest": "check", "propose_fixes": "playtest"}
    for index, event in enumerate(events):
        name, data = event["event"], event["data"]
        if name == "stage_started":
            stage = data["stage"]
            if result_due and stage in ("propose_fixes", "openings", "scene"):
                cuts.append({"kind": "result", "cut": index})
                result_due = False
            if stage in before and stage not in seen:
                seen.add(stage)
                cuts.append({"kind": before[stage], "cut": index})
        elif name == "question":
            answer = answers.get(data["interrupt_id"])
            if answer is None:
                raise SystemExit(f"question {data['interrupt_id']} was not answered by this script")
            cuts.append({"kind": "question", "cut": index + 1, "answer": answer})
            result_due = data.get("kind") == "fix_round"
        elif name == "finished":
            if data["status"] != "done":
                raise SystemExit(f"the run ended {data['status']}")
            cuts.append({"kind": "scene", "cut": index + 1})
    started = sum(1 for e in events if e["event"] == "stage_started")
    if started != len(stages):
        raise SystemExit(f"{started} stages started but {len(stages)} stage rows are stored")
    for step in cuts:
        k = sum(1 for e in events[: step["cut"]] if e["event"] == "stage_started")
        done = stages[:k]
        step["stages"] = k
        step["version"] = max((s["layout_version"] or 0 for s in done), default=0) or None
        for kind in ("check", "playtest"):
            last = [s["layout_version"] for s in done if s["stage"] == kind]
            step[kind] = last[-1] if last else None
    return cuts


def no_host_paths(value: Any) -> None:
    text = DATA_URI.sub("", json.dumps(value))
    if found := HOST_PATH.search(text):
        near = text[found.start() : found.start() + 12]
        raise SystemExit(f"a host path is in the export near: {near!r}")


def export(run_id: str, data: Path, name: str, choice: str, kept: dict) -> dict:
    run = call(f"/runs/{run_id}")
    events = events_of(data, run_id)
    steps = steps_of(events, run["stages"], kept["answers"])
    layouts = {
        str(v["version"]): call(f"/runs/{run_id}/layout/{v['version']}") for v in run["versions"]
    }
    for step in steps:
        for key in ("check", "playtest"):
            if step[key] is not None and str(step[key]) not in kept[key + "s"]:
                raise SystemExit(f"no {key} kept for map version {step[key]}")
    scene = call(f"/runs/{run_id}/scene")
    folder = SEED / name / choice
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    for theme in scene["themes"]:
        glb = call(f"/runs/{run_id}/scene/{theme['name']}.glb")
        (folder / f"{theme['name']}.glb").write_bytes(glb)
        theme["glb"] = theme["preview"] = ""  # the demo makes its own file URLs
    sketch_png = call(f"/runs/{run_id}/sketch.png")
    shared = SEED / name / "sketch.png"
    if shared.is_file() and shared.read_bytes() != sketch_png:
        raise SystemExit("this fork read a different sketch picture than the first path")
    shared.write_bytes(sketch_png)
    run = {**run, "id": name, "question": None, "layout": None}
    path = {
        "sketch": name,
        "choice": choice,
        "run": run,
        "events": events,
        "steps": steps,
        "layouts": layouts,
        "checks": kept["checks"],
        "playtests": kept["playtests"],
        "rounds": kept["rounds"],
        "frames": kept["frames"],
        "barriers": kept["barriers"],
        "scene": scene,
        "left_out": call(f"/runs/{run_id}/left-out")["left_out"],
    }
    no_host_paths(path)
    (SEED / name / f"{choice}.json").write_text(json.dumps(path, separators=(",", ":")) + "\n")
    return path


def write_index(name: str, choice: str, branch: dict) -> None:
    """Lists the sketch's paths; the branch question must be the same in every fork."""
    index_file = SEED / "index.json"
    index = json.loads(index_file.read_text()) if index_file.is_file() else {"sketches": []}
    sketch = SKETCHES[name]
    entry = next((s for s in index["sketches"] if s["id"] == name), None)
    if entry is None:
        entry = {"id": name, "title": sketch["title"], "note": sketch["note"], "paths": []}
        index["sketches"].append(entry)
        index["sketches"].sort(key=lambda s: list(SKETCHES).index(s["id"]))
    digest = digest_of(branch)
    if entry.get("branch") and entry["branch"] != digest:
        raise SystemExit("this fork's branch question differs from the first path's: stopped")
    entry["branch"] = digest
    entry["branch_round"] = branch["round"]
    entry["photo"] = sketch["shown"]  # the frontend's copy of the same photo
    entry["choices"] = [o["id"] for o in branch["options"]] + [branch["skip"]]
    if choice not in entry["paths"]:
        entry["paths"].append(choice)
    entry["paths"].sort(key=entry["choices"].index)
    index_file.write_text(json.dumps(index, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--sketch", choices=list(SKETCHES))
    parser.add_argument(
        "--choice", default="first", help="an option id of the branch round, skip or first"
    )
    parser.add_argument("--mode", default="record_missing", choices=["record_missing", "replay"])
    parser.add_argument("--cap", type=float, default=0.50, help="the most all paths may spend, USD")
    parser.add_argument("--blender", default=shutil.which("blender") or "blender")
    args = parser.parse_args()
    if args.serve:
        serve_logged()
        return
    if not args.sketch:
        parser.error("--sketch is needed")
    ledger = spent_so_far()
    already = sum(entry["cost_usd"] for entry in ledger)
    if already >= args.cap - MARGIN_USD:
        raise SystemExit(f"${already:.4f} of the ${args.cap:.2f} cap is spent already")
    sketch = SKETCHES[args.sketch]
    data = Path(tempfile.mkdtemp(prefix="demo-paths-"))
    key_log = data / "keys.log"
    before = set(recordings())
    started = time.monotonic()
    server = serve(data, key_log, args.blender, args.mode, min(0.25, args.cap - already))
    guard = Guard(server, before, already, args.cap)
    choice = args.choice
    kept: dict = {key: {} for key in ("checks", "playtests", "rounds", "frames", "barriers")}
    kept["answers"] = {}
    try:
        run = post_photo(sketch["photo"])
        if run["model_mode"] != args.mode:
            raise SystemExit(f"the server runs in {run['model_mode']}, not {args.mode}")
        done, choice = drive(run["id"], args.sketch, args.choice, guard, kept)
        if done["status"] != "done":
            raise SystemExit(f"{args.sketch}/{args.choice}: {done['status']}: {done['error']}")
        export(run["id"], data, args.sketch, choice, kept)
        write_index(args.sketch, choice, kept["branch"])
    finally:
        new = guard.new()
        cost = cost_of(new)
        stop(server)
        keys = sorted(set(key_log.read_text().split())) if key_log.is_file() else []
        if new:
            entry = {"sketch": args.sketch, "choice": choice, "new_recordings": len(new)}
            ledger.append({**entry, "cost_usd": round(cost, 6)})
            SPEND.parent.mkdir(parents=True, exist_ok=True)
            SPEND.write_text(json.dumps(ledger, indent=2) + "\n")
        shutil.rmtree(data, ignore_errors=True)
    known = set(KEYS.read_text().split()) if KEYS.is_file() else set()
    KEYS.write_text("\n".join(sorted(known | set(keys))) + "\n")
    minutes = (time.monotonic() - started) / 60
    print(
        f"{args.sketch}/{choice}: {len(new)} new recordings, ${cost:.4f}; "
        f"total ${already + cost:.4f} of ${args.cap:.2f}; {minutes:.1f} min"
    )


if __name__ == "__main__":
    main()
