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
    # the bots now play X and the spawns spread, so Luna's map text changed: a paid re-record
    pytest.mark.xfail(
        raises=AssertionError, strict=True, reason="Luna's answers need re-recording"
    ),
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
    # rounds 1 to 3 each approve their best card (both spawns moved, X moved, a full cover added
    # and cover 1 shrunk) and round 3 meets the goal, so there is no round 4. Then the Openings
    # step offers both fences at once (the gap and the open top-left edge); approved, the rules
    # and bots look at the map again and the scene is built
    assert asked == [
        (1, None, "option_1"),
        (2, None, "option_1"),
        (3, None, "option_1"),
        ("openings", None, "fence_all"),
    ]
    approved = [(v["round"], v["option"], v["cost"]) for v in run["versions"]]
    assert approved == [
        (None, None, None),
        (1, "option_1", 7.46),
        (2, "option_1", 4.7),
        (3, "option_1", 7.0),
        (None, "fence_all", 6.0),
    ]
    notes = [v["note"] for v in run["versions"]]
    assert (
        notes[1] == "Move spawn A 5.1 m left and 14.1 m down, move spawn B 6.3 m right and 2.7 m up"
    )
    assert notes[2] == "Move X 10.8 m left"
    assert notes[3].startswith("Add a full cover 0.8 x 1.9 m, ")
    assert notes[3].endswith("shrink the low cover right of spawn B to 50%")
    assert notes[4] == "Fence all openings"
    scene = client.get(f"/runs/{run['id']}/scene").json()
    assert scene["layout_version"] == run["versions"][-1]["version"]
    drawn = load_map("paper")
    assert run["layout"]["walls"] == drawn["walls"]  # no round changed a wall
    assert run["layout"]["markers"] == {
        "spawn_a": [13.0, 40.0],
        "spawn_b": [53.0, 16.0],
        "objective": [33.5, 29.6],
    }
    covers = run["layout"]["covers"]  # round 3 adds 1 full cover; the two fences 3 low ones
    assert len(covers) == len(drawn["covers"]) + 4 and covers[-1]["height"] == "low"
    assert scene["note"] is None  # the paper sample meets the goal: no rule fails
