# Spike #3: agent runtime (25 Nov 2026)

Decision and pattern: [`../../decisions/agent-runtime.md`](../../decisions/agent-runtime.md). Scripts are PEP 723 (`uv run <script>`), write to `out/` (ignored).

| Script | What |
|---|---|
| `server.py` | Stub graph (playtest → approve interrupt → apply, 2 rounds), SQLite checkpointer, FastAPI + SSE |
| `check_runtime.py` | Runs the server as real processes, SIGKILLs it in each pause, checks everything below |
| `luna_check.py` | Luna through LangChain: `--stub` (fake OpenRouter, free), `--live` (ask first), `--scrub-recordings` (re-scrub and re-key, no network) |

## Runtime: 24/24 checks pass ([output](results/runtime-check.txt))

```
round 1  SSE: snapshot(running) -> progress x3 -> stage_finished(playtest) -> question(waiting)
         SIGKILL, new pid: GET -> waiting, next ["approve"], same question and interrupt id
         one SSE stream: snapshot(waiting) -> approve -> apply -> progress x3 -> playtest -> question (round 2, new id)
round 2  SIGKILL between the rounds, new pid: round 2 question kept; the round 1 id gets 409
         SSE: snapshot(waiting) -> approve -> apply -> finished(done); both answers in the state
also     answer to a finished run 409 · two answers at once [202, 409] · unknown run 404
         client hung up after 2 events: the run still reached the question
nodes    per round: playtest 1, approve 2 (re-run from the top on resume), apply 1
```

## Luna: 5 live calls, $0.0059 ([output](results/luna-live-run.txt))

| Call | What | Result | Time | Tokens in / out (reasoning) | Cost |
|---|---|---|---|---|---|
| 1 | `with_structured_output(FixProposal, method="json_schema", strict=True)`, paper sample | valid: 3 fixes, rule ids on each, only allowed changes | 49.9 s | 1710 / 6522 (6153) | $0.0035 |
| 2–4 | `bind_tools([check_rules], strict=True, response_format=FixProposal)` | accepted together; 3 parallel tool calls per call, 9 in all; **no final answer within 3 calls** | 7.4 / 4.6 / 5.1 s | 1831–2755 / 588–887 | $0.0014 |
| 5 | structured, digital sample | valid: 3 small X moves (rule 11) | 15.5 s | 1602 / 1680 (1388) | $0.0010 |

- The tool turn never answered because the prompt said "only propose fixes the tool says pass rules 1, 2 and 5", and the simplified rule 5 (straight lines) never passed.
- Reasoning tokens are most of the output and vary a lot (6153 vs 1388 for similar requests).
- OpenRouter puts the dollar cost in `usage.cost` when asked (`usage: {include: true}`). Responses carry encrypted `reasoning_details` (up to 100 KB per call); the recordings drop them.
- Offline checks of `luna_check.py --stub`: normal flow; API rejects tools + schema together (falls back to tools only); model skips the tool; every request times out (counted at send time: 4 sent, 0 answered). Its keys for calls 1, 2 and the digital call equal the live recordings' keys, so the key is reproducible.

Versions: langgraph 1.2.24, langgraph-checkpoint-sqlite 3.1.3, langchain-openai 1.8.5, langchain-core 1.8.4, fastapi 0.165.0, httpx 0.28.1.
