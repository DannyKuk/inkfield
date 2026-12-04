#!/usr/bin/env bash
# Like run.sh, for the app's bots: real/play.py shadows the prototype's play.py. real_run.sh <script.py> [args]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here/../../../backend"
f=tests/fixtures
export MAPS="$f/paper-sketch.layout.json $f/digital-sketch.layout.json $f/whiteboard-sketch.layout.json $f/whiteboard-round-3.layout.json $f/arena.layout.json"
script="$1"
shift
PYTHONPATH="$PWD:$here/real:$here" exec uv run python -P "$here/$script" "$@"
