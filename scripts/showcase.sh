#!/usr/bin/env bash
# Builds the showcase from the saved-run bundles to plain static files in frontend/out/showcase.
set -euo pipefail
cd "$(dirname "$0")/.."

(cd backend && uv run python -m scripts.make_showcase_bundle)
cd frontend
[[ -d node_modules ]] || npm ci
npm run showcase
