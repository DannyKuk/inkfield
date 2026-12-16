"""The landing page's replay data: numbers from the saved paths, small and clean files."""

import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any

import pytest

from app.agent.playtest_stage import is_fair
from app.layout import Layout
from scripts import make_replay_data as replay

SOURCE = replay.SOURCE
OUT = replay.OUT
LIMIT = 3_000_000
HOST_PATH = re.compile(
    rb"/(?:private|var/folders|tmp|Users|home|Volumes)/|(?<![A-Za-z0-9])[A-Za-z]:\\(?:Users|Documents)"
)
SECRET = re.compile(rb"sk-[A-Za-z0-9_-]{8}|api[_-]?key|OPENROUTER|Bearer |BEGIN [A-Z ]*PRIVATE")
IMAGE_DATA = re.compile(rb"data:image")
WEBP_CHUNKS = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH"}
PHOTO_LIMIT = 200_000


def load(path: Path) -> Any:
    return json.loads(path.read_text())


@pytest.fixture(scope="module")
def saved() -> dict[str, dict[str, Any]]:
    return {c: load(SOURCE / "whiteboard" / f"{n}.json") for c, n in replay.CHOICES.items()}


@pytest.fixture(scope="module")
def doc() -> dict[str, Any]:
    return load(OUT / "whiteboard.json")


def pct(share: float) -> float:
    return round(share * 100, 1)


def steps_of(doc: dict[str, Any], choice: str) -> list[dict[str, Any]]:
    return doc["steps"] + next(c for c in doc["choices"] if c["id"] == choice)["steps"]


def of_kind(steps: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [s for s in steps if s["kind"] == kind]


def test_committed_files_are_what_the_script_writes(tmp_path: Path) -> None:
    replay.build(SOURCE, tmp_path, binaries=OUT)
    for name in ("whiteboard.json", replay.ROUND_FILE):
        assert (tmp_path / name).read_bytes() == (OUT / name).read_bytes(), name


def test_binaries_match_the_manifest() -> None:
    manifest = load(SOURCE / "manifest.json")["files"]
    assert set(manifest) == set(replay.BINARIES)
    for name, want in manifest.items():
        data = (OUT / name).read_bytes()
        assert (len(data), hashlib.sha256(data).hexdigest()) == (want["bytes"], want["sha256"]), (
            name
        )


def test_headline_numbers(doc: dict[str, Any]) -> None:
    approve, skip = steps_of(doc, "approve"), steps_of(doc, "skip")
    first = of_kind(approve, "playtest")[0]
    assert first["team_a"] == {"both": 64.2, "normal": 64.5, "swapped": 36.2}
    card = of_kind(approve, "fix_round")[1]["card"]
    assert card["label"] == "Move X 1.7 m right and 2.2 m up"
    assert card["after"]["both"] == 52.9
    end = next(c for c in doc["choices"] if c["id"] == "approve")["final"]
    assert (end["verdict"], end["team_a"]["normal"], end["team_a"]["swapped"]) == (
        "fair",
        50.9,
        50.0,
    )
    assert end["failing"] == [8]
    end = next(c for c in doc["choices"] if c["id"] == "skip")["final"]
    assert (end["verdict_text"], end["team_a"]["both"], end["need_work"]) == ("Leans A", 61.0, 3)
    assert [r["id"] for r in end["failing_rules"]] == [8, 11, 12]
    assert (
        of_kind(approve, "fix_round")[0]["no_safe_change"]
        and "card" not in of_kind(skip, "fix_round")[0]
    )


def assert_shares(shown: dict[str, float], saved: dict[str, Any]) -> None:
    """normal and swapped are team A's share in that arrangement, both is spawn A's side pooled."""
    assert shown == {
        "normal": pytest.approx(pct(saved["normal"]["a_win_rate"]), abs=0.06),
        "swapped": pytest.approx(pct(saved["swapped"]["a_win_rate"]), abs=0.06),
        "both": pytest.approx(pct(saved["spawn_a_win_rate"]), abs=0.06),
    }


def saved_results(path: dict[str, Any]) -> list[tuple[str, int]]:
    """(kind, version) of each check, playtest and re-test the saved path shows, in order."""
    seen, out = 1, []
    for step in path["steps"]:
        if step["kind"] in ("check", "playtest"):
            out.append((step["kind"], step["version"]))
        elif step["kind"] == "result" and step["version"] != seen:
            seen = step["version"]
            out.append(("retest", seen))
    return out


def test_every_number_and_rule_is_the_saved_one(
    doc: dict[str, Any], saved: dict[str, dict[str, Any]]
) -> None:
    for choice, path in saved.items():
        steps = steps_of(doc, choice)
        shown = [s for s in steps if s["kind"] in ("check", "playtest", "retest")]
        for step, (kind, version) in zip(shown, saved_results(path), strict=True):
            assert step["kind"] == kind
            if kind != "playtest":
                rules = path["checks"][str(version)]["rules"]
                assert [(r["id"], r["passed"], r["explanation"]) for r in step["rules"]] == [
                    (r["id"], r["passed"], r["explanation"]) for r in rules
                ]
            if kind != "check":
                play = path["playtests"][str(version)]
                assert_shares(step["team_a"], play)
                assert play["fair"] == is_fair(play)
                borderline = " (borderline)" if play["borderline"] else ""
                assert step["verdict_text"].endswith(borderline)
                assert step["bots"]["explanation"].split(". ")[0].endswith(borderline)
        for step, question in zip(of_kind(steps, "fix_round"), path["questions"], strict=True):
            assert step["round"] == question["round"]
            assert_shares(step["today"], question["today"])
            for option in question["options"]:
                assert step["card"]["label"] == option["label"]
                assert_shares(step["card"]["after"], option)


def test_both_paths_share_the_start_and_split_at_the_branch_round(
    doc: dict[str, Any], saved: dict[str, dict[str, Any]]
) -> None:
    approve, skip = saved["approve"], saved["skip"]
    assert approve["steps"][:7] == skip["steps"][:7]
    assert approve["steps"][7]["kind"] == skip["steps"][7]["kind"] == "question"
    assert approve["questions"][0] == skip["questions"][0]
    assert approve["questions"][1] == skip["questions"][1]
    assert approve["layouts"]["1"] == skip["layouts"]["1"]
    assert approve["frames"] == skip["frames"]
    branch = doc["steps"][-1]
    assert (branch["kind"], branch["round"]) == ("fix_round", 2) and "answer" not in branch
    assert [c["id"] for c in doc["choices"]] == ["approve", "skip"]


def test_each_choice_ends_in_its_own_scene(doc: dict[str, Any]) -> None:
    ends = {c["id"]: c["steps"][-1] for c in doc["choices"]}
    assert {k: v["kind"] for k, v in ends.items()} == {"approve": "scene", "skip": "scene"}
    assert ends["approve"]["glb"] != ends["skip"]["glb"]
    assert ends["approve"]["map"] != ends["skip"]["map"]
    finals = {c["id"]: c["final"] for c in doc["choices"]}
    assert finals["approve"]["verdict"] != finals["skip"]["verdict"]
    for name in replay.SCENES.values():
        data = (OUT / name).read_bytes()
        assert data[:4] == b"glTF" and struct.unpack("<I", data[8:12])[0] == len(data)
    assert (OUT / replay.SCENES["approve"]).read_bytes() != (
        OUT / replay.SCENES["skip"]
    ).read_bytes()


def test_maps_are_valid_layouts_and_every_step_finds_its_map(doc: dict[str, Any]) -> None:
    for layout in doc["maps"].values():
        Layout.model_validate(layout)
    steps = doc["steps"] + [s for c in doc["choices"] for s in c["steps"]]
    used = {s["map"] for s in steps if "map" in s} | {
        s["card"]["map"] for s in steps if "card" in s and "map" in s["card"]
    }
    assert used == set(doc["maps"])


def test_bot_round_is_won_by_the_side_the_verdict_leans_to(doc: dict[str, Any]) -> None:
    rnd = load(OUT / replay.ROUND_FILE)
    assert rnd["map"] == "as_read" and rnd["arrangement"] in ("normal", "swapped")
    assert (
        len(rnd["frames"]) == len(rnd["times"]) and len(rnd["bots"]) == len(rnd["frames"][0]) == 10
    )
    swapped = rnd["arrangement"] == "swapped"
    assert (rnd["team_at_spawn_a"], rnd["team_at_spawn_b"]) == (
        ("B", "A") if swapped else ("A", "B")
    )
    winner = rnd["team_at_spawn_a"] if rnd["winner"] == "spawn_a" else rnd["team_at_spawn_b"]
    assert rnd["winner_team"] == winner
    playtest = of_kind(doc["steps"], "playtest")[0]
    assert playtest["watch"] == replay.ROUND_FILE and playtest["map"] == rnd["map"]
    assert playtest["verdict"] == "leans_a" and rnd["winner"] == "spawn_a"
    assert rnd["seconds"] <= 20


def test_rule_twelve_words_match_the_apps(doc: dict[str, Any]) -> None:
    first = of_kind(steps_of(doc, "approve"), "playtest")[0]
    assert first["bots"]["explanation"].startswith("Bots: leans A, 64.2%. ")
    retest = of_kind(steps_of(doc, "approve"), "retest")[0]
    assert retest["verdict_text"] == "Fair (borderline)"
    assert retest["bots"]["explanation"].startswith("Bots: fair (borderline). ")


def test_total_size_is_under_three_megabytes() -> None:
    sizes = {p.name: p.stat().st_size for p in OUT.iterdir()}
    assert set(sizes) == {
        replay.PHOTO,
        replay.ROUND_FILE,
        "whiteboard.json",
        *replay.SCENES.values(),
    }
    assert sum(sizes.values()) < LIMIT, sum(sizes.values())


def test_no_host_path_key_or_image_data_in_any_file() -> None:
    for folder in (OUT, SOURCE):
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            data = path.read_bytes()
            for rule, pattern in (
                ("host path", HOST_PATH),
                ("key", SECRET),
                ("embedded image", IMAGE_DATA),
            ):
                assert not pattern.search(data), f"{rule} in {path.relative_to(folder)}"


def test_photo_is_small_webp_without_metadata_chunks() -> None:
    data = (OUT / replay.PHOTO).read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    assert struct.unpack("<I", data[4:8])[0] == len(data) - 8
    names, i = [], 12
    while i < len(data):
        name, size = struct.unpack("<4sI", data[i : i + 8])
        names.append(name)
        i += 8 + size + size % 2
    assert i == len(data)
    assert set(names) <= WEBP_CHUNKS, sorted(set(names) - WEBP_CHUNKS)
    assert len(data) < PHOTO_LIMIT, len(data)


def test_scenes_hold_no_external_files_or_metadata() -> None:
    for name in replay.SCENES.values():
        data = (OUT / name).read_bytes()
        size = struct.unpack("<I", data[12:16])[0]
        gltf = json.loads(data[20 : 20 + size])
        assert not gltf.get("images") and not any("uri" in b for b in gltf["buffers"])
        assert set(gltf["asset"]) <= {"generator", "version"}
