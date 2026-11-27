#!/usr/bin/env bash
# The recorded whole fix runs (slow: real bots on Luna's recorded answers) are left out of the
# default test run. This runs them when the branch, against origin/main, changes something their
# replay keys or results are built from. Prints one line saying whether they ran and why.
#   scripts/recorded-runs.sh          decide from the branch's diff, run if needed
#   scripts/recorded-runs.sh --dry    decide from the paths on stdin, run nothing
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# The prompt, the map text, the rules, the bots, the round and its config, the model client, the
# scene the graph tests reach, the pinned Python and packages (they can move seeded bot numbers),
# and the runs' own tests, fixtures and recordings.
NEEDS='^(prompts/|config/|backend/app/(fixes|rules|bots|agent|llm|scene)/|backend/app/(layout|prompts|settings)\.py$|backend/(pyproject\.toml|uv\.lock|\.python-version)$|backend/tests/(fix_runs|test_fix_runs_recorded|replay|conftest|test_pipeline)\.py$|backend/tests/fixtures/(recorded/|planted-|paper-sketch\.layout\.json$)|scripts/(test|recorded-runs)\.sh$)'

if [[ ${1:-} == --dry ]]; then
  changed=$(cat)
elif ! changed=$(git diff --name-only origin/main...HEAD 2>/dev/null); then
  echo "recorded runs: running (no origin/main to compare with)"
  exec scripts/test.sh -m recorded_runs
fi

hits=$(grep -E "$NEEDS" <<<"$changed" || true)
if [[ -z $hits ]]; then
  echo "recorded runs: skipped (nothing they depend on changed against origin/main)"
  exit 0
fi
count=$(wc -l <<<"$hits" | tr -d ' ')
why="$(head -1 <<<"$hits") and $((count - 1)) more they depend on changed"
[[ $count -eq 1 ]] && why="$hits changed"
if [[ ${1:-} == --dry ]]; then
  echo "recorded runs: would run ($why)"
else
  echo "recorded runs: running ($why)"
  scripts/test.sh -m recorded_runs
fi
