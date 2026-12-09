#!/usr/bin/env bash
# Runs locally what CI runs (docs/decisions/ci.md);
# .githooks/pre-push calls this before every push.
#   scripts/check.sh                      all parts
#   scripts/check.sh secrets backend      only these parts (secrets, backend, frontend, landing)
# The secret scan covers the whole history; the pre-push hook sets MAP_PROTOTYPER_SECRETS_SINCE=<commit>
# to scan only the commits after it.
# A part whose folder doesn't exist yet is skipped. Secret findings print rule, file and line only.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
[[ $# -eq 0 ]] && set -- secrets backend frontend landing

secrets() {
  if ! command -v gitleaks >/dev/null; then
    echo "check: gitleaks not installed (brew install gitleaks)" >&2; return 1
  fi
  local report; report=$(mktemp)
  # Whole history, like CI, unless told where to start. --redact=100 and no -v: the match
  # text never reaches the terminal.
  local since=${MAP_PROTOTYPER_SECRETS_SINCE:-} scope=()
  if [[ -n $since ]]; then
    if ! git rev-parse --verify -q "$since^{commit}" >/dev/null; then
      echo "secrets: MAP_PROTOTYPER_SECRETS_SINCE is not a commit here; refusing to scan nothing" >&2
      rm -f "$report"; return 1
    fi
    scope=(--log-opts "$since..HEAD")
  fi
  if gitleaks git --config .gitleaks.toml --no-banner --redact=100 --log-level error \
      --report-format json --report-path "$report" ${scope[@]+"${scope[@]}"} >/dev/null 2>&1; then
    rm -f "$report"; echo "secrets: ok${since:+ (new commits only)}"; return 0
  fi
  echo "secrets: gitleaks found a possible secret:" >&2
  python3 -c 'import json,sys; [print("  %s: %s:%s" % (f["RuleID"], f["File"], f["StartLine"])) for f in json.load(open(sys.argv[1]))]' \
    "$report" >&2 || echo "  (gitleaks failed to run)" >&2
  rm -f "$report"; return 1
}

backend() {
  [[ -f backend/pyproject.toml ]] || { echo "backend: skipped (no backend/ yet)"; return 0; }
  (cd backend && uv sync --locked -q && uv run ruff format --check . && uv run ruff check .)
  if [[ -x scripts/test.sh ]]; then
    scripts/test.sh # parallel, then the serial tests alone; one run at a time per machine
  else
    (cd backend && uv run pytest -q) # a tree that predates scripts/test.sh (pre-push checks old branches)
  fi
  echo "backend: ok"
}

frontend() {
  [[ -f frontend/package.json ]] || { echo "frontend: skipped (no frontend/ yet)"; return 0; }
  (
    cd frontend
    if [[ -f .nvmrc ]]; then
      want=$(tr -dc '0-9' <.nvmrc); have=$(node -p 'process.versions.node.split(".")[0]')
      if [[ $want != "$have" ]]; then
        echo "frontend: needs Node $want, found Node $have (open a new terminal or fix PATH)" >&2; exit 1
      fi
    fi
    # Install only when the lockfile changed since the last install.
    if [[ ! -f node_modules/.package-lock.json || package-lock.json -nt node_modules/.package-lock.json ]]; then
      npm ci --no-audit --no-fund --loglevel=error
    fi
    npm run lint && npm run typecheck && npm test && NEXT_TELEMETRY_DISABLED=1 npm run build
  )
  # The no-prompt-text rule covers frontend code; a frontend-only push skips the backend part.
  if grep -qs test_no_prompt_text_in_frontend backend/tests/test_prompts.py; then
    (cd backend && uv run pytest -q -p no:cacheprovider tests/test_prompts.py::test_no_prompt_text_in_frontend)
  fi
  echo "frontend: ok"
}

landing() {
  [[ -f landing/package.json ]] || { echo "landing: skipped (no landing/ yet)"; return 0; }
  (
    cd landing
    want=$(tr -dc '0-9' <.nvmrc); have=$(node -p 'process.versions.node.split(".")[0]')
    if [[ $want != "$have" ]]; then
      echo "landing: needs Node $want, found Node $have (open a new terminal or fix PATH)" >&2; exit 1
    fi
    if [[ ! -f node_modules/.package-lock.json || package-lock.json -nt node_modules/.package-lock.json ]]; then
      npm ci --no-audit --no-fund --loglevel=error
    fi
    npm run typecheck && npm test && npm run build
  )
  echo "landing: ok"
}

for part in "$@"; do
  case $part in
    secrets | backend | frontend | landing) "$part" ;;
    recorded) echo "recorded: replays run with the backend tests now" ;; # an older pre-push hook still asks for it
    *) echo "check: unknown part '$part' (secrets, backend, frontend, landing)" >&2; exit 2 ;;
  esac
done
