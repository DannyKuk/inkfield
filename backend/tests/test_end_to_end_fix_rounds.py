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
    # round 1 moves spawn B, round 2 moves X, round 3 shrinks a cover and adds a low one, round 4
    # finds no safe change and is skipped, and rule 3 still fails. Then the Openings step offers
    # its fences at once; approved, the rules and bots look at the map again and the scene is built
    assert asked == [
        (1, None, "option_1"),
        (2, None, "option_1"),
        (3, None, "option_1"),
        (4, "no_safe_change", "skip"),
        ("openings", None, "fence_all"),
    ]
    approved = [(v["round"], v["option"], v["cost"]) for v in run["versions"]]
    assert approved == [
        (None, None, None),
        (1, "option_1", 4.58),
        (2, "option_1", 2.71),
        (3, "option_1", 6.0),
        (None, "fence_all", 6.0),
    ]
    notes = [v["note"] for v in run["versions"]]
    assert notes[1] == "Move spawn B 13.3 m right and 5.3 m down"
    assert (
        notes[2] == "Move X 0.5 m left and 2.8 m down"
        " (1.6 m away from the wall 2.3 m left of X, to keep 2 m clear)"
    )
    assert (
        notes[3]
        == "Shrink the low cover above spawn B to 50%, add a low cover 4 x 0.5 m, 4.8 m from X"
    )
    assert notes[4] == "Fence all openings"
    scene = client.get(f"/runs/{run['id']}/scene").json()
    assert scene["layout_version"] == run["versions"][-1]["version"]
    drawn = load_map("paper")
    assert run["layout"]["walls"] == drawn["walls"]  # no round changed a wall
    assert run["layout"]["markers"] == {
        "spawn_a": [18.1, 25.9],
        "spawn_b": [60.0, 24.0],
        "objective": [43.8, 32.4],
    }
    covers = run["layout"][
        "covers"
    ]  # round 3 adds 1 low cover (and shrinks one); the fences 3 more
    assert len(covers) == len(drawn["covers"]) + 4 and covers[-1]["height"] == "low"
    assert scene["note"] == (
        "No more rounds: rule 3 still fails (An enemy from spawn B reaches a spot that sees "
        "spawn A in only 2.0 s (needs 5.0 s)). The scene is built from this map."
    )
