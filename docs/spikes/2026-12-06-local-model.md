# Local model for the fix rounds: Qwen 4 35B A3B at low effort (2026-12-06)

**Goal met on the planted map `no-cover-a`, in 3 rounds and 20 requests. A request took 17.6 s on average (73 s at most), and the whole run 418 s (7 minutes), for $0.** One run on one map, so it shows that the model can do the job, not how often.

Run `fix-agent-local-qwen4-low-2026-12-06` in [`results.jsonl`](../evals/results.jsonl) (`eval: fix-agent`), recordings in `backend/tests/fixtures/fix_agent_eval/recorded/rep1/qwen__qwen4-35b-a3b/` (20 requests, 0.5 MB). A replay of them gives the same run and the same counts below, 0 live requests. The 24 rows are from a replay at `67b3c1d0`; the live timings (seconds 418.1, seconds per request 17.6 and 73.2) are copied from the live run at `a52f13ce`. The rows name the machine `user PC, 24 GB GPU, via LM Link` (`--model-host`): the harness ran on another computer.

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
| Requests | 20 = 15 tool turns (the reply calls a tool) + 5 answers (the forced last turn of a call, with the schema); none asked again |
| Malformed tool calls (the reply could not carry one out) | 0 of 15 tool turns |
| Tool answered `error:` | 0 |
| Tool refused an action's input shape (`refused: action 0: spawn: Input should be 'a' or 'b'`) | 2: the model wrote `"A"` for a spawn, in round 1's first answer; it wrote `"a"` after |
| Tool refused on a limit (move cap, keep-out, a rule) | 0 |
| Answers not readable (not a JSON object, no list of proposals) | 0 of 5 |
| Answers with no proposal (declined) | 0 of 5 |
| Proposals the rules dropped | 2, both in round 1's first answer: the bots' check refused moving spawn A to (17, 20) and to (5, 26), "rule 3 passed before and fails after"; it had checked (17, 20) and (5, 30), both of which broke rules 3, 5 and 11, then proposed (17, 20) and (5, 26); it never checked (5, 26); none was dropped when the answer was read |
| Request errors | 0 |
| Seconds per request, mean / max | 17.6 / 73.2 |
| Largest request (prompt + answer tokens) | 10049 (largest prompt 5100) |
| Answer tokens in all, mostly thinking | about 33 000 |
| Rounds / requests | 3 / 20 (a round asks the model up to 2 times; rounds 1 and 2 did, round 3 met the goal after one) |
| Goal met | yes (change cost 16.75) |
| Memory | about 22-23 GB, nothing spilled to the CPU (the user's reading in LM Studio; not measured by the harness) |
| Total wall time | 418 s |

## Against Haiku 5.5 and Luna on the same map

From [`2026-12-05-fix-agent.md`](../evals/2026-12-05-fix-agent.md), 3 repeats each; the local arm has one. Seconds per request are the mean of every recorded request of a repeat, all 8 maps, not only this one.

| Arm | Goal met | Rounds | Requests | Change cost | Seconds per request |
|---|---|---|---|---|---|
| Qwen 4 @low (local) | 1 of 1 | 3 | 20 | 16.75 | 17.6 (this map) |
| Haiku 5.5 | 3 of 3 | 3-4 | 8-14 | 13.0-16.4 | 10.9 / 11.1 / 11.2 |
| Luna | 3 of 3 | 3 | 16-22 | 9.0 | 7.8 / 8.4 / 7.8 |
| random | 0 of 3 | 4 | 0 | 8.0-14.0 | - |

Qwen 4 at low sits with Haiku and Luna on goal met and needs about as many requests as Luna. Its fix costs more change than Luna's (16.75 against 9.0) and about as much as Haiku's. A request takes about 1.6 times as long as Haiku's and 2.2 times as long as Luna's (17.6 s against about 11 s and 8 s, the hosted ones with some thinking too).

## What was different from the other arms

- A wrong input shape is the model's to fix: the tool says so in the same turn and the model corrected itself. Of the two proposals the rules dropped, (17, 20) was a move the model had itself checked as breaking rules 3, 5 and 11; (5, 26) it never checked (it had checked (5, 30), which broke the same rules).
- LM Studio answers 400 to a request that has a schema and tools the model may call. The first low run failed on that on every request. For the local arm only, a tool turn is sent without the schema, and a reply that calls no tool would be asked again with the schema (see `docs/decisions/evals.md`). In this run no tool turn ended without a tool call, so the extra request never happened; the 5 answers each ended one of the round's calls (a round makes up to 2 by design), with the schema, as for Haiku and Luna. The tool turns ran without a server-side schema, unlike Haiku and Luna.
- Output limit: a 2k limit came back empty (all thinking) in the earlier check; 12000 is enough here, the biggest answer was 7.1k tokens.

## Pick

Low is good enough on this map: the goal is met, with no malformed tool call, unreadable answer or limit refusal; 2 input-shape refusals and 2 proposals dropped by the rules in the first round-1 answer. A request takes 17.6 s against about 11 s for Haiku and 8 s for Luna, the price of running locally (7 minutes for one map; a full 8-map, 3-repeat eval would take about 3 hours). High is not needed to pass this map; try it only if the user wants to know whether more thinking lowers the change cost, or after low fails on another map. The user decides.

The other three models are not run: the issue says they come only if Qwen 4 fails.

Full result: the same arm on all 8 maps, 3 repeats, met the goal on 24 of 24 runs, see [`2026-12-06-fix-agent.md`](../evals/2026-12-06-fix-agent.md).
