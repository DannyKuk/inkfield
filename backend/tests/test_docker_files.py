import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SECRET_PATTERNS = {".env", ".env.*", "**/*.pem", "**/*.key", "**/secrets/"}


def _compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text())


def _default(value: str) -> str:
    match = re.fullmatch(r"\$\{[A-Z_]+:-([^}]*)\}", str(value))
    return match.group(1) if match else str(value)


def test_compose_defaults_to_replay_and_stub_fix_rounds() -> None:
    env = _compose()["services"]["backend"]["environment"]
    assert _default(env["MODEL_MODE"]) == "replay"
    assert _default(env["FIX_ROUNDS"]) == "stub"


def test_compose_ports_are_bound_to_loopback() -> None:
    for name, service in _compose()["services"].items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"{name} publishes {port} on all interfaces"


def test_dockerignore_files_exclude_secrets() -> None:
    for path in (ROOT / ".dockerignore", ROOT / "frontend" / ".dockerignore"):
        lines = {line.strip() for line in path.read_text().splitlines()}
        missing = SECRET_PATTERNS - lines
        assert not missing, f"{path.relative_to(ROOT)} lacks {sorted(missing)}"
