#!/usr/bin/env bash
# Run it yourself: prints key names only (never values) of unused keys in .env and of missing required keys.
set -eu
cd "$(dirname "$0")/.."
exec uv run --project backend --quiet python -I scripts/env_check.py "$@"
