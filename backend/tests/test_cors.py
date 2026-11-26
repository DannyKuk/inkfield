from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings

ALLOWED = "http://localhost:3000"


def client(tmp_path: Path, origins: str = ALLOWED) -> TestClient:
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", cors_origins=origins)
    return TestClient(create_app(settings))


def test_allowed_origin_gets_the_header(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        response = c.get("/health", headers={"Origin": ALLOWED})
    assert response.headers["access-control-allow-origin"] == ALLOWED
    assert (
        "Content-Length" in response.headers["access-control-expose-headers"]
    )  # download progress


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


def test_origins_are_split_on_commas_and_trimmed(tmp_path: Path) -> None:
    second = "http://localhost:3102"
    with client(tmp_path, f"{ALLOWED} , {second}") as c:
        response = c.get("/health", headers={"Origin": second})
    assert response.headers["access-control-allow-origin"] == second


def test_default_allows_both_local_spellings() -> None:
    settings = Settings(_env_file=None)
    assert settings.cors_origin_list == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_unhandled_error_still_carries_the_header(tmp_path: Path) -> None:
    app = create_app(Settings(_env_file=None, data_dir=tmp_path / "data", cors_origins=ALLOWED))

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as c:
        response = c.get("/boom", headers={"Origin": ALLOWED})
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == ALLOWED
    assert response.json()["error"]["code"] == "internal_error"
