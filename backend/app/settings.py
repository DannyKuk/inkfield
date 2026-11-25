"""The one settings object. Every module reads configuration from here, never from os.environ.

Keys are SecretStr: they print as '**********' in reprs, logs and model_dump(); the value only
leaves through get_secret_value(), called at the one place that sends the request.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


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


@lru_cache
def get_settings() -> Settings:
    return Settings()
