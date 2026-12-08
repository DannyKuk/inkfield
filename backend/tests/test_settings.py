import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import main
from app.settings import Settings, get_settings

FAKE_OPENROUTER = "sk-test-FAKE-openrouter-0123"
FAKE_ANTHROPIC = "sk-test-FAKE-anthropic-4567"
ENV_NAMES = [
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "MODEL",
    "DECISION_MODEL",
    "LLM_PROVIDER",
    "LMSTUDIO_BASE_URL",
    "MODEL_MODE",
    "RUN_BUDGET_USD",
    "FIX_ROUNDS",
    "FIX_RANDOM_SEED",
    "FIX_MEMORY",
    "SCENE_DRESSING",
    "USAGE_DASHBOARD",
    "BLENDER_PATH",
    "APP_ENV",
    "LANGSMITH_TRACING",
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
    "LANGSMITH_ENDPOINT",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # No test may read a real .env: get_settings() builds Settings with this model_config.
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    # DATA_DIR is a commented key in .env.example, so it is not in ENV_NAMES but must be cleared.
    for name in [*ENV_NAMES, "DATA_DIR"]:
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def fake_settings() -> Settings:
    return Settings(
        _env_file=None,
        openrouter_api_key=FAKE_OPENROUTER,
        anthropic_api_key=FAKE_ANTHROPIC,
    )


def test_defaults_without_env() -> None:
    s = Settings(_env_file=None)
    assert s.model == "openai/gpt-6-luna"
    assert s.decision_model == "typesafe/jev-1.14"
    assert s.llm_provider == "openrouter"
    assert s.lmstudio_base_url == "http://localhost:1234/v1"
    assert s.blender_path is None
    assert s.app_env == "development"
    assert s.openrouter_api_key is None
    assert s.anthropic_api_key is None


def test_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OPENROUTER)
    monkeypatch.setenv("LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("APP_ENV", "test")
    s = Settings(_env_file=None)
    assert s.openrouter_api_key is not None
    assert s.openrouter_api_key.get_secret_value() == FAKE_OPENROUTER
    assert s.llm_provider == "lmstudio"
    assert s.app_env == "test"


def test_empty_values_use_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """`.env.example` ships `KEY=` lines; they must mean "not set"."""
    for name in ("OPENROUTER_API_KEY", "BLENDER_PATH", "MODEL"):
        monkeypatch.setenv(name, "")
    s = Settings(_env_file=None)
    assert s.openrouter_api_key is None
    assert s.blender_path is None
    assert s.model == "openai/gpt-6-luna"


def test_env_example_matches_settings() -> None:
    import re

    from app.settings import ENV_FILE

    root = ENV_FILE.parent
    lines = (root / ".env.example").read_text().splitlines()
    live = {line.split("=")[0] for line in lines if re.match(r"[A-Z][A-Z0-9_]*=", line)}
    assert live == {"OPENROUTER_API_KEY"}  # the one required key; the rest is commented out
    shown = {}  # name -> value of each `# KEY=value` line, without its trailing `# note`
    for line in lines:
        if m := re.match(r"#\s*([A-Z][A-Z0-9_]*)=(.*?)\s*(#.*)?$", line):
            shown[m[1]] = m[2]
    fields = {name.upper(): field for name, field in Settings.model_fields.items()}
    compose = (root / "docker-compose.yml").read_text()
    for name, value in shown.items():
        if name.startswith("DOCKER_"):  # the compose file's own default for the variable
            assert re.search(rf"\$\{{{name}:-{re.escape(value)}\}}", compose), name
            continue
        field = fields[name]  # a name Settings does not have fails here
        if value == "":
            assert field.default is None or field.default_factory is not None, name
        elif field.default is False or field.default is True:
            assert field.default == (value == "true"), name
        elif isinstance(field.default, float):
            assert field.default == float(value), name
        else:
            assert str(field.default) == value, name
    s = Settings(_env_file=root / ".env.example")
    assert s == Settings(_env_file=None)


def test_setup_doc_lists_every_setting() -> None:
    from app.settings import ENV_FILE

    doc = (ENV_FILE.parent / "docs" / "setup.md").read_text()
    for name in Settings.model_fields:
        assert f"| `{name.upper()}` |" in doc, name


def test_keys_never_in_repr_str_dump_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    s = fake_settings()
    secrets = (FAKE_OPENROUTER, FAKE_ANTHROPIC)
    with caplog.at_level(logging.DEBUG):
        logging.getLogger("test").info("settings: %s %r %s", s, s, s.model_dump())
        logging.getLogger("test").info("keys: %s", s.openrouter_api_key)
    texts = [
        repr(s),
        str(s),
        str(s.model_dump()),
        s.model_dump_json(),
        repr(s.openrouter_api_key),
        caplog.text,
    ]
    for text in texts:
        for secret in secrets:
            assert secret not in text


def test_keys_never_in_api_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OPENROUTER)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC)
    client = TestClient(main.app)
    for path in ("/health", "/openapi.json"):
        body = client.get(path).text
        assert FAKE_OPENROUTER not in body
        assert FAKE_ANTHROPIC not in body


def test_returning_settings_from_a_route_masks_keys() -> None:
    """Even a route that returns the whole settings object (by model or by dict) masks keys."""
    app = FastAPI()
    app.dependency_overrides[get_settings] = fake_settings

    @app.get("/as-model")
    def as_model(s: Annotated[Settings, Depends(get_settings)]) -> Settings:
        return s

    @app.get("/as-dict")
    def as_dict(s: Annotated[Settings, Depends(get_settings)]) -> dict[str, Any]:
        return s.model_dump()

    client = TestClient(app)
    for path in ("/as-model", "/as-dict"):
        response = client.get(path)
        assert response.status_code == 200
        assert FAKE_OPENROUTER not in response.text
        assert FAKE_ANTHROPIC not in response.text
        assert response.json()["openrouter_api_key"] == "**********"


def test_data_dir_defaults_outside_the_repo() -> None:
    from app.settings import REPO_ROOT

    s = Settings(_env_file=None)
    assert s.data_dir.is_absolute()
    assert not s.data_dir.is_relative_to(REPO_ROOT)


def test_data_dir_is_read_from_environment_and_must_be_outside_the_repo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from pydantic import ValidationError

    from app.settings import REPO_ROOT

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert Settings(_env_file=None).data_dir == tmp_path.resolve()
    monkeypatch.setenv("DATA_DIR", str(REPO_ROOT / "data"))
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_data_dir_check_uses_file_identity_not_path_spelling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On a case-insensitive disk (macOS) an upper-cased repo path is still the repo."""
    from pydantic import ValidationError

    from app.settings import REPO_ROOT

    shouting = Path(str(REPO_ROOT).upper())
    if not shouting.exists() or not shouting.samefile(REPO_ROOT):
        pytest.skip("case-sensitive file system")
    monkeypatch.setenv("DATA_DIR", str(shouting / "data"))
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_data_dir_check_follows_a_symlink_into_the_repo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from pydantic import ValidationError

    from app.settings import REPO_ROOT

    link = tmp_path / "link"
    link.symlink_to(REPO_ROOT, target_is_directory=True)
    monkeypatch.setenv("DATA_DIR", str(link / "data"))
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("relative", [False, True], ids=["absolute pointer", "relative pointer"])
def test_data_dir_inside_the_main_checkout_is_refused_from_a_worktree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, relative: bool
) -> None:
    """In a git worktree the main checkout is a repo too; its `.git` file points back to it."""
    from pydantic import ValidationError

    from app import settings as settings_module

    main = tmp_path / "main"
    gitdir = main / ".git" / "worktrees" / "wt"
    gitdir.mkdir(parents=True)
    (gitdir / "commondir").write_text("../..\n")
    worktree = tmp_path / "wt"
    worktree.mkdir()
    pointer = os.path.relpath(gitdir, worktree) if relative else gitdir
    (worktree / ".git").write_text(f"gitdir: {pointer}\n")
    monkeypatch.chdir(tmp_path.parent)  # a relative pointer must not depend on the current dir
    monkeypatch.setattr(settings_module, "REPO_ROOT", worktree)

    assert settings_module.repo_roots() == [worktree, (main / ".git").resolve().parent]
    for inside in (main / "data", main, worktree / "data"):
        monkeypatch.setenv("DATA_DIR", str(inside))
        with pytest.raises(ValidationError):
            Settings(_env_file=None)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "elsewhere"))
    assert Settings(_env_file=None).data_dir == (tmp_path / "elsewhere").resolve()
