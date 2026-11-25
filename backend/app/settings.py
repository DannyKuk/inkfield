"""The one settings object. Every module reads configuration from here, never from os.environ.

Keys are SecretStr: they print as '**********' in reprs, logs and model_dump(); the value only
leaves through get_secret_value(), called at the one place that sends the request.
"""

import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"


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
    blender_path: Path | None = None  # None: use `blender` from PATH
    app_env: Literal["development", "test", "production"] = "development"
    data_dir: Path = Field(default_factory=default_data_dir)  # uploads etc.; never inside the repo

    @field_validator("data_dir")
    @classmethod
    def _data_dir_outside_repo(cls, value: Path) -> Path:
        resolved = value.expanduser().resolve()
        if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
            raise ValueError("DATA_DIR must be outside the repository")
        return resolved


@lru_cache
def get_settings() -> Settings:
    return Settings()
