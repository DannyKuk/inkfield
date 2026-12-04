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
    # the flank mix moved the playtest numbers in every recorded run's first request
    pytest.mark.xfail(reason="recorded runs need a paid re-record", run=False),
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
    # round 1 moves both spawns and round 3 adds a full cover by X; rounds 2 and 4 find no safe
    # change and are skipped, and rules 2 and 3 still fail. Then the Openings step offers its
    # fences at once; approved, the rules and bots look at the map again and the scene is built
    assert asked == [
        (1, None, "option_1"),
        (2, "no_safe_change", "skip"),
        (3, None, "option_1"),
        (4, "no_safe_change", "skip"),
        ("openings", None, "fence_all"),
    ]
    approved = [(v["round"], v["option"], v["cost"]) for v in run["versions"]]
    assert approved == [
        (None, None, None),
        (1, "option_1", 9.06),
        (3, "option_1", 7.0),
        (None, "fence_all", 6.0),
    ]
    notes = [v["note"] for v in run["versions"]]
    assert notes[1] == (
        "Move spawn A 5.1 m left and 11.9 m up, move spawn B 10.3 m right and 11.3 m down"
    )
    assert notes[2] == (
        "Add a full cover 0.5 x 2 m, 4.7 m from X, shrink the low cover above spawn B to 50%"
    )
    assert notes[3] == "Fence all openings"
    scene = client.get(f"/runs/{run['id']}/scene").json()
    assert scene["layout_version"] == run["versions"][-1]["version"]
    drawn = load_map("paper")
    assert run["layout"]["walls"] == drawn["walls"]  # no round changed a wall
    assert run["layout"]["markers"] == {
        "spawn_a": [13.0, 14.0],
        "spawn_b": [57.0, 30.0],
        "objective": [44.3, 29.6],
    }
    covers = run["layout"]["covers"]  # round 3 adds 1 full cover; the fences 4 low ones
    assert len(covers) == len(drawn["covers"]) + 5 and covers[-1]["height"] == "low"
    # the goal is not met: the scene says rules 2 and 3 still fail
    assert scene["note"].startswith("No more rounds: rule 2 still fails")
    assert "rule 3 still fails" in scene["note"]
