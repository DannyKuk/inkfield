from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings

ALLOWED = "http://localhost:3000"


def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(data_dir=tmp_path / "data", cors_origins=ALLOWED)))


def test_allowed_origin_gets_the_header(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        response = c.get("/health", headers={"Origin": ALLOWED})
    assert response.headers["access-control-allow-origin"] == ALLOWED


def test_other_origin_gets_no_header(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        response = c.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_preflight_for_json_post(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        response = c.options(
            "/runs",
            headers={
                "Origin": ALLOWED,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED
