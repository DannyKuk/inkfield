#!/usr/bin/env bash
# The backend suite: every test in parallel, then the wall-clock (`serial`) tests alone.
# Arguments go to both runs, e.g. scripts/test.sh tests/test_health.py or scripts/test.sh -x.
set -euo pipefail

# One run at a time on this machine, across every checkout and worktree: a second run's parallel
# pass would load the cores under the first one's timing tests. The script runs itself again
# under the lock (lockf on macOS, flock on Linux); the kernel drops it when the run ends.
lock="${XDG_CACHE_HOME:-$HOME/.cache}/map-prototyper/tests.lock"
if [[ -z ${MAP_PROTOTYPER_TESTS_LOCKED:-} ]]; then
  mkdir -p "$(dirname "$lock")"
  export MAP_PROTOTYPER_TESTS_LOCKED=1
  if command -v lockf >/dev/null; then
    lockf -s -k -t 0 "$lock" true || echo "Another test run holds $lock; waiting for it." >&2
    exec lockf -s -k "$lock" "$0" "$@"
  elif command -v flock >/dev/null; then
    flock -n "$lock" true || echo "Another test run holds $lock; waiting for it." >&2
    exec flock "$lock" "$0" "$@"
  fi
fi

cd "$(dirname "$0")/../backend"

# pytest keeps only the last -m and -n, so the caller's `-m expr` is combined with ours and a
# caller's -n only sizes the parallel pass: the serial pass always runs in one process.
args=() expr="" procs=auto
while [[ $# -gt 0 ]]; do
  case $1 in
    -m) if [[ $# -gt 1 ]]; then expr=$2; shift 2; else args+=("$1"); shift; fi ;;
    -n | --numprocesses) if [[ $# -gt 1 ]]; then procs=$2; shift 2; else args+=("$1"); shift; fi ;;
    -n?*) procs=${1#-n}; shift ;;
    --numprocesses=*) procs=${1#--numprocesses=}; shift ;;
    *) args+=("$1"); shift ;;
  esac
done
# The recorded whole fix runs take minutes: left out unless the caller's -m or a file named on
# the command line asks for them (scripts/recorded-runs.sh runs them before a push that touches
# what they depend on).
asked=""
for arg in ${args[@]+"${args[@]}"}; do
  file=${arg%%::*}
  if [[ -f $file ]] && grep -q "mark.recorded_runs" "$file"; then asked=1; fi
done
[[ -n $asked || $expr == *recorded_runs* ]] || expr="${expr:+($expr) and }not recorded_runs"
mark() { if [[ -n $expr ]]; then echo "($expr) and $1"; else echo "$1"; fi; }

# Exit code 5 means a pass selected no tests (e.g. a file with no serial tests): fine, unless
# both passes selected nothing.
code_parallel=0 code_serial=0
uv run pytest -q -n "$procs" -m "$(mark 'not serial')" ${args[@]+"${args[@]}"} || code_parallel=$?
uv run pytest -q -p no:xdist -m "$(mark serial)" ${args[@]+"${args[@]}"} || code_serial=$?
for code in "$code_parallel" "$code_serial"; do
  if [[ $code -ne 0 && $code -ne 5 ]]; then exit "$code"; fi
done
if [[ $code_parallel -eq 5 && $code_serial -eq 5 ]]; then exit 5; fi
exit 0
