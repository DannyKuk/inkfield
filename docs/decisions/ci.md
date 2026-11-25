# CI: paused, checks run locally

**Decided 2026-11-25.** The repo is private, so GitHub Actions minutes are metered and limited. CI is switched off until just before the hand-in; the same checks run on the developer's machine instead.

- **Off:** `gh workflow disable CI`. The job definitions stay in `.github/workflows/ci.yml` (secrets, backend, frontend), ready to switch back on.
- **Instead:** `.githooks/pre-push` runs `scripts/check.sh` before every push: the gitleaks scan over the whole history always, the backend checks (ruff, pytest) when the push touches `backend/`, the frontend checks (lint, typecheck, vitest, build) when it touches `frontend/`. Run everything by hand with `scripts/check.sh`.
- **Still on:** `.githooks/pre-commit` (gitleaks on staged changes, file checks, ruff and lint/typecheck).
- **Trade-off:** checks run on one machine (macOS, Node 26, Python 3.14), not a clean Linux runner, and only if the hooks are enabled (`git config core.hooksPath .githooks`). PRs show no green check until CI is back.
- **Back on:** #88, in the last days before the hand-in (#31): `gh workflow enable CI` and one green run on `main`.
