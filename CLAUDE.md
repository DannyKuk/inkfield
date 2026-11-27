# Map prototyper

AI Engineering capstone, deadline 16 Dec 2026. Sketch a shooter map → 3D → bots playtest → staged fix rounds the user approves → themed scene. Start with [`docs/design.md`](docs/design.md) (short) and [`docs/plan.md`](docs/plan.md); decisions in `docs/decisions/`, spike evidence in `docs/spikes/`.

## How we work

- Pick work from the board's *Ready* column. Independent tickets run in parallel with the parallel-work skill (worktrees, model and effort per ticket); the user's standing request.
- A ticket whose hard part is an undefined rule (geometry, heuristics, words like "same passage", "fair", "inside") goes to the strongest model from the first round, with a table of example cases before any code. If the rule isn't written down, a short ticket defines it first and the user confirms it. After two failed reviews on the same kind of problem, stop and re-scope with the user: several cheap rounds cost more than one strong one.
- A fix to the sketch reader, rules, map area or bots adds its row (main before → after) to `docs/evals/changes.md` in the same PR.
- Design: low-fi first (shadcn/ui defaults, `docs/ui.md`); it has to work before it gets pretty. Branding comes later (#84).
- Docs: short form first (one-page README, review cheat sheet), long docs linked; the reviewer of an earlier project found the docs too long.
- Secret scans and diagnostics print rule, file and line only, never matched text; never read or `cat` `.env`.
- Quick, cheap experiments before building on an assumption; the user wants to know it works.

## GitHub is the source of truth

- Every piece of work is an issue on the [roadmap board](https://github.com/users/DannyKuk/projects/5). No work without an issue; follow-ups become issues, not notes.
- Parent issues (label `epic`) are split into small sub-issues (one concern, 2–4 checkable criteria). Agents work on sub-issues only; move a sub-issue to *Ready* when its "Depends on" issues are merged. Later milestones are split when they start.
- Branch `issue-<n>-<slug>`, one PR per issue, PR body `Closes #<n>`, PR template filled in. Move cards with `scripts/board.sh <n> "<status>" [area] [size]`.
- UI, scene and map changes get before/after screenshots in the PR: `scripts/pr-image.sh <pr> <image.png> ...` (look at every image first).
- Commits use the GitHub noreply identity (set in this clone's git config). Don't change it.
- **No Claude attribution anywhere:** no `Co-Authored-By: Claude …` trailer in commits, no "Generated with Claude Code" line in PRs, issues or comments. Plain messages only.
- A decision made or changed while working goes into `docs/decisions/<topic>.md` or `docs/design.md` in the same PR.

## Secrets and personal data

- Keys live only in `.env` (gitignored). Never print, log, commit or paste a key, also not in issues, PRs or screenshots.
- Enable the hooks once per clone: `git config core.hooksPath .githooks` (gitleaks + file checks on commit; `pre-push` runs `scripts/check.sh`, the full secret scan and tests).
- Photos can carry GPS metadata: uploads are stripped before anything reads them; sample sketches are committed only via `scripts/strip_metadata.py` as `.png`. Never commit `.heic`/`.jpg`.
- Treat the repo as public from day one (it may be made public later): history, issues and `pr-assets` go with it.

## Model budget (the user's money, budget is limited)

- Tests and CI never call a model: they use recorded answers (record/replay mode).
- **Never make a live Luna (LLM) call without asking the user first**, stating what runs and the expected cost; report the actual spend after. Jev calls (`typesafe/jev-1.14`) are fine when they bring a benefit (~$0.0004 each); still report the spend.
- Models: `openai/gpt-6-luna` (LLM), `typesafe/jev-1.14` (decisions). Never use auto-routers (e.g. `typesafe/jev-router`, which routed to Claude Sonnet at ~10× the cost). `claude -p` (the user's subscription) only for local development and comparison evals, never in the app.

## Code conventions

- Layout contract: `docs/design.md` §5 (metres, origin top-left, y down). All modules read and write it.
- **Prompts live in Markdown files** under `prompts/` (one file per prompt, front matter with `name` and `version`), loaded by the prompt loader. No prompt text in Python or TypeScript code; a test enforces it. See `docs/decisions/prompts.md`.
- **Short comments:** comments and docstrings are one line where possible, a few lines at most, and only for a non-obvious why. Module docstrings are one line where possible. No references to docs, spikes or issue/PR numbers in code; the reasoning goes in `docs/decisions/`.
- Code does everything checkable; models only where code can't (see `docs/decisions/models.md`).
- The user's drawing is never changed without their approval.
- **CI is paused** to save Actions minutes (`docs/decisions/ci.md`): checks run locally via the `pre-push` hook and `scripts/check.sh`; never re-enable the workflow before #88. Keep the jobs in `ci.yml` lean anyway: no Blender, no long bot runs.
- Run the backend tests with `scripts/test.sh [pytest args]` (parallel, then the `serial` tests alone; one run at a time per machine, a second run waits).
- Plain English in docs and UI; short form first, details linked.
