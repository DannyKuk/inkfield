"""The one settings object: modules read configuration from here, never from os.environ."""

import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"


def repo_roots() -> list[Path]:
    """This checkout and, when it is a worktree, the main checkout it belongs to.

    Found from the `.git` file's pointer and the worktree's `commondir`, without running the tool.
    """
    roots = [REPO_ROOT]
    git_file = REPO_ROOT / ".git"
    try:
        if git_file.is_file():
            # The pointer may be relative (`git worktree add --relative-paths`): to the .git file.
            gitdir = REPO_ROOT / git_file.read_text().split("gitdir:", 1)[1].strip()
            common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
            roots.append(common.parent)
    except OSError, IndexError:
        pass  # not a worktree, or an unreadable pointer: the checkout itself is still checked
    return roots


def is_inside_repo(path: Path) -> bool:
    """True when `path` is, or is under, a repo checkout (also via other spellings of the path).

    Compares file identity (samefile), not path strings, so letter case or a symlink does not slip.
    """
    roots = [r for r in repo_roots() if r.exists()]
    for candidate in (path, *path.parents):
        if not candidate.exists():
            continue
        if any(candidate.samefile(root) for root in roots):
            return True
    return False


def default_data_dir() -> Path:
    """Per-user app data folder, outside the repo (uploads and other runtime files live here)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "map-prototyper"
    return Path.home() / ".local" / "share" / "map-prototyper"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_ignore_empty=True,  # `KEY=` in .env.example means "not set": use the default
        extra="ignore",
    )

    openrouter_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    model: str = "openai/gpt-6-luna"
    decision_model: str = "typesafe/jev-1.14"
    llm_provider: Literal["openrouter", "anthropic", "claude-cli", "lmstudio"] = "openrouter"
    lmstudio_base_url: str = "http://localhost:1234/v1"
    lmstudio_reasoning_effort: Literal["low", "high", "none"] | None = None  # None: LM Studio's own
    # replay: no call leaves the machine; record_missing: replay what is recorded, send the rest
    model_mode: Literal["live", "record", "replay", "record_missing"] = "live"
    recordings_dir: Path = REPO_ROOT / "backend" / "tests" / "fixtures" / "recorded"
    run_budget_usd: float = Field(default=0.25, gt=0)  # a run makes no new call once it spent this
    # stub: fixture options, no model call or bots; random: drawn changes, real bots, no model
    fix_rounds: Literal["stub", "luna", "random"] = "stub"
    fix_random_seed: int = 0  # random rounds: the base seed of the draws; a retry draws the same
    fix_round_usd: float | None = Field(default=None, gt=0)  # None: the fix round's configured cap
    fix_memory: Literal["on", "off"] = "on"  # approved fixes kept locally; off without the model
    scene_dressing: Literal["off", "luna"] = "off"  # off: the scene has no props, no model call
    usage_dashboard: Literal["on", "off"] = "off"  # on: GET /usage reads the calls table; private
    demo: Literal["on", "off"] = "off"  # on: read-only; no write route answers, no usage report
    blender_path: Path | None = None  # None: use `blender` from PATH
    app_env: Literal["development", "test", "production"] = "development"
    data_dir: Path = Field(default_factory=default_data_dir)  # uploads etc.; never inside the repo

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"  # comma-separated

    langsmith_tracing: bool = False  # true (and a key): runs are traced to LangSmith
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "inkfield"
    langsmith_endpoint: str = "https://eu.api.smith.langchain.com"  # the account is EU-region

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def runs_dir(self) -> Path:
        """Pipeline runs: the runs table and the graph checkpoints (two SQLite files)."""
        return self.data_dir / "runs"

    @property
    def demo_manifest(self) -> Path:
        """The saved runs a demo shows: a list of `{id, title, note}`."""
        return self.data_dir / "demo.json"

    @property
    def fix_memory_dir(self) -> Path:
        """The fix memory's ChromaDB store."""
        return self.data_dir / "fix-memory"

    @property
    def run_files_dir(self) -> Path:
        """Files a run makes (the `.glb` and its preview): one folder per run id."""
        return self.runs_dir / "files"

    @field_validator("data_dir")
    @classmethod
    def _data_dir_outside_repo(cls, value: Path) -> Path:
        resolved = value.expanduser().resolve()
        if is_inside_repo(resolved):
            raise ValueError("DATA_DIR must be outside the repository")
        return resolved


@lru_cache
def get_settings() -> Settings:
    return Settings()
