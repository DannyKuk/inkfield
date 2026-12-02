"""The paper layout through the API and the real fix rounds to the scene, on recorded answers.

Upload and reading stay in test_end_to_end.py: the reader's map is not the one Luna was recorded on.
"""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from tests.fix_runs import load_map

pytestmark = [
    pytest.mark.real_stages,
    pytest.mark.real_fixes,
    pytest.mark.usefixtures("recorded_bots"),  # the bots' games come from fixtures/bot_games.json
]


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        openrouter_api_key="sk-test-FAKE-or",
        model_mode="replay",
        fix_rounds="luna",
    )
    with TestClient(create_app(settings)) as client:
        yield client


def settle(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 600  # four rounds of bot play
    while time.monotonic() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] not in ("queued", "running"):
            return body
        time.sleep(0.2)
    raise AssertionError("run did not settle")


def test_the_paper_sample_goes_through_the_fix_rounds_to_the_scene(client: TestClient) -> None:
    response = client.post("/runs", json={"layout": load_map("paper")})
    assert response.status_code == 202, response.text
    run = settle(client, response.json()["id"])
    asked = []
    while run["status"] == "waiting":
        ask = run["question"]
        best = ask["options"][0]["id"] if ask["options"] else ask["skip"]
        asked.append((ask.get("round", ask["kind"]), ask["problem"], best))
        body = {"interrupt_id": ask["interrupt_id"], "answer": best}
        assert client.post(f"/runs/{run['id']}/answer", json=body).status_code == 202
        run = settle(client, run["id"])
    assert run["status"] == "done", run["error"]
    # rounds 1 to 3 each approve their best card: spawn B moved, X moved, spawn A screened and
    # cover 1 shrunk; round 4 has no card. After round 4 the Openings step offers a low fence
    # across the gap, then one along the open top-left edge; each approved, the rules and bots
    # look at the map again
    openings = [("openings", None, "fence_1")] * 2
    assert asked == [
        (1, None, "option_1"),
        (2, None, "option_1"),
        (3, None, "option_1"),
        (4, "no_safe_change", "skip"),
        *openings,
    ]
    approved = [(v["round"], v["option"], v["cost"]) for v in run["versions"]]
    assert approved == [
        (None, None, None),
        (1, "option_1", 3.23),
        (2, "option_1", 3.1),
        (3, "option_1", 11.0),
        (None, "fence_1", 3.0),
        (None, "fence_1", 3.0),
    ]
    assert run["versions"][1]["note"] == "Move spawn B 6.8 m right and 5.8 m down"
    assert run["versions"][2]["note"] == "Move X 0.3 m left and 4.4 m down"
    assert run["versions"][3]["note"].endswith("shrink cover 1 to 70%")
    assert run["versions"][-2]["note"].startswith("Add a low fence across the 2.9 m opening")
    assert run["versions"][-1]["note"].startswith("Add a 15.1 m low fence along the open edge")
    scene = client.get(f"/runs/{run['id']}/scene").json()
    assert scene["layout_version"] == run["versions"][-1]["version"]
    drawn = load_map("paper")
    assert run["layout"]["walls"] == drawn["walls"]  # no round changed a wall
    assert run["layout"]["markers"] == {
        "spawn_a": drawn["markers"]["spawn_a"],
        "spawn_b": [53.5, 24.5],
        "objective": [44.0, 34.0],
    }
    covers = run["layout"]["covers"]  # round 3 adds 2 full covers; the two fences 3 low ones
    assert len(covers) == len(drawn["covers"]) + 5 and covers[-1]["height"] == "low"
    # the paper sample misses the goal: only rule 3 still fails
    assert scene["note"].startswith("No more rounds: rule 3 still fails")
    for rule in (1, 2, 5, 9):
        assert f"rule {rule} " not in scene["note"]
