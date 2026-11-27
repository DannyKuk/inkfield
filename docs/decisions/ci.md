# CI: paused, checks run locally

**Decided 2026-11-25.** The repo is private, so GitHub Actions minutes are metered and limited. CI is switched off until just before the hand-in; the same checks run on the developer's machine instead.

- **Off:** `gh workflow disable CI`. The job definitions stay in `.github/workflows/ci.yml` (secrets, backend, frontend), ready to switch back on.
- **Instead:** `.githooks/pre-push` runs `scripts/check.sh` before every push: the gitleaks scan over the whole history always, the backend checks (ruff, pytest) when the push touches `backend/`, the frontend checks (lint, typecheck, vitest, build) when it touches `frontend/`. Run everything by hand with `scripts/check.sh`.
- **Still on:** `.githooks/pre-commit` (gitleaks on staged changes, file checks, ruff and lint/typecheck).
- **Scan exception (2026-11-27):** gitleaks' generic key rule took 4 of 80 recorded request hashes (the `"key": "<16 hex>"` line of a file under `backend/tests/fixtures/recorded/`) for keys. `.gitleaks.toml` allows exactly that line there, for that rule only; every other rule and line of the recordings is still scanned (checked with a planted token). The old `[allowlist]` became `[[allowlists]]`, as gitleaks 8.30 doesn't allow both.
- **Trade-off:** checks run on one machine (macOS, Node 26, Python 3.14), not a clean Linux runner, and only if the hooks are enabled (`git config core.hooksPath .githooks`). PRs show no green check until CI is back.
- **Back on:** #88, in the last days before the hand-in (#31): `gh workflow enable CI` and one green run on `main`.

## Backend tests run in parallel

**Decided 2026-11-26.** `scripts/test.sh` (called by `scripts/check.sh` and so the pre-push hook; `ci.yml` runs the same two commands) runs `pytest -n auto -m "not serial"` (pytest-xdist, all cores), then `pytest -m serial` alone. It takes a machine-wide lock (`~/.cache/map-prototyper/tests.lock`), so only one run goes at a time across all checkouts and worktrees and a second run waits. Tests that assert wall-clock time (bots under 10 s, scene under 5 s, rule and reader speed checks, Blender kill timing) carry `@pytest.mark.serial`: parallel load would make them flaky, so they are skipped under `-n` and run in the second, single-process pass. Plain `uv run pytest` still runs everything in one process. The bots' process pool shrinks to `cores / xdist workers` under `-n` (`tests/conftest.py`), so the pools don't oversubscribe the CPU. Full backend suite on a 14-core Mac with Blender: about 89 s before, about 39 s after (25 s parallel, 12 s serial).
