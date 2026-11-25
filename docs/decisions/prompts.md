# Prompts live in Markdown files

**Decision (2026-11-25, the user):** every prompt is a Markdown file under `prompts/` (one file per prompt, front matter with `name`, `version` and the model it was tuned for), loaded by one prompt loader. No prompt text in Python or TypeScript code.

**Why**
- Prompts are reviewed, diffed and tuned like documents; a prompt change shows up as its own file change in a PR.
- The evals can name the prompt version they measured.
- Recorded model answers are keyed by the prompt's content hash, so a prompt edit invalidates exactly the recordings it affects.

**Consequences**
- The loader fills placeholders (`{map}`, `{metrics}`, …) and fails loudly on a missing one.
- A test fails when a long string literal that looks like a prompt appears in code.
- Every PR that changes a prompt re-runs the evals that cover it (PR template, "Risk").
