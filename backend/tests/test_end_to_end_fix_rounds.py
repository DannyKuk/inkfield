"""The paper layout through the API and the real fix rounds to the scene, on recorded answers.

Upload and reading stay in test_end_to_end.py: the reader's map is not the one Luna was recorded on.
"""

import math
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
        asked.append((ask["round"], ask["problem"], best))
        body = {"interrupt_id": ask["interrupt_id"], "answer": best}
        assert client.post(f"/runs/{run['id']}/answer", json=body).status_code == 202
        run = settle(client, run["id"])
    assert run["status"] == "done", run["error"]
    assert asked == [
        (1, None, "option_1"),
        (2, "no_safe_change", "skip"),
        (3, None, "option_1"),
        (4, None, "option_1"),
    ]
    approved = [(v["round"], v["option"], v["cost"]) for v in run["versions"]]
    assert approved == [
        (None, None, None),
        (1, "option_1", 3.9),
        (3, "option_1", 6.0),
        (4, "option_1", 5.0),
    ]
    scene = client.get(f"/runs/{run['id']}/scene").json()
    assert scene["layout_version"] == run["versions"][-1]["version"]
    drawn, built = load_map("paper")["walls"], run["layout"]["walls"]
    assert built[: len(drawn)] == drawn and len(built) == len(drawn) + 1  # round 4's wall is there
    (a, b) = (built[-1]["a"], built[-1]["b"])
    assert math.dist(a, b) == pytest.approx(4.8, abs=0.1)
    assert scene["note"] == (  # only rule 3 is left: round 4 made the play fair again
        "No more rounds: rule 3 still fails (An enemy from spawn B reaches a spot that sees "
        "spawn A in only 1.9 s (needs 5.0 s)). The scene is built from this map."
    )
