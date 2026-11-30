"""The paper sample from upload to scene over the API: recorded Jev answers, real rules and bots.

The Blender variant builds the real scene and skips where Blender is missing (CI); the other
writes placeholder files, so the rest of the run is checked everywhere.
"""

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent import playtest_stage
from app.main import create_app
from app.scene.runner import BlenderNotFound, find_blender
from app.settings import Settings

PAPER = Path(__file__).resolve().parents[2] / "docs" / "samples" / "paper-sketch.png"
FLOW = [
    *("read", "read_question", "check", "playtest", "propose_fixes", "approve", "apply"),
    *("openings", "approve_fence", "scene"),
]


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(playtest_stage, "BATCHES", 2)  # a few bot rounds: the flow, not the odds
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", 6)
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    with TestClient(create_app(settings)) as client:
        yield client


def settle(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 300  # a real scene takes Blender a while
    while time.monotonic() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] not in ("queued", "running"):
            return body
        time.sleep(0.05)
    raise AssertionError("run did not settle")


def reply(client: TestClient, run: dict[str, Any], answer: str) -> dict[str, Any]:
    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": answer}
    assert client.post(f"/runs/{run['id']}/answer", json=body).status_code == 202
    return settle(client, run["id"])


def paper_to_scene(client: TestClient) -> dict[str, Any]:
    """Uploads the sample, keeps no wall under a letter, drops the ground behind its gap, approves
    one fix, skips the rest and keeps the opening open."""
    upload = {"image": ("paper-sketch.png", PAPER.read_bytes(), "image/png")}
    response = client.post("/runs", files=upload)
    assert response.status_code == 202, response.text
    run = settle(client, response.json()["id"])
    assert (run["status"], run["question"]["kind"]) == ("waiting", "letter_wall")
    run = reply(client, run, json.dumps({o["id"]: "letter" for o in run["question"]["options"]}))
    assert (run["status"], run["question"]["kind"]) == ("waiting", "outside")
    run = reply(client, run, "outside")
    assert (run["status"], run["stage"], run["question"]["round"]) == ("waiting", "approve", 1)
    run = reply(client, run, run["question"]["options"][0]["id"])
    while run["status"] == "waiting":
        run = reply(client, run, "skip")
    assert run["status"] == "done", run["error"]
    return run


def check_run(client: TestClient, run: dict[str, Any]) -> dict[str, Any]:
    """Every stage traced on the layout version it saw; the stages' spend adds up to the run's."""
    newest = run["versions"][-1]["version"]
    assert [v["stage"] for v in run["versions"]] == ["read", "apply"]
    assert run["layout"]["outside"]  # the answer reached the layout
    results = {name: client.get(f"/runs/{run['id']}/{name}") for name in ("check", "playtest")}
    results["scene"] = client.get(f"/runs/{run['id']}/scene")
    for name, response in results.items():
        assert response.status_code == 200, name
        assert response.json()["layout_version"] == newest, name

    stages = run["stages"]
    names = [s["stage"] for s in stages]
    reading = names[: names.index("check")]  # read asks Jev, reads again, asks the user, reads
    assert reading == ["read", "read", *["read_question", "read_question", "read"] * 2]
    assert {s["outcome"] for s in stages[: len(reading)]} == {"done", "asked"}
    assert set(names) == set(FLOW)
    assert stages[-1]["stage"] == "scene" and stages[-1]["layout_version"] == newest
    assert all(s["seconds"] >= 0 for s in stages)
    reads = [s for s in stages if s["stage"] == "read"]
    assert reads[0]["cost_usd"] > 0  # the recorded letters call, billed to the run
    assert run["cost_usd"] == pytest.approx(sum(s["cost_usd"] for s in stages))
    assert all(s["cost_usd"] == 0 for s in stages if s["stage"] != "read")
    return results["scene"].json()


@pytest.mark.real_stages
def test_the_paper_sample_becomes_a_scene(client: TestClient, fake_blender: list) -> None:
    run = paper_to_scene(client)
    scene = check_run(client, run)
    assert len(fake_blender) == len(scene["themes"])


@pytest.mark.real_stages
@pytest.mark.blender
def test_the_paper_sample_becomes_a_real_scene(client: TestClient) -> None:
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")
    run = paper_to_scene(client)
    scene = check_run(client, run)
    for theme in scene["themes"]:
        glb = client.get(theme["glb"])
        assert glb.status_code == 200 and glb.content[:4] == b"glTF"
        assert client.get(theme["preview"]).content[:8] == b"\x89PNG\r\n\x1a\n"
