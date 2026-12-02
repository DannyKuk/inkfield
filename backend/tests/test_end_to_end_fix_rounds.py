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


class NeedsReRecord(Exception):
    """The run stopped on a request no recording answers."""


# It follows the paper run, which a snap in round 1 changed: re-record it with the run.
@pytest.mark.xfail(raises=NeedsReRecord, strict=True, reason="needs the paper run re-recorded")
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
    if run["status"] == "failed" and (run["error"] or "").startswith("ReplayMiss"):
        raise NeedsReRecord(run["error"])
    assert run["status"] == "done", run["error"]
    # rounds 1 and 2 find no safe change; round 3 shrinks cover 1; round 4 has no card. After
    # round 4 the Openings step offers a low fence across the gap, then one along the open
    # top-left edge; each approved, the rules and bots look at the map again
    openings = [("openings", None, "fence_1")] * 2
    assert asked == [
        (1, "no_safe_change", "skip"),
        (2, "no_safe_change", "skip"),
        (3, None, "option_1"),
        (4, "no_safe_change", "skip"),
        *openings,
    ]
    approved = [(v["round"], v["option"], v["cost"]) for v in run["versions"]]
    assert approved == [
        (None, None, None),
        (3, "option_1", 3.0),
        (None, "fence_1", 3.0),
        (None, "fence_1", 3.0),
    ]
    assert run["versions"][1]["note"] == "Shrink cover 1 to 50%"
    assert run["versions"][-2]["note"].startswith("Add a low fence across the 2.9 m opening")
    assert run["versions"][-1]["note"].startswith("Add a 15.1 m low fence along the open edge")
    scene = client.get(f"/runs/{run['id']}/scene").json()
    assert scene["layout_version"] == run["versions"][-1]["version"]
    drawn = load_map("paper")
    assert run["layout"]["walls"] == drawn["walls"]  # no round changed a wall
    assert run["layout"]["markers"] == drawn["markers"]  # no spawn or X move was safe
    covers = run["layout"]["covers"]  # round 3 shrank cover 1; the two fences add 3 low covers
    assert len(covers) == len(drawn["covers"]) + 3 and covers[-1]["height"] == "low"
    # the paper sample misses the goal: rule 9 is fixed, rules 1, 2, 3 and 5 still fail
    assert scene["note"].startswith("No more rounds: rule 1 still fails")
    assert "rule 9" not in scene["note"]
