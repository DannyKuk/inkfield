"""GET /runs/{id}/check, /playtest, /scene and the scene files with the stub graph."""

import asyncio
import json
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agent import check_stage, stubs
from app.main import create_app
from app.scene.themes import THEMES, sky_hex
from app.settings import Settings
from tests.test_api_runs import FIXTURES, assert_error, sample_layout, settle
from tests.test_pipeline_stages import small_batches  # noqa: F401


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def start(client: TestClient) -> tuple[str, dict]:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    return run_id, settle(client, run_id)


def finish(client: TestClient, run_id: str, run: dict) -> dict:
    while run["status"] == "waiting":
        body = {"interrupt_id": run["question"]["interrupt_id"], "answer": "skip"}
        assert client.post(f"/runs/{run_id}/answer", json=body).status_code == 202
        run = settle(client, run_id)
    return run


def test_check_and_playtest_are_there_at_the_first_question(client: TestClient) -> None:
    run_id, run = start(client)
    assert run["status"] == "waiting"

    check = client.get(f"/runs/{run_id}/check")
    assert check.status_code == 200
    body = check.json()
    assert body["passed"] is False
    rule = body["rules"][0]
    assert set(rule) == {
        "id",
        "name",
        "kind",
        "passed",
        "value",
        "threshold",
        "unit",
        "explanation",
        "location",
    }
    assert rule["kind"] in ("must", "suggest") and rule["location"]

    playtest = client.get(f"/runs/{run_id}/playtest")
    assert playtest.status_code == 200
    report = playtest.json()
    assert report["fair"] is False
    assert report["normal"]["spawn"] == "spawn_a" and report["swapped"]["spawn"] == "spawn_b"
    assert {"cell_m", "cols", "rows", "counts"} == set(report["kill_zones"])
    assert report["batches"] and set(report["batches"][0]) == {"seed", "rounds"}


def versions(client: TestClient, run_id: str) -> list[int]:
    return [v["version"] for v in client.get(f"/runs/{run_id}").json()["versions"]]


def test_results_say_which_layout_version_they_are_of(client: TestClient) -> None:
    run_id, run = start(client)
    assert versions(client, run_id) == [1]
    assert client.get(f"/runs/{run_id}/check").json()["layout_version"] == 1
    assert client.get(f"/runs/{run_id}/playtest").json()["layout_version"] == 1

    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": "move_spawn_b"}
    assert client.post(f"/runs/{run_id}/answer", json=body).status_code == 202
    settle(client, run_id)
    assert versions(client, run_id) == [1, 2]
    assert client.get(f"/runs/{run_id}/check").json()["layout_version"] == 2
    assert client.get(f"/runs/{run_id}/playtest").json()["layout_version"] == 2


def test_the_old_results_are_marked_old_while_the_fix_is_rechecked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, run = start(client)
    checking, release = threading.Event(), threading.Event()
    stub = stubs.check_layout

    def slow_check(layout: dict) -> dict:
        checking.set()
        assert release.wait(timeout=10)
        return stub(layout)

    monkeypatch.setattr("app.agent.stubs.check_layout", slow_check)
    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": "move_spawn_b"}
    assert client.post(f"/runs/{run_id}/answer", json=body).status_code == 202
    assert checking.wait(timeout=10)
    try:
        assert versions(client, run_id) == [1, 2]  # the run has the fixed layout already
        assert client.get(f"/runs/{run_id}/check").json()["layout_version"] == 1
        assert client.get(f"/runs/{run_id}/playtest").json()["layout_version"] == 1
    finally:
        release.set()
    settle(client, run_id)
    assert client.get(f"/runs/{run_id}/check").json()["layout_version"] == 2


def test_the_scene_is_not_there_before_the_scene_stage(client: TestClient) -> None:
    run_id, _ = start(client)
    for path in ("scene", "scene/industrial.glb", "scene/industrial.png"):
        assert_error(client.get(f"/runs/{run_id}/{path}"), 404, "not_ready")


def test_results_of_a_run_that_has_not_started_are_404(client: TestClient) -> None:
    run_id, _graph_input = client.app.state.runner.create(layout=sample_layout())
    for path in ("check", "playtest", "scene", "scene/industrial.glb", "scene/industrial.png"):
        assert_error(client.get(f"/runs/{run_id}/{path}"), 404, "not_ready")


def test_unknown_run_is_a_404_for_every_result(client: TestClient) -> None:
    for path in ("check", "playtest", "scene", "scene/industrial.glb", "scene/industrial.png"):
        assert_error(client.get(f"/runs/nope/{path}"), 404, "run_not_found")


def test_scene_files_are_served_with_their_content_types(client: TestClient) -> None:
    run_id, run = start(client)
    assert finish(client, run_id, run)["status"] == "done"

    scene = client.get(f"/runs/{run_id}/scene")
    assert scene.status_code == 200
    base = f"/runs/{run_id}/scene"
    note = scene.json()["note"]  # the stub map never meets the goal
    assert note.startswith("No more rounds: rule 3 still fails")
    assert scene.json() == {
        "layout_version": 1,  # every answer was "skip"
        "theme": "industrial",
        "note": note,
        "dressing": None,  # dressing is off by default
        "themes": [
            {
                "name": name,
                "glb": f"{base}/{name}.glb",
                "preview": f"{base}/{name}.png",
                "sky": sky,
            }
            for name, sky in ((n, sky_hex(THEMES[n].sky)) for n in ("industrial", "desert"))
        ],
    }
    for built in scene.json()["themes"]:
        glb = client.get(built["glb"])
        assert glb.status_code == 200
        assert glb.headers["content-type"] == "model/gltf-binary"
        assert glb.content == b"glTF placeholder"
        preview = client.get(built["preview"])
        assert preview.headers["content-type"] == "image/png"
        assert preview.content == b"png placeholder"
    assert client.get(f"/runs/{run_id}/check").json()["rules"]  # the earlier results stay


def test_a_theme_in_the_layout_is_reported(client: TestClient) -> None:
    layout = {**sample_layout(), "theme": "desert"}
    run_id = client.post("/runs", json={"layout": layout}).json()["id"]
    finish(client, run_id, settle(client, run_id))
    scene = client.get(f"/runs/{run_id}/scene").json()
    assert scene["theme"] == "desert"
    assert [t["name"] for t in scene["themes"]] == ["desert", "industrial"]


def test_a_missing_file_is_a_404_not_a_500(client: TestClient, settings: Settings) -> None:
    run_id, run = start(client)
    finish(client, run_id, run)
    (settings.run_files_dir / run_id / "scene-v1" / "scene-industrial.glb").unlink()
    assert_error(client.get(f"/runs/{run_id}/scene/industrial.glb"), 404, "not_ready")
    assert client.get(f"/runs/{run_id}/scene/industrial.png").status_code == 200
    assert client.get(f"/runs/{run_id}/scene/desert.glb").status_code == 200


def test_an_unknown_theme_is_a_404(client: TestClient) -> None:
    run_id, run = start(client)
    finish(client, run_id, run)
    for theme in ("lava", "..", "industrial.glb", "%2e%2e"):
        for ext in ("glb", "png"):
            assert_error(client.get(f"/runs/{run_id}/scene/{theme}.{ext}"), 404, "not_found")


def test_a_request_cannot_name_another_file(client: TestClient, settings: Settings) -> None:
    run_id, run = start(client)
    finish(client, run_id, run)
    secret = settings.run_files_dir / run_id / "secret.txt"
    secret.write_text("private")
    for path in (
        "secret.txt",
        "scene/../secret.txt",
        "../secret.txt",
        "%2e%2e/secret.txt",
        "scene.glb/../../secret.txt",
        "scene/..%2fsecret.txt",
        "scene/industrial.glb/../../secret.txt",
    ):
        response = client.get(f"/runs/{run_id}/{path}")
        assert response.status_code == 404
        assert b"private" not in response.content
    for odd_id in ("..", "%2e%2e", "..%2f..%2fx"):
        assert client.get(f"/runs/{odd_id}/scene/industrial.glb").status_code == 404


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_real_stage_results_are_served_unchanged(client: TestClient) -> None:
    run_id, run = start(client)
    finish(client, run_id, run)
    state = asyncio.run(client.app.state.runner.state(run_id))
    for name in ("check", "playtest"):
        served = client.get(f"/runs/{run_id}/{name}").json()
        assert served == json.loads(json.dumps(state[name])), f"{name} lost or gained fields"


def test_a_sky_colour_is_shown_the_way_a_browser_shows_linear_rgb() -> None:
    assert sky_hex((0.0, 0.0, 0.0)) == "#000000"
    assert sky_hex((1.0, 1.0, 1.0)) == "#ffffff"
    assert sky_hex((0.214, 0.214, 0.214)) == "#7f7f7f"  # linear 0.214 is mid grey
    assert sky_hex((2.0, -1.0, 0.001)) == "#ff0003"  # out of range is clamped


def as_json(value: object) -> object:
    return json.loads(json.dumps(value))  # points are tuples in code, lists on the wire


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
@pytest.mark.parametrize("name", ["digital-sketch", "paper-sketch"])
def test_post_check_matches_the_run_check_and_saves_nothing(
    client: TestClient, settings: Settings, name: str
) -> None:
    layout = json.loads((FIXTURES / f"{name}.layout.json").read_text())
    posted = client.post("/check", json={"layout": layout})
    assert posted.status_code == 200, posted.text
    with sqlite3.connect(settings.runs_dir / "runs.sqlite") as db:
        assert db.execute("SELECT count(*) FROM runs").fetchone() == (0,)
    assert not (settings.data_dir / "uploads").exists()

    run_id = client.post("/runs", json={"layout": layout}).json()["id"]
    settle(client, run_id)
    saved = client.get(f"/runs/{run_id}/check").json()
    assert posted.json() == {k: v for k, v in saved.items() if k != "layout_version"}
    assert posted.json() == as_json(check_stage.check_layout(layout))
    assert len(posted.json()["rules"]) > 3  # the real rules ran, not the stub's few


@pytest.mark.real_stages
def test_post_check_checks_the_layout_it_is_sent(client: TestClient) -> None:
    digital = json.loads((FIXTURES / "digital-sketch.layout.json").read_text())
    paper = json.loads((FIXTURES / "paper-sketch.layout.json").read_text())
    one = client.post("/check", json={"layout": digital}).json()
    other = client.post("/check", json={"layout": paper}).json()
    assert one != other
    assert one == as_json(check_stage.check_layout(digital))


def test_post_check_refuses_what_a_run_would_refuse(client: TestClient) -> None:
    layout = sample_layout()
    assert_error(client.post("/check", json={}), 422, "validation_error")
    bad = {**layout, "size_m": [-1, 5]}
    assert_error(client.post("/check", json={"layout": bad}), 422, "validation_error")
    assert_error(client.post("/check", json={"layout": layout, "x": 1}), 422, "validation_error")
    huge = {**layout, "size_m": [1500.0, 1500.0]}
    assert_error(client.post("/check", json={"layout": huge}), 422, "validation_error")
    assert_error(client.post("/runs", json={"layout": huge}), 422, "validation_error")
    assert_error(client.post("/check"), 415, "unsupported_media_type")
    big = b'{"layout": "' + b"a" * (1024 * 1024) + b'"}'
    headers = {"content-type": "application/json"}
    assert_error(client.post("/check", content=big, headers=headers), 413, "too_large")
