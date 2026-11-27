"""Fix-round numbers: `config/fix_rounds.toml` at the repo root."""

import tomllib
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "fix_rounds.toml"

Config = dict[str, dict[str, Any]]


def load_config(path: Path | None = None) -> Config:
    """Read the fix-round config (the default file unless a path is given)."""
    with (path or DEFAULT_CONFIG_PATH).open("rb") as f:
        return tomllib.load(f)
