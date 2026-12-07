#!/usr/bin/env bash
# Builds the showcase from the saved-run bundles to plain static files in frontend/out/showcase.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 backend/scripts/make_showcase_bundle.py
cd frontend
[[ -d node_modules ]] || npm ci
npm run showcase
