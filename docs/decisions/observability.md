# Observability: LangSmith tracing

Opt-in traces of a run, to see what went wrong in a fix round or a sketch reading. Code: `backend/app/llm/tracing.py`; the runner (`PipelineRunner.events`) adds its config to the graph, and the Jev client's `decide` and `adecide` are `@traceable`. Our `calls` table stays the record of money spent ([models.md](models.md#cost-tracking)); LangSmith's own cost numbers are not used.

## Turning it on

Off by default. Two settings in `.env` turn it on: `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY=<key>` (a `SecretStr`); `LANGSMITH_PROJECT` (default `inkfield`) and `LANGSMITH_ENDPOINT` (default: the EU endpoint, `https://eu.api.smith.langchain.com`) are optional. Either of the first two missing leaves tracing off.

- **Tests never trace.** `tests/conftest.py` sets `LANGSMITH_TRACING=false` in the environment, which beats `.env`; a test checks the real `Settings()` is off, and the tests use a fake HTTP session where they need a client.
- **Settings decide, not the environment.** The key and switch are read through `Settings` (so from `.env`), not by LangSmith from the process environment. With tracing off the runner also sets the SDK's context to "disabled", so a `LANGCHAIN_TRACING_V2` in the shell cannot send an unscrubbed trace behind our back.
- **First try on a replayed run.** `MODEL_MODE=replay` with tracing on works: the nodes and the recorded Jev call are traced, no live call is made.

## What a trace holds

- **Shape.** Each graph pass is one trace named `Inkfield run`, tagged with the run id and carrying `run_id` and `thread_id` metadata, so LangSmith's Threads view groups all the passes of a run (see the open questions). Inside: every graph node, every Luna call (LangChain) and every Jev call (`Jev decide`, the plain HTTP client wrapped with `@traceable`).
- **Tokens and cost.** Each Luna and Jev call carries `usage_metadata` (input, output, total tokens and `total_cost`) and `cost_usd` in its metadata. Both are the numbers our ledger saves: the Jev client writes them from the ledger's row, and the tracer for Luna computes them from the same answer with the same function (`settled_cost`). A failed call shows its error and the ledger's cost on the Jev side; on the Luna side only the error.

## What leaves the machine

Everything goes through one scrubber on the client (inputs, outputs, metadata, and the error text of every run, Jev's included) and on the error text of LangChain runs.

| Leaves | Stays |
|---|---|
| Node names and states: the layout (metres, no personal data), rule and playtest results, fix cards | Sketch images, crops and every image or `data:` URL: replaced by `[image omitted]` |
| The prompts and answers of Luna and Jev calls (text) | Bytes of any kind: `[N bytes omitted]` |
| Tokens, our cost, time, model names, run ids | API keys: values equal to a configured key, and fields named `authorization`, `api_key` and the like, become `[key]` |
| Error messages | The user's home folder: paths show `~` |
| Library versions and the OS name (the LangChain tracer adds them) | The photo and its metadata (never in a state; the stored path only, with `~`) |

Why prompts and answers leave: seeing them is the point of the tool. Why images do not: the sketch is the user's own drawing and the crops are views of it; a text trace is enough to debug a wrong reading or fix, and an image-free trace stays small. A test runs a replayed run through a fake client and checks no `base64`, key or home path is in what would be sent.

## Decisions

Confirmed by the user (2026-12-04).

1. **Prompts and answers** of the model calls leave the machine, to LangSmith only and only while tracing is on. Sketch images, keys and local paths never do.
2. **Sketch images and crops** are never sent (replaced by a placeholder). A separate, off-by-default switch can come later if a hard bug needs them.
3. **One trace per graph pass** (the start, then each answer), grouped by the run id as tag and `thread_id`, shown together as a Thread in LangSmith. A run pauses for answers and can span restarts, so one open trace per run would break; the user accepted this over a single trace.
4. **Replay mode.** Replayed dev runs are traced when the switch is on (that is how it is first tried); the test suite never traces, because it forces the switch off.
5. **Region and project.** The default endpoint is EU, `https://eu.api.smith.langchain.com` (the account is EU-region), project `inkfield`. Prompts and layouts stay in the project for LangSmith's retention period; delete the project to remove them.
6. **Runtime info.** The LangChain tracer attaches library versions and the OS name to each run; accepted (no personal data).
