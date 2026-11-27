## What and why

<!-- One short paragraph: what changes for the user, and why. -->

Closes #

## How to review

<!-- A guide for the reviewer. Keep it honest: point at the risky parts. -->

**Read in this order:**
1. 

**Look hard at:**
- 

**Safe to skim** (mechanical, renames, generated, moved code):
- 

## Screenshots

<!-- Every UI, scene or map change gets before/after images. Upload with:
       scripts/pr-image.sh <pr-number> <image> [<image> ...]
     It pushes them to the `pr-assets` branch and prints the Markdown to paste here.
     Look at every image before uploading: no keys, no personal data, no photo with metadata. -->

## Risk

<!-- Tick what this PR touches and say how it's handled. Delete the lines that don't apply. -->

- [ ] Changes prompts, schemas or the action set the agent may use (evals re-run)
- [ ] Changes what the agent may change on the user's map, or the approval flow
- [ ] Touches keys, uploads or photo handling (nothing secret or personal reaches logs, commits or the model)
- [ ] Changes model calls or their cost (numbers below)
- [ ] Adds a dependency
- [ ] None of the above

## Tested

- [ ] `scripts/test.sh && (cd backend && uv run ruff check && uv run ruff format --check)`
- [ ] `npm run lint && npm run typecheck && npm test && npm run build` (in `frontend/`)
- [ ] By hand: <!-- what you did and what happened -->
- [ ] Evals: <!-- a reader, rules, map-area or bots fix adds its row to `docs/evals/changes.md` (main before → after); other PRs: suite, numbers, model cost, or "not needed" -->

## Before merging

- [ ] Follow-ups are filed as issues (not left only in docs)
- [ ] README / docs updated where behaviour changed; a design decision is in `docs/decisions/` or `docs/design.md`
- [ ] No API keys, `.env` files, raw photos or personal data committed or shown in screenshots
