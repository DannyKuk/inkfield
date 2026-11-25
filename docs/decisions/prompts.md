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
- Code: `backend/app/prompts.py`; files: `prompts/<name>.md`. The name must match `[a-z][a-z0-9_]*` (checked before the file is read, so no path traversal) and equal the `name` in the front matter.
- Front matter: `name`, `version`, `model` (the model it was tuned for), all non-empty strings. Quote the version (`version: "1.10"`): YAML would turn an unquoted `1.10` into the number 1.1.
- A placeholder is a lowercase identifier in single braces, `{map}`. JSON-like braces (`{"k": 1}`) are left alone. `\{` writes a literal `{`. A token that only has word characters, spaces or hyphens but is not a valid placeholder (`{mapName}`, `{ map }`, `{map-name}`) raises when the prompt is loaded. A missing value raises, and so does a value with no placeholder (catches typos).
- `Prompt.content_hash` (name, version, model and text) is the key for recorded answers.
- The enforcing test (`tests/test_prompts.py`) parses `backend/app/**/*.py`. A string expression is flagged when it has more than 25 words, or 4+ lines with more than 10 words; an f-string, a `+` concatenation and a `"\n".join([...])` of literals each count as one string. Skipped: docstrings, arguments of calls named `*Error`, `*Exception`, `*Warning` and `Field`, and any string with a `# not-a-prompt` comment on one of its lines (say why).
