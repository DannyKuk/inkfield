# Models: a cheap LLM, a decision model, and code for everything checkable

**Decision (2026-11-25):** GPT-6 Luna (`openai/gpt-6-luna`, OpenRouter) is the LLM; Jev (`typesafe/jev-1.14`, OpenRouter Decisions API) is the decision model; code does every step that can be computed. No auto-routers.

**Why**
- Budget: the user can't spend tens of dollars. Luna costs ~$0.10/$0.50 per million tokens (Opus 5.5: $4/$20). A full run is about 1–2 cents.
- Luna is good enough *with feedback*: it fixed both planted-imbalance maps (A 38.5% → 47.3%, 17.4% → 51.9%) and the user's paper map (spawns no longer see each other, kills near X 0% → 24.8%, A 49.2%, no walls touched), each time after seeing the bots' numbers for its earlier proposals. Random fixes did clearly worse. ([spike](../spikes/README.md#4-gpt-6-luna-as-the-designer))
- Jev answers typed questions (yes/no, choice, scale, image box) with probabilities in ~0.3 s for fractions of a cent. Measured: letters on the sketch 26/28 (both errors confident, so a count check backs it up), solid block vs room 8/8, ranking fixes by their effect **Spearman −0.53** (fails). So Jev does perception and gating, never spatial cause and effect. ([spike](../spikes/README.md#5-jev-as-the-decision-model))
- `typesafe/jev-router` passed a test request to Claude Sonnet 5.5 at ~10× Luna's cost: not used.

**Consequences**
- Providers are config: OpenRouter (default), Anthropic API, `claude -p` (local development only, the user's own subscription; never in the app or the showcase), LM Studio.
- Every model call can be recorded and replayed; tests, CI and the showcase never call a model.
- Jev images must be larger than 256 px (512×512 works). The Decisions API is alpha, so it sits behind one small adapter.

**LLM factory (#40):** `backend/app/llm/factory.py`, `make_llm()` reads `LLM_PROVIDER`; `structured()` and `bind_tools()` apply the spike #3 settings (strict json_schema, strict tools, `use_responses_api=False`, `max_retries=0`). `claude-cli` is our own small chat model over `claude -p --json-schema` (text and structured output only, no tools) and is refused when `APP_ENV=production`. openrouter, anthropic and lmstudio use `MODEL` as the model id (with `anthropic`, set `MODEL` to a Claude id); claude-cli ignores it and uses the CLI's default unless `make_llm(model=...)` is given. It runs with no tools, no saved session, the system message via `--system-prompt`, and `ANTHROPIC_API_KEY` stripped from the child env (so it bills the subscription); it also refuses `APP_ENV=production` where the subprocess starts. `--strict-mcp-config` with no MCP config keeps `claude -p` from loading the developer's MCP servers. `make_llm(model=...)` wins over `MODEL` on every provider (the Anthropic defaults pass `model`, not its alias `model_name`, which would have beaten the override).
