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

**Loader details (#39)**
- Code: `backend/app/prompts.py`; files: `prompts/<name>.md`, front matter `name` (equals the file name), `version`, `model` (the model it was tuned for).
- A placeholder is a lowercase identifier in single braces, `{map}`. Other braces (JSON examples) are left alone. A missing value raises, and so does a value with no placeholder (catches typos).
- `Prompt.content_hash` (name, version, model and text) is the key for recorded answers.
- The enforcing test (`tests/test_prompts.py`) parses `backend/app/**/*.py` and flags string literals (docstrings excluded) of more than 25 words, or 4+ lines with more than 10 words. Exceptions go in its `ALLOWLIST` (file paths), with a reason.
