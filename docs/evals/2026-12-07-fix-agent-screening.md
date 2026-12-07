# Smaller local models, screened on one map

**None of the three smaller local models passed the screening on `no-cover-a`: gpt-oss 20B met the goal in 0 of 3 runs, GLM 4.7 Flash in 0 of 3, Gemma 4 26B A4B QAT in 1 of 3, against a bar of 2 of 3 (Haiku 5.5, Luna and Qwen 4 each met it 3 of 3 there; random 0 of 3). So Qwen 4 35B A3B stays the smallest local model good enough here, and none of the three got the full 8 maps (`fix-agent-2026-12-07-screening-local`).**

## What it means

- The rule (user, 2026-12-07): each smaller local model gets 3 runs on `no-cover-a` and passes at 2 of 3 or better; a model that passes gets the full 8 maps × 3. A run is a whole fix session on one map: up to 4 rounds, in each the model diagnoses, checks its ideas with the tools, and proposes changes, and the bots play every proposal. It is not one API call: the 9 runs took 59 (gpt-oss), 108 (GLM) and 82 (Gemma) requests.
- gpt-oss 20B is fast (about 7 s per request) and weak: it called a tool 11 times in 59 requests, and the rules dropped 26 of its proposals. 0 of 3 is a clear miss.
- GLM 4.7 Flash uses the tools in the right format (80 tool turns in 108 requests, 0 malformed calls) but proposes wrong things: actions of another round, and values the rules reject (a spawn named "A", a height of 1, a 20 m wall). 31 of its tool calls were refused for the shape of an action and 9 for a limit.
- Gemma 4 26B A4B QAT met the goal once (run 1, change cost 6.0, the smallest on this map: Qwen 4 averaged 11.9, Luna 9.0, Haiku 15.1) and missed twice. Read it as unreliable: 1 good fix in 3 runs is too few to tell it from chance, and 3 runs cannot tell 1 of 3 from 0 of 3 or from 2 of 3. It would take many more runs to rule chance out.
- Why not more runs: time. The 3 runs took 9 minutes (gpt-oss), 28 minutes (GLM) and 34 minutes (Gemma) of the user's GPU; 24 runs would take about 1 h 10 min, 3 h 45 min and 4 h 30 min, where Qwen 4's 24 runs took 2 h 15 min. The hand-in deadline leaves no room to spend that on models that missed the screening bar.
- Retries (a request asked again after an answer that had no usable proposal, from the `asked_again` rows): gpt-oss 24 (every one of its 24 answers needed a second request), GLM 4, Gemma 15. This explains gpt-oss's 59 requests: 11 tool turns + 24 answers + 24 re-asks.
- Memory was not measured in these runs. All three ran on the user's 24 GB GPU, so "is a 16 GB GPU enough?" stays open; it is moot, because none of the smaller models passed.
- All three cost $0 in API fees and need the 24 GB GPU, like Qwen 4.

## The runs

Arm ids (as in `--arms`): `lmstudio:openai/gpt-oss-20b@low`, `lmstudio:zai-org/glm-4.7-flash@low`, `lmstudio:google/gemma-4-26b-a4b-qat@low`.

| Model (effort low) | Goal met on `no-cover-a` | Requests (3 runs) | Seconds per request (mean / max) | Time for the 3 runs |
|---|---|---|---|---|
| gpt-oss 20B | 0/3 | 59 | 6.8 / 16.4 | 537 s |
| GLM 4.7 Flash (thinking budget 2048) | 0/3 | 108 | 14.3 / 30.8 | 1,692 s |
| Gemma 4 26B A4B QAT (thinking budget 2048) | 1/3 | 82 | 23.2 / 112.8 | 2,010 s |

For comparison, from [2026-12-06](2026-12-06-fix-agent.md): Qwen 4 35B A3B 3/3 on this map (24 runs on all 8 maps: 363 requests, 19.7 s per request), Haiku 5.5 3/3, Luna 3/3, random 0/3.

Counters over the 3 runs of each model (every run: 4 rounds except Gemma run 1, 3 rounds):

| Model | Tool turns / answers | Malformed tool calls | Tool errors | Refusals: shape / limit | Proposals dropped by the rules | Unreadable answers | Request errors |
|---|---|---|---|---|---|---|---|
| gpt-oss 20B | 11 / 24 | 0 | 1 | 1 / 0 | 26 | 0 | 0 |
| GLM 4.7 Flash | 80 / 24 | 0 | 5 | 31 / 9 | 19 | 0 | 0 |
| Gemma 4 26B A4B QAT | 46 / 21 | 0 | 0 | 22 / 5 | 12 | 0 | 0 |

## How Gemma got here

Gemma took three attempts, each on `no-cover-a`:

1. Unlimited thinking: 35 to 113 s per request, and 3 of 9 requests used the whole 12,000-token output limit with no content. Stopped.
2. Thinking budget 2048 (set on the PC), before the `rule_check` fix: Gemma sent its action lists as real JSON lists and the tool refused them as text, so 23 of 24 tool calls failed. The goal was not met. This was the tool's fault, not the model's, and the fix is in [#772](../decisions/evals.md#the-harness-696).
3. Thinking budget 2048, after the fix: the table above. 0 tool errors; 1 of 82 requests still hit the output limit (112.8 s).

Attempts 1 and 2 are not logged; their recordings are not kept.

## How these rows were made

The 9 runs were live on the user's PC through LM Link ($0). The rows are from a replay of the recordings (`mode` replay, `--model-host` names the machine; GLM and Gemma add ", reasoning budget 2048"), with the live run's seconds, seconds per request (mean and max) copied in, as for Qwen 4. Runs 1 of gpt-oss and GLM were recorded by an earlier test run: their live timings are from it. No random arm is in this run id, so the [overview](overview.md) (which compares the newest run that has one) is unchanged.
