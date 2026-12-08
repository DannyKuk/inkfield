import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SECRET_PATTERNS = {".env", ".env.*", "**/*.pem", "**/*.key", "**/secrets/"}


def _compose(name: str = "docker-compose.yml") -> dict:
    return yaml.safe_load((ROOT / name).read_text())


def _stages(dockerfile: str) -> dict[str, tuple[str, str]]:
    """Stage name to (the stage it starts from, its text), in the file's order."""
    found: dict[str, tuple[str, str]] = {}
    for part in re.split(r"^(?=FROM )", (ROOT / dockerfile).read_text(), flags=re.M)[1:]:
        match = re.match(r"FROM (?:--platform=\S+ )?(\S+)(?: AS (\w+))?", part)
        assert match
        found[match[2] or match[1]] = (match[1], part)
    return found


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
    paths = (
        ROOT / ".dockerignore",
        ROOT / "frontend" / ".dockerignore",
        ROOT / "frontend" / "Dockerfile.demo.dockerignore",
    )
    for path in paths:
        lines = {line.strip() for line in path.read_text().splitlines()}
        missing = SECRET_PATTERNS - lines
        assert not missing, f"{path.relative_to(ROOT)} lacks {sorted(missing)}"


def test_the_default_backend_target_is_the_one_with_blender() -> None:
    stages = _stages("backend/Dockerfile")
    assert list(stages)[-1] == "full"  # `docker compose up` builds no target: it gets the last
    assert stages["full"][0] == "blender"


def test_the_demo_is_the_frontend_alone() -> None:
    services = _compose("docker-compose.demo.yml")["services"]
    assert set(services) == {"frontend"}  # the saved paths are static files: no backend runs


def test_demo_compose_publishes_no_port_and_limits_memory() -> None:
    service = _compose("docker-compose.demo.yml")["services"]["frontend"]
    assert "ports" not in service
    assert service["expose"]
    assert "env_file" not in service and "environment" not in service  # no .env, no keys
    assert int(service["mem_limit"].removesuffix("m")) <= 192


def test_demo_frontend_is_built_in_demo_mode_with_the_saved_paths() -> None:
    text = (ROOT / "frontend" / "Dockerfile.demo").read_text()
    assert "NEXT_PUBLIC_DEMO=on" in text
    assert "COPY demo/seed ./public/demo" in text.split("npm run build")[0]  # before the build
    assert "--max-old-space-size=1024" in text  # the build's heap is capped
    assert not re.search(r"^COPY .*\.env", text, flags=re.M)
    ignore = (ROOT / "frontend" / "Dockerfile.demo.dockerignore").read_text().splitlines()
    assert "!demo/seed" in ignore and "demo/seed/spend.json" in ignore


def test_demo_frontend_heap_is_well_under_its_container_limit() -> None:
    limit = int(_compose("docker-compose.demo.yml")["services"]["frontend"]["mem_limit"][:-1])
    text = (ROOT / "frontend" / "Dockerfile.demo").read_text()
    runtime = text.split("\nFROM ")[-1]
    heap = int(re.search(r"max-old-space-size=(\d+)", runtime)[1])
    assert heap <= limit * 0.75  # Node also holds buffers and code outside the heap
    assert 'CMD ["node_modules/.bin/next"' in runtime  # not through npm, which holds 65 MiB


def test_the_local_demo_override_binds_loopback_only() -> None:
    for name, service in _compose("docker-compose.demo.local.yml")["services"].items():
        for port in service["ports"]:
            assert str(port).startswith("127.0.0.1:"), f"{name} publishes {port}"
