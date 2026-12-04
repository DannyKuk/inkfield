#!/usr/bin/env bash
# Runs a spike script from backend/ with both spikes on the path: run.sh <script.py> [args]; MAPS = the five samples.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here/../../../backend"
f=tests/fixtures
export MAPS="$f/paper-sketch.layout.json $f/digital-sketch.layout.json $f/whiteboard-sketch.layout.json $f/whiteboard-round-3.layout.json $f/arena.layout.json"
script="$1"
shift
# shellcheck disable=SC2086
PYTHONPATH="$PWD:$here/../2026-12-flank-mix:$here" exec uv run python "$here/$script" "$@"
