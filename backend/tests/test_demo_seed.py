"""The demo's saved paths: every choice in a sketch's branch round, each ending in a scene."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "demo" / "seed"
RECORDED = Path(__file__).resolve().parent / "fixtures" / "recorded"
DATA_URI = re.compile(r"data:[a-z/+]+;base64,[A-Za-z0-9+/=]+")
HOST_PATH = re.compile(r"(?:/private|/var|/tmp|/Users|/home|/opt|/Volumes)/|[A-Za-z]:\\")


def _index() -> dict:
    return json.loads((SEED / "index.json").read_text())


def _paths() -> list[tuple[str, str]]:
    return [(s["id"], choice) for s in _index()["sketches"] for choice in s["paths"]]


def _path(sketch: str, choice: str) -> dict:
    return json.loads((SEED / sketch / f"{choice}.json").read_text())


def _branch(path: dict, round_: int) -> tuple[int, dict]:
    """The step and question of the fix round where the visitor chooses, found by its number."""
    for at, step in enumerate(path["steps"]):
        event = path["events"][step["cut"] - 1] if step["cut"] else None
        if event and event["event"] == "question":
            question = event["data"]
            if question.get("kind") == "fix_round" and question["round"] == round_:
                return at, question
    raise AssertionError(f"the path has no fix round {round_}")


def test_both_sketches_have_a_path_for_every_choice_in_their_branch_round() -> None:
    sketches = {s["id"]: s for s in _index()["sketches"]}
    assert set(sketches) == {"paper", "whiteboard"}
    # The whiteboard's round 1 finds no safe change, so its visitor chooses in round 2.
    assert {k: s["branch_round"] for k, s in sketches.items()} == {"paper": 1, "whiteboard": 2}
    for sketch in sketches.values():
        assert sketch["paths"] == sketch["choices"], f"{sketch['id']} misses a saved choice"
        assert sketch["choices"][-1] == "skip"
        assert len(sketch["choices"]) > 1, f"{sketch['id']}'s branch round has no card"
        assert (ROOT / "frontend" / "public" / sketch["photo"].lstrip("/")).is_file()


@pytest.mark.parametrize(("sketch", "choice"), _paths())
def test_every_path_ends_in_its_scene(sketch: str, choice: str) -> None:
    path = _path(sketch, choice)
    steps = path["steps"]
    assert steps[0]["kind"] == "photo" and steps[-1]["kind"] == "scene"
    assert path["events"][steps[-1]["cut"] - 1]["data"]["status"] == "done"
    assert [s["cut"] for s in steps] == sorted(s["cut"] for s in steps)
    assert path["scene"]["themes"]
    for theme in path["scene"]["themes"]:
        assert (SEED / sketch / choice / f"{theme['name']}.glb").stat().st_size > 0
    assert (SEED / sketch / "sketch.png").is_file()


@pytest.mark.parametrize(("sketch", "choice"), _paths())
def test_every_step_has_what_it_shows(sketch: str, choice: str) -> None:
    path = _path(sketch, choice)
    for step in path["steps"]:
        for key, table in (("version", "layouts"), ("check", "checks"), ("playtest", "playtests")):
            if step[key] is not None:
                assert str(step[key]) in path[table], f"{key} {step[key]} is missing"
        if step["playtest"] is not None:
            rounds = path["rounds"][str(step["playtest"])]["rounds"]
            assert all(f"{step['playtest']}/{r['id']}" in path["frames"] for r in rounds)
        if step["kind"] == "question":
            assert "answer" in step


@pytest.mark.parametrize("sketch", [s["id"] for s in _index()["sketches"]])
def test_every_path_of_a_sketch_shares_its_start_and_branch_round(sketch: str) -> None:
    entry = next(s for s in _index()["sketches"] if s["id"] == sketch)
    paths = [_path(sketch, choice) for choice in entry["paths"]]
    branches = [_branch(p, entry["branch_round"]) for p in paths]
    asked = [{k: v for k, v in q.items() if k != "interrupt_id"} for _, q in branches]
    assert all(question == asked[0] for question in asked)
    assert [o["id"] for o in asked[0]["options"]] + [asked[0]["skip"]] == entry["paths"]
    start = [(s["kind"], s.get("answer")) for s in paths[0]["steps"][: branches[0][0]]]
    for path, (at, _) in zip(paths, branches, strict=True):
        assert path["steps"][at]["answer"] == path["choice"]
        assert [(s["kind"], s.get("answer")) for s in path["steps"][:at]] == start


def test_the_seed_holds_no_host_path_and_no_big_file() -> None:
    for file in SEED.rglob("*"):
        if file.is_file():
            assert file.stat().st_size < 5_000_000, f"{file.name} is over the commit limit"
        if file.suffix == ".json":
            text = DATA_URI.sub("", file.read_text())
            assert not HOST_PATH.search(text), f"{file.relative_to(SEED)} holds a host path"


def test_every_recording_the_demo_was_made_with_is_kept() -> None:
    keys = (SEED / "keys.txt").read_text().split()
    assert keys
    kept = {json.loads(path.read_text()).get("key") for path in RECORDED.rglob("*.json")}
    missing = [key for key in keys if key not in kept]
    assert not missing, f"recordings the demo needs are gone: {missing[:5]}"
