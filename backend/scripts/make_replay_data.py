"""Writes the landing page's replay data (landing/public/replay) from the saved whiteboard paths.

    cd backend && uv run python -m scripts.make_replay_data
    cd backend && uv run python -m scripts.make_replay_data import REF

No model call. The first builds the data from landing/replay-source, which stays after the demo
branch is gone; `import` re-cuts that source from the saved paths in a ref.
"""

import argparse
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

from app.agent.playtest_stage import FAIR_BAND, is_fair

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "landing" / "replay-source"
OUT = REPO / "landing" / "public" / "replay"
SEED = "demo/seed/whiteboard"
SCHEMA = 1

# Output choice id -> the saved path's file name.
CHOICES = {"approve": "option_1", "skip": "skip"}
PHOTO = "whiteboard.webp"
SCENES = {"approve": "approve-industrial.glb", "skip": "skip-industrial.glb"}
# Binary output file -> where `import` finds it under SEED.
BINARIES = {
    PHOTO: "sketch.png",
    SCENES["approve"]: "option_1/industrial.glb",
    SCENES["skip"]: "skip/industrial.glb",
}
FRAMES_KEY = "1/swapped-1"  # the shortest saved round on the as-read map that spawn A's side wins
ROUND_FILE = "bot-round.json"
ROUND_NAMES = {
    "spawns": "Spawns",
    "objective": "Objective",
    "obstacles": "Obstacles",
    "structure": "Structure",
}
ACTION_WORDS = {"move_objective": "move_x", "add_cover": "add_cover"}
READER_ANSWERS = {"letter": "Just the letter"}
BOTS_RULE = {"id": 12, "name": "Bots say fair", "kind": "must"}
BOTS_GOAL = "Each side should win 45-55% of the bots' decided rounds."
BORDERLINE = " (borderline)"
TEAM_AT_SPAWN_A = {"normal": "A", "swapped": "B"}


def dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def rate_percent(rate: float) -> float:
    """A win rate in percent, one decimal; more decimals until a rate out of the band reads out."""
    lo, hi = FAIR_BAND
    if lo <= rate <= hi:
        return float(f"{rate * 100:.1f}")
    for digits in range(1, 7):
        text = f"{rate * 100:.{digits}f}"
        if not lo <= float(text) / 100 <= hi:
            return float(text)
    return float(f"{rate * 100:.6f}")


def team_a(play: dict[str, Any]) -> dict[str, float]:
    """Shares in percent: team A as drawn, team A sides swapped, spawn A's side over both."""
    return {
        "normal": rate_percent(play["normal"]["a_win_rate"]),
        "swapped": rate_percent(play["swapped"]["a_win_rate"]),
        "both": rate_percent(play["spawn_a_win_rate"]),
    }


def verdict(play: dict[str, Any]) -> tuple[str, str]:
    if is_fair(play):
        key, word = "fair", "Fair"
    elif play["spawn_a_win_rate"] > FAIR_BAND[1]:
        key, word = "leans_a", "Leans A"
    elif play["spawn_a_win_rate"] < FAIR_BAND[0]:
        key, word = "leans_b", "Leans B"
    else:
        key, word = "uneven", "Uneven"
    return key, word + (BORDERLINE if play.get("borderline") else "")


def bots_share(play: dict[str, Any], key: str) -> str:
    """The app's rule 12 wording: the pooled lean, else the share furthest from even."""
    pooled = play["spawn_a_win_rate"]
    if key == "leans_a":
        return f"leans A, {rate_percent(pooled)}%"
    if key == "leans_b":
        return f"leans B, {rate_percent(1 - pooled)}%"
    rates = [play["normal"]["a_win_rate"], play["swapped"]["a_win_rate"]]
    worst = max(rates, key=lambda r: abs(r - 0.5))
    return f"team A wins {rate_percent(worst)}%"


def bots_rule(play: dict[str, Any]) -> dict[str, Any]:
    """Rule 12 as a rule row: the check has rules 1-11, the bots' goal comes from the playtest."""
    key, _ = verdict(play)
    suffix = BORDERLINE if play.get("borderline") else ""
    text = "fair" if key == "fair" else bots_share(play, key)
    return {
        **BOTS_RULE,
        "passed": key == "fair",
        "explanation": f"Bots: {text}{suffix}. {BOTS_GOAL}",
    }


def rule_rows(check: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for rule in check["rules"]:
        row = {k: rule[k] for k in ("id", "name", "kind", "passed", "explanation")}
        if not rule["passed"] and rule["location"]:
            row["location"] = rule["location"]
        rows.append(row)
    return rows


def failing_ids(check: dict[str, Any], play: dict[str, Any] | None) -> list[int]:
    ids = [r["id"] for r in check["rules"] if not r["passed"]]
    if play is not None and not is_fair(play):
        ids.append(BOTS_RULE["id"])
    return ids


def trim_play(play: dict[str, Any]) -> dict[str, Any]:
    return {
        **{k: play[k] for k in ("rounds", "fair", "borderline") if k in play},
        "normal": {"a_win_rate": play["normal"]["a_win_rate"]},
        "swapped": {"a_win_rate": play["swapped"]["a_win_rate"]},
        "spawn_a_win_rate": play["spawn_a_win_rate"],
    }


def trim_option(option: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "label", "actions", "spawn_a_win_rate", "fixes", "breaks", "borderline", "reason")
    return {
        **{k: option[k] for k in keys},
        "normal": {"a_win_rate": option["normal"]["a_win_rate"]},
        "swapped": {"a_win_rate": option["swapped"]["a_win_rate"]},
    }


def trim_question(data: dict[str, Any]) -> dict[str, Any]:
    today = data["today"]
    return {
        "round": data["round"],
        "rounds": data["rounds"],
        "round_kind": data["round_kind"],
        "escalation": data["escalation"],
        "failing": data["failing"],
        "problem": data["problem"],
        "today": trim_play(today),
        "options": [trim_option(o) for o in data["options"]],
        "tried": [t["idea"] for t in data["tried"]],
    }


def trim_path(path: dict[str, Any]) -> dict[str, Any]:
    """The parts of a saved path the replay reads; events, stages and other rounds go."""
    questions = [e["data"] for e in path["events"] if e["event"] == "question"]
    reader = questions[0]
    theme = next(t for t in path["scene"]["themes"] if t["name"] == path["scene"]["theme"])
    return {
        "sketch": path["sketch"],
        "choice": path["choice"],
        "reader_question": {
            "text": reader["question"],
            "letters": [o["label"] for o in reader["options"]],
        },
        "steps": [
            {k: s[k] for k in ("kind", "answer", "version", "check", "playtest") if k in s}
            for s in path["steps"]
        ],
        "questions": [trim_question(q) for q in questions[1:]],
        "versions": path["run"]["versions"],
        "layouts": path["layouts"],
        "checks": path["checks"],
        "playtests": {k: trim_play(v) for k, v in path["playtests"].items()},
        "frames": {FRAMES_KEY: path["frames"][FRAMES_KEY]},
        "scene": {
            "layout_version": path["scene"]["layout_version"],
            "theme": theme["name"],
            "sky": theme["sky"],
            "note": path["scene"]["note"],
        },
    }


def git_show(ref: str, path: str) -> bytes:
    return subprocess.run(
        ["git", "show", f"{ref}:{path}"], check=True, capture_output=True, cwd=REPO
    ).stdout


def to_webp(png: bytes) -> bytes:
    """The photo as WebP without metadata: as PNG it was most of the page's weight."""
    out = io.BytesIO()
    with Image.open(io.BytesIO(png)) as image:
        image.convert("RGB").save(out, "WEBP", quality=82, method=6)
    return out.getvalue()


def import_source(ref: str, source: Path = SOURCE, out: Path = OUT) -> None:
    """Writes the trimmed paths and the manifest; copies the photo and scenes to the output."""
    (source / "whiteboard").mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    for name in CHOICES.values():
        trimmed = trim_path(json.loads(git_show(ref, f"{SEED}/{name}.json")))
        (source / "whiteboard" / f"{name}.json").write_text(dump(trimmed))
    files = {}
    for target, member in BINARIES.items():
        data = git_show(ref, f"{SEED}/{member}")
        if target == PHOTO:
            data = to_webp(data)
        (out / target).write_bytes(data)
        files[target] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    commit = subprocess.run(
        ["git", "rev-parse", ref], check=True, capture_output=True, text=True, cwd=REPO
    ).stdout.strip()
    (source / "manifest.json").write_text(dump({"from": ref, "commit": commit, "files": files}))


def check_binaries(source: Path, binaries: Path) -> None:
    manifest = json.loads((source / "manifest.json").read_text())
    for name, want in manifest["files"].items():
        data = (binaries / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != want["sha256"]:
            raise SystemExit(f"{name} does not match replay-source/manifest.json")


def action_word(path: dict[str, Any], version: dict[str, Any]) -> str:
    question = next(q for q in path["questions"] if q["round"] == version["round"])
    option = next(o for o in question["options"] if o["id"] == version["option"])
    action = option["actions"][0]["action"]
    return ACTION_WORDS.get(action, action)


def map_ids(choice: str, path: dict[str, Any]) -> dict[int, str]:
    """Map id per version: 'as_read', or the choice, the card's round and what it did."""
    ids = {}
    for version in path["versions"]:
        n = version["version"]
        ids[n] = (
            "as_read"
            if n == 1
            else f"{choice}_round{version['round']}_{action_word(path, version)}"
        )
    return ids


def card_of(option: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": option["label"],
        "actions": option["actions"],
        "fixes": option["fixes"],
        "breaks": option["breaks"],
        "borderline": option["borderline"],
        "note": option["reason"],
        "after": team_a(option),
    }


def fix_step(question: dict[str, Any], answer: str) -> dict[str, Any]:
    kind = question["round_kind"]
    step: dict[str, Any] = {
        "kind": "fix_round",
        "round": question["round"],
        "round_kind": kind,
        "title": f"Fix round {question['round']} of {question['rounds']}: {ROUND_NAMES[kind]}",
        "text": question["escalation"],
        "failing": question["failing"],
        "today": team_a(question["today"]),
        "answer": answer,
    }
    if question["options"]:
        step["card"] = card_of(question["options"][0])
    else:
        step["no_safe_change"] = True
        step["tried"] = question["tried"]
    return step


def result_fields(path: dict[str, Any], version: int, ids: dict[int, str]) -> dict[str, Any]:
    check, play = path["checks"][str(version)], path["playtests"][str(version)]
    key, word = verdict(play)
    failing = failing_ids(check, play)
    return {
        "map": ids[version],
        "rules": rule_rows(check),
        "bots": bots_rule(play),
        "team_a": team_a(play),
        "verdict": key,
        "verdict_text": word,
        "failing": failing,
        "need_work": len(failing),
    }


def path_steps(choice: str, path: dict[str, Any]) -> list[dict[str, Any]]:
    ids = map_ids(choice, path)
    steps: list[dict[str, Any]] = []
    questions = iter(path["questions"])
    version = 1
    for src in path["steps"]:
        kind = src["kind"]
        if kind == "photo":
            steps.append({"kind": "photo"})
        elif kind == "question" and src["version"] is None:
            answers = json.loads(src["answer"])
            label = READER_ANSWERS[next(iter(answers.values()))]
            steps.append({"kind": "read_question", **path["reader_question"], "answer": label})
        elif kind == "read":
            steps.append({"kind": "read", "map": ids[1]})
        elif kind == "check":
            check = path["checks"][str(src["check"])]
            failing = failing_ids(check, None)
            steps.append(
                {
                    "kind": "check",
                    "map": ids[src["version"]],
                    "rules": rule_rows(check),
                    "failing": failing,
                    "need_work": len(failing),
                }
            )
        elif kind == "playtest":
            play = path["playtests"][str(src["playtest"])]
            key, word = verdict(play)
            step = {
                "kind": "playtest",
                "map": ids[src["version"]],
                "rounds_per_arrangement": play["rounds"],
                "team_a": team_a(play),
                "verdict": key,
                "verdict_text": word,
                "bots": bots_rule(play),
            }
            if src["version"] == 1:
                step["watch"] = ROUND_FILE
            steps.append(step)
        elif kind == "question":
            steps.append(
                fix_step(next(questions), "approve" if src["answer"] == "option_1" else "skip")
            )
        elif kind == "result":
            if src["version"] != version:
                version = src["version"]
                steps[-1]["card"]["map"] = ids[version]
                steps.append({"kind": "retest", **result_fields(path, version, ids)})
        elif kind == "scene":
            steps.append(
                {
                    "kind": "scene",
                    "map": ids[src["version"]],
                    "theme": path["scene"]["theme"],
                    "sky": path["scene"]["sky"],
                    "note": path["scene"]["note"],
                    "glb": SCENES[choice],
                }
            )
    return steps


def split_at_branch(
    approve: list[dict[str, Any]], skip: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """The steps both paths share, ending at the branch round's card, and each path's own after."""
    n = next(i for i, (a, s) in enumerate(zip(approve, skip, strict=False)) if a != s)
    a, s = dict(approve[n]), dict(skip[n])
    if a["kind"] != "fix_round" or a.pop("answer") != "approve" or s.pop("answer") != "skip":
        raise SystemExit("the paths do not branch in a fix round")
    a["card"] = {k: v for k, v in a["card"].items() if k != "map"} | {
        "map": approve[n]["card"]["map"]
    }
    if {**a, "card": {k: v for k, v in a["card"].items() if k != "map"}} != s:
        raise SystemExit("the paths differ in the branch round's cards")
    return approve[:n] + [a], approve[n + 1 :], skip[n + 1 :]


def bot_round(paths: dict[str, dict[str, Any]], ids: dict[int, str]) -> dict[str, Any]:
    first, second = (p["frames"][FRAMES_KEY] for p in paths.values())
    if first != second:
        raise SystemExit("the paths hold different frames for the shared map")
    arrangement = FRAMES_KEY.split("/")[1].split("-")[0]
    at_a = TEAM_AT_SPAWN_A[arrangement]
    at_b = "B" if at_a == "A" else "A"
    frames = {k: v for k, v in first.items() if k != "layout_version"}
    return {
        "map": ids[1],
        "arrangement": arrangement,
        "team_at_spawn_a": at_a,
        "team_at_spawn_b": at_b,
        "winner_team": at_a if frames["winner"] == "spawn_a" else at_b,
        **frames,
    }


def final_of(steps: list[dict[str, Any]]) -> dict[str, Any]:
    last = next(s for s in reversed(steps) if s["kind"] == "retest")
    keys = ("verdict", "verdict_text", "team_a", "failing", "need_work")
    names = {r["id"]: r["name"] for r in [*last["rules"], last["bots"]]}
    failing_rules = [{"id": i, "name": names[i]} for i in last["failing"]]
    return {
        **{k: last[k] for k in keys},
        "failing_rules": failing_rules,
        "scene": steps[-1]["glb"],
        "map": steps[-1]["map"],
    }


def build(source: Path = SOURCE, out: Path = OUT, binaries: Path | None = None) -> None:
    binaries = binaries or out
    check_binaries(source, binaries)
    paths = {
        c: json.loads((source / "whiteboard" / f"{n}.json").read_text()) for c, n in CHOICES.items()
    }
    all_steps = {c: path_steps(c, p) for c, p in paths.items()}
    prefix, approve_rest, skip_rest = split_at_branch(all_steps["approve"], all_steps["skip"])
    rests = {"approve": approve_rest, "skip": skip_rest}
    prefix_ids = map_ids("approve", paths["approve"])
    maps = {}
    for choice, path in paths.items():
        for version, map_id in map_ids(choice, path).items():
            maps[map_id] = path["layouts"][str(version)]
    card = prefix[-1]["card"]
    labels = {"approve": f"Approve: {card['label']}", "skip": "Skip this round"}
    choices = [
        {"id": c, "label": labels[c], "steps": rests[c], "final": final_of(prefix + rests[c])}
        for c in CHOICES
    ]
    doc = {
        "schema": SCHEMA,
        "sketch": "whiteboard",
        "photo": PHOTO,
        "size_m": maps["as_read"]["size_m"],
        "fair_band": [round(b * 100) for b in FAIR_BAND],
        "maps": maps,
        "steps": prefix,
        "choices": choices,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "whiteboard.json").write_text(dump(doc))
    (out / ROUND_FILE).write_text(dump(bot_round(paths, prefix_ids)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("build")
    refresh = sub.add_parser("import")
    refresh.add_argument("ref", help="git ref that holds demo/seed/whiteboard")
    args = parser.parse_args()
    if args.command == "import":
        import_source(args.ref)
    build()
    print(f"wrote {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
