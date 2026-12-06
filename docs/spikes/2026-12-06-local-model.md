# Local model for the fix rounds: Qwen 4 35B A3B at low effort (2026-12-06)

**Goal met on the planted map `no-cover-a`, in 3 rounds and 20 requests. A request took 17.6 s on average (73 s at most), and the whole run 418 s (7 minutes), for $0.** One run on one map, so it shows that the model can do the job, not how often.

Run `fix-agent-local-qwen4-low-2026-12-06` in [`results.jsonl`](../evals/results.jsonl) (`eval: fix-agent`), recordings in `backend/tests/fixtures/fix_agent_eval/recorded/rep1/qwen__qwen4-35b-a3b/` (20 requests, 0.5 MB). A replay of them gives the same run, 0 live requests.

## Settings (LM Studio on the user's other PC, through LM Link)

| Setting | Value |
|---|---|
| Context length | 32768 |
| Flash attention | on |
| K and V cache | Q8_0 |
| GPU offload | all layers |
| Max concurrent predictions | 1 |
| Output limit per request | 12000 tokens (the harness default) |
| Reasoning effort | `low`, sent per request |
| Temperature, prompts, tools, rounds | the harness defaults |

## Result

| | `qwen/qwen4-35b-a3b@low` |
|---|---|
| Tool-call errors (a call the reply could not carry out, or a tool that answered `error:`) | 0 of 16 tool turns (every tool turn ended in a valid tool call) |
| Schema errors (answer not a JSON object with proposals) | 0 of 4 answers |
| Refusals (the model gave no fix) | 0 |
| Proposals the rules dropped (counted apart) | 0 |
| Request errors | 0 |
| Seconds per request, mean / max | 17.6 / 73.2 |
| Largest request (prompt + answer tokens) | 10049 (largest prompt 5100) |
| Answer tokens in all, mostly thinking | about 33 000 |
| Rounds / requests | 3 / 20 |
| Goal met | yes (change cost 16.75) |
| Memory | about 22-23 GB, nothing spilled to the CPU (the user's reading in LM Studio; not measured by the harness) |
| Total wall time | 418 s |

## Against Haiku 5.5 and Luna on the same map

From [`2026-12-05-fix-agent.md`](../evals/2026-12-05-fix-agent.md), 3 repeats each; the local arm has one.

| Arm | Goal met | Rounds | Requests | Change cost |
|---|---|---|---|---|
| Qwen 4 @low (local) | 1 of 1 | 3 | 20 | 16.75 |
| Haiku 5.5 | 3 of 3 | 3-4 | 8-14 | 13.0-16.4 |
| Luna | 3 of 3 | 3 | 16-22 | 9.0 |
| random | 0 of 3 | 4 | 0 | 8.0-14.0 |

Qwen 4 at low sits with Haiku and Luna on goal met and needs about as many requests as Luna. Its fix costs more change than Luna's (16.75 against 9.0) and about as much as Haiku's, and each request takes seconds where the hosted models answer in well under one.

## What was different from the other arms

- LM Studio answers 400 to a request that has a schema and tools the model may call. The first low run failed on that on every request. For the local arm only, a tool turn is sent without the schema, and a reply that calls no tool would be asked again with the schema (see `docs/decisions/evals.md`). In this run no tool turn ended without a tool call, so the extra request never happened; the 4 answers came from the forced last turn of each round, which has the schema, as for Haiku and Luna. The tool turns ran without a server-side schema, unlike Haiku and Luna.
- Output limit: a 2k limit came back empty (all thinking) in the earlier check; 12000 is enough here, the biggest answer was 7.1k tokens.

## Pick

Low is good enough on this map: the goal is met, with no tool, schema or rule errors. The seconds per request are the cost of running locally (7 minutes for one map; a full 8-map, 3-repeat eval would take about 3 hours). High is not needed to pass this map; try it only if the user wants to know whether more thinking lowers the change cost, or after low fails on another map. The user decides.

The other three models are not run: the issue says they come only if Qwen 4 fails.
