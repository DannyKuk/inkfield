"""Demo mode: every write is refused, the shipped saved runs open, nothing personal is in them."""

import json
import re
import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings

SEED = Path(__file__).resolve().parents[2] / "demo" / "seed"
# Any absolute path of a machine: temp and home folders, drive letters (a bare "X:\" is in images).
HOST_PATH = re.compile(
    rb"/(?:private|var/folders|tmp|Users|home|Volumes)/"
    rb"|(?<![A-Za-z0-9])[A-Za-z]:\\(?:Users|Documents|Windows|Temp|Program)"
)
ORIGIN = "https://demo.example"
READS = {"GET", "HEAD", "OPTIONS"}
KNOWN_WRITES = {
    ("POST", "/runs"),
    ("POST", "/check"),
    ("POST", "/runs/{run_id}/answer"),
    ("POST", "/runs/{run_id}/layout"),
}


def settings(data: Path, **kw) -> Settings:
    return Settings(_env_file=None, data_dir=data, cors_origins=ORIGIN, **kw)


@pytest.fixture
def demo(tmp_path: Path) -> Iterator[TestClient]:
    shutil.copytree(SEED, tmp_path / "data")
    with TestClient(create_app(settings(tmp_path / "data", demo="on"))) as client:
        yield client


def saved_run_ids() -> list[str]:
    return [entry["id"] for entry in json.loads((SEED / "demo.json").read_text())]


def walk(routes) -> Iterator[APIRoute]:
    """Every route, through the routers the app includes (its own `routes` lists them as one)."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from walk(route.original_router.routes)


def write_routes() -> set[tuple[str, str]]:
    """Method and path of every route that is not a read: from the route table and the schema."""
    app = create_app()
    found = {(m, r.path) for r in walk(app.routes) for m in r.methods - READS}
    listed = {
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
        if method.upper() not in READS
    }
    return found | listed


def test_every_write_route_is_refused(demo: TestClient) -> None:
    writes = write_routes()
    assert writes >= KNOWN_WRITES  # an empty walk would pass the loop below
    for method, path in sorted(writes):
        url = path.replace("{run_id}", saved_run_ids()[0])
        response = demo.request(method, url, headers={"Origin": ORIGIN}, json={})
        assert response.status_code == 403, f"{method} {path}"
        assert response.json()["error"]["code"] == "demo_read_only"
        assert response.headers["access-control-allow-origin"] == ORIGIN  # the browser can read it


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_any_write_method_is_refused_on_any_path(demo: TestClient, method: str) -> None:
    for path in ("/runs", "/health", "/runs/nope", "/no/such/route"):
        assert demo.request(method, path).status_code == 403


def test_an_upload_is_refused_before_its_body_is_read(demo: TestClient) -> None:
    big = b"x" * (16 * 1024 * 1024)  # over the 15 MB cap: a 413 would mean the body was read
    response = demo.post("/runs", files={"image": ("big.png", big, "image/png")})
    assert response.status_code == 403
    assert "demo" in response.json()["error"]["message"].lower()


def test_a_browser_preflight_still_passes(demo: TestClient) -> None:
    headers = {"Origin": ORIGIN, "Access-Control-Request-Method": "POST"}
    assert demo.options("/runs", headers=headers).status_code == 200


def test_the_usage_report_is_off_even_when_switched_on(tmp_path: Path) -> None:
    shutil.copytree(SEED, tmp_path / "data")
    with TestClient(create_app(settings(tmp_path / "data", demo="on", usage_dashboard="on"))) as c:
        assert c.get("/usage").status_code == 404


def test_the_saved_runs_are_listed_and_open(demo: TestClient) -> None:
    listed = demo.get("/demo").json()["runs"]
    assert len(listed) >= 2 and all(entry["title"] for entry in listed)
    for entry in listed:
        run = demo.get(f"/runs/{entry['id']}").json()
        assert run["status"] == "done" and run["question"] is None
        scene = demo.get(f"/runs/{entry['id']}/scene").json()
        for theme in scene["themes"]:
            assert demo.get(theme["glb"]).content.startswith(b"glTF")
            assert demo.get(theme["preview"]).content.startswith(b"\x89PNG")
        assert demo.get(f"/runs/{entry['id']}/check").status_code == 200
        assert demo.get(f"/runs/{entry['id']}/playtest").status_code == 200


def test_the_list_is_a_404_without_the_switch(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path / "data"))) as client:
        assert client.get("/demo").status_code == 404
        assert client.post("/check", json={}).status_code != 403  # writes work as before


def test_the_shipped_runs_are_clean() -> None:
    ids = saved_run_ids()
    assert {p.name for p in (SEED / "runs").iterdir() if p.is_file()} == {
        "runs.sqlite",
        "checkpoints.sqlite",
    }  # no write-ahead log next to them
    with sqlite3.connect(SEED / "runs" / "runs.sqlite") as db:
        rows = db.execute("select id, status from runs").fetchall()
    assert sorted(rows) == sorted((i, "done") for i in ids)  # nothing else, no failed run
    for path in (p for p in SEED.rglob("*") if p.is_file()):
        found = HOST_PATH.search(path.read_bytes())
        assert not found, f"{path.relative_to(SEED)} holds a host path at byte {found.start()}"
