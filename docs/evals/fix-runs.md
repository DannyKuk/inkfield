# Luna's fix rounds on three maps (2026-11-27)

Whole runs through the graph with real Luna answers, recorded once and replayed in `backend/tests/test_fix_runs_recorded.py`: the real check, playtest and fix-round stages, each round's best card approved and a round without a card skipped, as a user would. After a skip the graph plays nothing again, so that row repeats the numbers before it. The run ends when the goal is met, round 4 ends, or it is stopped. Bots at the configured counts: 1000 rounds per side for each option, 4000 for the playtest and the re-test (since #323).

Shares are team A's wins: as laid out / sides swapped / spawn A pooled. Gap = the worst share's distance from 50%. Fair = all three in 45–55%.

## A wall through a cover is cut, the longer piece kept (#898), replayed 2026-12-09, no model call

Two ideas of round 5 of the whiteboard run that #888 refused ("the new wall would run through the low cover right of X") are cut at the cover, as the user decided after a live run ([rule](../decisions/fix-overlap.md#a-wall-through-a-cover-is-cut-2026-12-09-898)). The 11.9 m wall 5.6 m from X becomes a 6.7 m wall, is played by the bots and misses the aim. The two-wall idea has its second wall cut to 2.1 m, then breaks rule 9 ("Passages wide enough") and is not played. The round still finds no card; requests (9 and 10) and ledger ($0.020741) as before. No request to Luna changed: **$0**. The other three runs replay unchanged. `bot_games.json` was recorded again (clean file): 4 games added, none changed.

## A new wall or cover may touch a cover, not run into it (#888), replayed 2026-12-09, no re-record

Round 5 of the whiteboard run validates walls the agent drew through the low cover right of X ([rule](../decisions/fix-overlap.md)). Two of its ideas, which main played (their walls cut rule 8's line, 36.4 m) and the bots judged as missing the aim, are now refused with "the new wall would run through the low cover right of X", so 8 games fewer are played. Its three-wall idea plays with the two walls in the cover trimmed to its edges (4 m and 4 m → 2.8 m and 2.1 m); it still misses the aim. No request to Luna changed, so every request replays and nothing was re-recorded: **$0** (the user had OK'd about $0.021). Same rounds, cards (none in rounds 5 and 6), requests (9 and 10) and ledger ($0.020741). The paper, no cover on A and X near B runs replay unchanged. `bot_games.json` was recorded again, as `fixes/rank.py` is part of the bots' fingerprint.

## Whiteboard sketch with the extra rounds for rule 8 (#847), recorded 2026-12-08

The whiteboard map meets the goal in round 2 (X moves 2.1 m right and 1.8 m up: fair, gap 4.4, team A 54.4% as laid out). With the suggestions question answered Yes twice, extra rounds 5 and 6 both find no safe change and the map stays as it is: they only tried covers and walls near X, which broke "Passages wide enough" or did not make rule 8 clearly better. 27 requests, **$0.020741**; replay in `test_fix_runs_recorded.py`.

## Fix-round prompt reordered (#685), all three runs re-recorded 2026-12-05

The fix-round prompt (v7) now puts what stays the same first (limits, instructions, the map) and what changes per round last (`Round N may change ...`, its actions, memory hints, refused fixes), as a second user message, so a provider's prompt cache can reuse the first part. Every request changed, so all three runs and the proposer call were recorded again from their first request, every request live: 47 requests, **$0.034621** (approved about $0.07, cap $0.10; Luna's answers differ from run to run, so rounds and requests do too). The 86 recordings no test asks for any more were deleted and `bot_games.json` was recorded again.

**All three runs meet the goal.** Paper now meets it (before: rule 3 failed after round 4): both spawns move in round 1 (gap 20.1), X moves in round 2 (fair, gap 1.5, rule 9 still fails) and code's own cover card in round 3 meets the goal, gap 2.0. No cover on A finds no safe change in rounds 1 and 2 and adds three low covers in round 3: fair, gap 2.3, no longer on the borderline. X near B moves spawn A, then X 10 m left: fair, gap 4.4, borderline.

| Run | Rounds, cards | Failing must rules at the end | Shares % / gap | Requests | Ledger |
|---|---|---|---|---|---|
| Paper | 4 rounds, 3 / 3 / 1 / 0, goal not met → 3 rounds, 1 / 2 / 1, goal met in round 3 | rule 3 → none | 48.1 / 52.4 / 47.9, gap 2.4 → 48.0 / 50.9 / 48.5, gap 2.0 | 32 → 16 | $0.0234 → $0.0104 |
| No cover on A | 4 rounds, 1 / 0 / 1 / 1, goal met in round 4 (borderline) → 3 rounds, 0 / 0 / 1, goal met in round 3 | none → none | 50.1 / 52.1 / 49.0, gap 2.1 → 47.7 / 51.7 / 48.0, gap 2.3 | 35 → 17 | $0.0243 → $0.0125 |
| X near B | 2 rounds, 2 / 3 cards, goal met in round 2 → 2 rounds, 2 / 1, goal met in round 2 (borderline) | none → none | gap 1.9 → 4.4 | 17 → 12 | $0.0102 → $0.0079 |

Spend: proposer call 2 requests $0.003767, X near B 12 $0.007917, no cover on A 17 $0.012488, paper 16 $0.010449. Share of the prompt tokens Luna reported as cached, fix-round requests: 75.2% before (86 requests) → 71.0% now (47): OpenRouter already cached the repeated prefix of a tool loop, so Luna's bill does not show a gain; the order is for Anthropic's explicit cache mark.

## Support walks the flankers' route (#635), all three runs re-recorded 2026-12-04

The bots' support now walks the flankers' route when it is distinct from rush's lane ([rule](../decisions/bots.md#support-takes-its-own-lane-2026-12-04-635-confirmed-by-the-user-2026-12-04)). The bots' numbers in Luna's map text changed from the first request (the spawn A side: X near B 16.1% → 12.7%, no cover on A 11.2% → 11.3%, paper 50.0% unchanged but its kill zones moved), so all three runs were recorded again from their first request, every request live: 84 requests, **$0.057873** (expected 60 requests, $0.0449; Luna's answers differ from run to run, so the number of rounds and requests does too).

**Paper no longer meets the goal; no cover on A now does (borderline).** Paper moves spawn B only in round 1 (the play tips to team B, gap 20.1), moves X in round 2 (fair, gap 2.4), shrinks a cover and adds a low one in round 3 (fair, gap 2.4, rule 9 fixed) and finds no safe change in round 4: rule 3 still fails and the scene is built from that map. Before, paper moved both spawns and met the goal in round 3. No cover on A moves spawn B in round 1, finds no safe change in round 2, adds three covers in round 3 (gap 10.9) and in round 4 an 11 m wall plus the removal of two low covers: fair (50.1 / 52.1 / 49.0, gap 2.1), within the borderline band, goal met. Before, round 4 added an 11.3 m wall and the play still leaned to team B. X near B is fair after two rounds as before, with other cards.

| Run | Rounds, cards | Failing must rules at the end | Shares % / gap | Requests | Ledger |
|---|---|---|---|---|---|
| Paper | 3 rounds, 1 / 3 / 1, goal met in round 3 → 4 rounds, 3 / 3 / 1 / 0, goal not met | none → rule 3 | 49.3 / 52.4 / 48.4, gap 2.4 → 48.1 / 52.4 / 47.9, gap 2.4 | 14 → 32 | $0.0098 → $0.0234 |
| No cover on A | 4 rounds, 0 / 0 / 3 / 1, goal not met → 4 rounds, 1 / 0 / 1 / 1, goal met in round 4 | none → none (rule 12 fails → passes, borderline) | 38.7 / 61.5 / 38.6, gap 11.5 → 50.1 / 52.1 / 49.0, gap 2.1 | 34 → 35 | $0.0269 → $0.0243 |
| X near B | 2 rounds, 1 / 1 cards, goal met in round 2 → 2 rounds, 2 / 3, goal met in round 2 | none → none | gap 2.0 → 1.9 | 12 → 17 | $0.0082 → $0.0102 |

Spend per run, expected → actual: X near B 12 requests $0.0082 → 17, $0.010205; no cover on A 34, $0.0269 → 35, $0.024298; paper 14, $0.0098 → 32, $0.023370. The expected numbers replay the old answers for the same number of requests; the paper run asked more because every round asked more (12, 7, 6 and 7 requests), and code's own gap-cover card no longer made round 3 free.

| Round (paper) | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.7 / 49.7 | 0.7 | |
| 1 spawns | Move spawn B 13.3 m right and 5.3 m down (3) | 3, 9 | 30.7 / 70.1 / 30.3 | 20.1 | 12 |
| 2 objective | Move X 0.5 m left and 2.8 m down (1.6 m away from the wall 2.3 m left of X, to keep 2 m clear) (3) | 3, 9 | 47.6 / 51.9 / 47.8 | 2.4 | 7 |
| 3 obstacles | Shrink the low cover above spawn B to 50%, add a low cover 4 x 0.5 m, 4.8 m from X (1) | 3 | 48.1 / 52.4 / 47.9 | 2.4 | 6 |
| 4 walls | skipped: no safe change | 3 | same | 2.4 | 7 |

| Round (no cover on A) | Approved (cards shown) | Shares % | Gap | Requests |
|---|---|---|---|---|
| start | | 11.2 / 88.3 / 11.5 | 38.8 | |
| 1 spawns | Move spawn B 2.8 m right and 1 m down (1) | 17.5 / 81.2 / 18.1 | 32.5 | 9 |
| 2 objective | skipped: no safe change | same | 32.5 | 10 |
| 3 obstacles | Add a low cover 2 x 2 m, 6.1 m from X, add a full cover 2 x 2 m, 6 m from X, add a low cover 1.6 x 1.6 m, 12.7 m from spawn A (1) | 40.1 / 60.9 / 39.6 | 10.9 | 12 |
| 4 walls | Add a 11 m wall, 6.7 m from X, remove the low cover 18.8 m above-left of spawn B, remove the low cover 14.3 m above-left of spawn B (1) | 50.1 / 52.1 / 49.0 | 2.1 | 4 |

| Round (X near B) | Approved (cards shown) | Shares % | Gap | Requests |
|---|---|---|---|---|
| start | | 12.9 / 87.1 / 12.9 | 37.1 | |
| 1 spawns | Move spawn A 1 m right and 3 m down (2) | 29.4 / 71.0 / 29.2 | 21.0 | 7 |
| 2 objective | Move X 9 m left and 6 m up (3) | 48.6 / 51.9 / 48.4 | 1.9 | 10 |

## A lone new wall is at least 2 m (#658), no cover on A re-recorded 2026-12-04

The fix-round prompt's `add_wall` line now says "2 m standing alone" (prompt v6), which only round 4 of a run shows Luna, so only no cover on A reaches it: its recording was made again from request 23 (22 replayed, 12 live, $0.008639). Paper (3 rounds, 14 requests) and X near B (2 rounds, 12) never reach round 4 and replay unchanged. No new wall under 2 m appears in any recording (the only one is 11.3 m). Luna's answers differ from run to run, so the change below is not caused by the rule.

**No cover on A no longer meets the goal.** Rounds 1 to 3 are as before. Round 4 adds an 11.3 m wall 10 m from X (an 11 m wall 11.9 m from X before) and the play still leans to team B, gap 11.5, rule 12 fails; the run ends with that note and builds the scene from this map. Requests 25 → 34, ledger $0.0218 → $0.0269.

| Run | Rounds, cards | Shares % / gap | Requests | Ledger |
|---|---|---|---|---|
| No cover on A | 4 rounds, 0 / 0 / 3 / 1, goal met in round 4 → 4 rounds, 0 / 0 / 3 / 1, goal not met | 52.9 / 48.4 / 52.3, gap 2.9 → 38.7 / 61.5 / 38.6, gap 11.5 | 25 → 34 | $0.0218 → $0.0269 |

## Flankers mix two routes (#654), paper, no cover on A and X near B re-recorded 2026-12-04

The bots' flankers now take today's flank lane or the cheapest distinct second route ([rule](../decisions/bots.md#flankers-mix-two-distinct-routes-2026-12-04-648)). The playtest numbers in Luna's map text changed from the first request (X near B as drawn 17.2% → 15.5%, no cover on A 10.9% → 10.9% with other numbers moved, paper 49.8% → 49.7%), so all three runs were recorded again from their first request: 12, 25 and 14 requests, all live. The proposer call reads a fixed playtest file and replays unchanged ($0). The 94 recordings no test asks for any more were deleted, and `bot_games.json` was recorded again. Each run was recorded once, not asked again for a better answer. Luna's answers differ from run to run, so a changed outcome below is not necessarily caused by the mix.

**All three runs now meet the goal.** Paper moves both spawns in round 1 (rules 1, 2, 3 and 5 pass, the play tips to team B, gap 15.4), moves X in round 2 (fair again, gap 0.5, rule 9 still fails) and in round 3 code's own card, a small low cover in the narrow passage, meets the goal, gap 2.4. Before, rules 2 and 3 still failed after four rounds. No cover on A finds no safe change in rounds 1 and 2, adds a full cover and two low ones in round 3 (still unfair, gap 17.1) and an 11 m wall in round 4: fair, gap 2.9, and borderline (another test could read it the other way). Before, round 3's covers tipped the play to team A and the goal was not met. X near B moves spawn A 2 m right and 1 m down (gap 14.3), then X 10 m left: gap 2.0.

| Run | Rounds, cards | Failing must rules at the end | Shares % / gap | Requests | Ledger |
|---|---|---|---|---|---|
| Paper | 4 rounds, 1 / 0 / 3 / 0 cards, goal not met → 3 rounds, 1 / 3 / 1, goal met in round 3 | rules 2 and 3 → none | 49.0 / 51.0 / 49.0, gap 1.0 → 49.3 / 52.4 / 48.4, gap 2.4 | 43 → 14 | $0.0318 → $0.0098 |
| No cover on A | 4 rounds, 2 / 0 / 3 / 0, goal not met → 4 rounds, 0 / 0 / 3 / 1, goal met in round 4 | none → none (rule 12, fair play, failed → passes) | 65.2 / 34.0 / 65.6, gap 16.0 → 52.9 / 48.4 / 52.3, gap 2.9 | 38 → 25 | $0.0310 → $0.0218 |
| X near B | 2 rounds, 2 / 2 cards, goal met in round 2 → 2 rounds, 1 / 1, goal met in round 2 | none → none | gap 3.3 → 2.0 | 13 → 12 | $0.0098 → $0.0082 |
| Proposer call (round 1) | unchanged, replayed | | | 2 → 2 | $0.0057 → $0.0057 |

Cards are the number shown per round; the approved one is the first each time.

| Round (paper) | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.7 / 49.7 | 0.7 | |
| 1 spawns | Move spawn A 5.1 m left and 11.1 m down, move spawn B 8.3 m right and 6.3 m down (1) | 9 | 34.6 / 65.1 / 34.7 | 15.4 | 8, $0.0061 |
| 2 objective | Move X 5.3 m left and 7.4 m down (3) | 9 | 50.0 / 50.5 / 49.7 | 0.5 | 6, $0.0037 |
| 3 obstacles | Add a low cover 2.1 x 0.5 m, 10 m from spawn B (1, made by code) | none | 49.3 / 52.4 / 48.4 | 2.4 | 0, $0 |

| Round (no cover on A) | Approved (cards shown) | Shares % | Gap | Requests, spend |
|---|---|---|---|---|
| start | | 10.7 / 88.9 / 10.9 | 39.3 | |
| 1 spawns, 2 objective | skipped: no safe change | same | 39.3 | 7, $0.0054 and 6, $0.0045 |
| 3 obstacles | Add a full cover 2 x 6 m, 5.1 m from X, add 2 low covers (3) | 34.3 / 67.1 / 33.6 | 17.1 | 9, $0.0083 |
| 4 structure | Add a 11 m wall, 11.9 m from X (1; borderline) | 52.9 / 48.4 / 52.3 | 2.9 | 3, $0.0036 |

| Round (X near B) | Approved (cards shown) | Shares % | Gap | Requests, spend |
|---|---|---|---|---|
| start | | 15.8 / 84.7 / 15.5 | 34.7 | |
| 1 spawns | Move spawn A 2 m right and 1 m down (1) | 35.7 / 63.4 / 36.2 | 14.3 | 8, $0.0056 |
| 2 objective | Move X 10 m left (1) | 48.0 / 51.5 / 48.3 | 2.0 | 4, $0.0026 |

The memory test replays X near B with memory on: both rounds' fixes are stored, and the lookup before round 2 changes no request.

**Spend (live 2026-12-04):** X near B 12 requests **$0.008201**, no cover on A 25 requests **$0.021821**, paper 14 requests **$0.009841**; every request was live, so each ledger equals its spend. Total **$0.039863** over 51 requests (approved estimate about $0.073 and 94 requests, cap $0.12: the runs came out shorter).

## Rule 8's duel sentence reaches Luna (#634), paper, no cover on A and X near B re-recorded 2026-12-04

The agent's `rule_check` reply now carries rule 8's second sentence (two teams see each other across X, with the advice) and keeps 300 characters of it (200 before). The map text and the prompts did not change. Raising the clip alone changes no request; the duel sentence changes the first reply on a map that fails it and every request after it, so five replay tests missed and the three runs were recorded again: X near B (13 requests, 7 live), no cover on A (38, 37 live) and paper (43, 8 live; its answers came out the same as before, so most requests still replay). The proposer call has no changed request and replays unchanged ($0). 27 recordings no test asks for any more were deleted (26 of the 53 first expected to go are still used by the new paper run), and `bot_games.json` was recorded again from scratch. Each run was recorded once, not asked again for a better answer.

**No cover on A went the other way, and worse: it no longer meets the goal.** Round 1 moves spawn B 2 m right and 1 m down (still far from fair, 37.7), round 2 finds no safe change, round 3 adds a low cover by X and two big low covers near spawn A and tips the play to team A, 65.6% (gap 16.0, fair is 45-55%), and round 4 finds no safe change. Before, round 3 added two small low covers and the goal was met. Luna's answers differ from run to run, so one run does not show whether the new sentence caused this.

**X near B** now moves spawn A 1 m right and 1 m down in round 1 (it moved spawn B 3 m up before), which leaves the play unfair (gap 11.1); round 2 moves X 10 m left and 1 m up and the goal is met, gap 3.3 (0.5 before). **Paper** is unchanged in outcome: both spawns move, round 2 finds no safe change, round 3 adds the full cover by X, rules 2 and 3 still fail, gap 1.0.

| Run | Rounds, cards | Failing must rules at the end | Shares % / gap | Requests | Ledger |
|---|---|---|---|---|---|
| Paper | 4 rounds, 1 / 0 / 3 / 0 cards, goal not met → same | rules 2 and 3 → rules 2 and 3 | 49.0 / 51.0 / 49.0, gap 1.0 → same | 44 → 43 | $0.0308 → $0.0318 |
| No cover on A | 3 rounds, 0 / 0 / 2 cards, goal met in round 3 → 4 rounds, 2 / 0 / 3 / 0, goal not met | none → none (rule 12, fair play, fails) | 48.0 / 50.4 / 48.8, gap 2.0 → 65.2 / 34.0 / 65.6, gap 16.0 | 15 → 38 | $0.0126 → $0.0310 |
| X near B | 2 rounds, 1 / 1 cards, goal met in round 2 → 2 rounds, 2 / 2 cards, goal met in round 2 | none → none | gap 0.5 → 3.3 | 10 → 13 | $0.0076 → $0.0098 |
| Proposer call (round 1) | unchanged, replayed | | | 2 → 2 | $0.0057 → $0.0057 |

Cards are the number shown per round; the approved one is the first each time.

The memory test replays X near B with memory on: both rounds' fixes are stored, and the lookup before round 2 changes no request.

| Round (no cover on A) | Approved (cards shown) | Shares % | Gap | Requests, spend |
|---|---|---|---|---|
| start | | 10.8 / 88.9 / 10.9 | 39.2 | |
| 1 spawns | Move spawn B 2 m right and 1 m down (2) | 12.3 / 86.5 / 12.9 | 37.7 | 7, $0.0058 |
| 2 objective | skipped: no safe change | same | 37.7 | 8, $0.0056 |
| 3 obstacles | Add a low cover 1.6 x 1.6 m, 5 m from X and 2 low covers 6 x 6 m near spawn A (3) | 65.2 / 34.0 / 65.6 | 16.0 | 12, $0.0092 |
| 4 structure | skipped: no safe change | same | 16.0 | 11, $0.0103 |

| Round (X near B) | Approved (cards shown) | Shares % | Gap | Requests, spend |
|---|---|---|---|---|
| start | | 17.5 / 83.1 / 17.2 | 33.1 | |
| 1 spawns | Move spawn A 1 m right and 1 m down (2) | 38.9 / 60.9 / 39.0 | 11.1 | 7, $0.0062 |
| 2 objective | Move X 10 m left and 1 m up (2) | 47.7 / 53.3 / 47.2 | 3.3 | 6, $0.0036 |

**Spend (live 2026-12-04):** X near B 7 live requests **$0.005989**, no cover on A 37 live requests **$0.030162** (its ledger's $0.030986 includes one replayed request), paper 8 live requests **$0.007153**. Total **$0.043304** over 52 live requests (approved estimate about $0.04, $0.024 to $0.069; cap $0.10). The ledger of a run (table above) also counts its replayed requests at their recorded prices.

## X and the spawns spread ±0.5 m (#647), paper, no cover on A and X near B re-recorded 2026-12-04

Every bot play now plays 16 versions of the map, X and both spawns nudged up to 0.5 m ([rule](../decisions/fix-rounds.md#x-and-the-spawns-spread-05-m-a-play-on-the-edge-says-borderline-647)). The playtest numbers in Luna's map text changed from the first request (paper as drawn 50.2 / 50.6 / 49.8 → 50.2 / 50.7 / 49.8; no cover on A gap 40.6 → 39.2; X near B 33.9 → 33.1), so all three runs were recorded again from their first request: X near B 10 live requests, no cover on A 15, paper 44. The proposer call reads a fixed playtest file and replays unchanged ($0). The 83 recordings no test asks for any more were deleted, and `bot_games.json` was recorded again from scratch. Each run was recorded once, not asked again for a better answer.

**Paper:** round 1 moves both spawns (fixes rule 1, stays near fair), round 2 finds no safe X move, round 3 adds a full cover by X and shrinks the low cover above spawn B (fixes rules 5 and 9). **Rules 2 and 3 still fail** (the spawns see each other; an enemy sees spawn A right from spawn B), so the goal is not met, as before (only rule 3 failed then). The play is fair, gap 1.0, but borderline from round 3 on: the likely range is 44.7–53.2%, wide because the 16 versions disagree by about ±4 points there. The end-to-end test follows it: rounds 2 and 4 skipped, round 3 and the Openings fences approved.

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.7 / 49.8 | 0.7 | |
| 1 spawns | Move spawn A 5.1 m left and 11.9 m up, move spawn B 10.3 m right and 11.3 m down (1) | 2, 3, 5, 9 | 52.6 / 48.2 / 52.2 | 2.6 | 12, $0.0078 |
| 2 objective | skipped: no safe change | 2, 3, 5, 9 | same | 2.6 | 9, $0.0049 |
| 3 obstacles | Add a full cover 0.5 x 2 m, 4.7 m from X, shrink the low cover above spawn B to 50% (3; borderline) | 2, 3 | 49.0 / 51.0 / 49.0 | 1.0 | 11, $0.0098 |
| 4 structure | skipped: no safe change | 2, 3 | same | 1.0 | 12, $0.0083 |

**No cover on A:** rounds 1 and 2 find no safe change; round 3 adds 2 low covers 1.6 x 1.6 m near spawn A (2 cards) and the goal is met, a round earlier than before.

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | none | 10.8 / 88.9 / 10.9 | 39.2 | |
| 1, 2 | skipped: no safe change | none | same | 39.2 | 6 and 6, $0.0098 |
| 3 obstacles | Add 2 low covers 1.6 x 1.6 m, 12.4 and 13.1 m from spawn A (2) | none | 48.0 / 50.4 / 48.8 | 2.0 | 3, $0.0028 |

**X near B:** round 1 moves spawn B 3 m up, a borderline card (unfair, 43.4%, likely range 41.1–45.7%); round 2 moves X 11 m left and 1 m up and the goal is met.

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | none | 17.5 / 83.1 / 17.2 | 33.1 | |
| 1 spawns | Move spawn B 3 m up (1; borderline) | none | 42.8 / 56.0 / 43.4 | 7.2 | 7, $0.0055 |
| 2 objective | Move X 11 m left and 1 m up (1) | none | 49.5 / 50.1 / 49.7 | 0.5 | 3, $0.0021 |

**Before → after:**

| Run | Rounds, cards | Failing must rules at the end | Shares % / gap | Requests | Ledger |
|---|---|---|---|---|---|
| Paper | 4 rounds, 1 / 1 / 2 / 0 cards → 4 rounds, 1 / 0 / 3 / 0; goal not met either time | rule 3 → rules 2 and 3 | 54.0 / 45.6 / 54.2, gap 4.4 → 49.0 / 51.0 / 49.0, gap 1.0 | 42 → 44 | $0.0297 → $0.0308 |
| No cover on A | 4 rounds, 0 / 0 / 2 / 1 cards, goal met in round 4 → 3 rounds, 0 / 0 / 2, goal met in round 3 | none → none | gap 1.9 → 2.0 | 26 → 15 | $0.0237 → $0.0126 |
| X near B | 2 rounds, 0 / 2 cards → 1 / 1; goal met in round 2 both times | none → none | gap 1.7 → 0.5 | 15 → 10 | $0.0099 → $0.0076 |
| Proposer call (round 1) | unchanged, replayed | | | 2 → 2 | $0.0057 → $0.0057 |

The memory test replays X near B with memory on: both rounds' fixes are now stored (1 before), and the lookup before round 2 changes no request.

**Spend (live 2026-12-04):** X near B 10 live requests **$0.007635**, no cover on A 15 live requests **$0.012640**, paper 44 live requests **$0.030783**; every request was live, so each ledger equals its spend. Total **$0.051058** over 69 requests (approved estimate about 63 requests and $0.05, up to $0.09; cap $0.15).

## Rule 9 names cover (#627) and the prompt names both wall-piece minimums (#624), paper, no cover on A and the proposer call re-recorded 2026-12-04

Two texts that reach Luna changed. Rule 9's sentence now ends "... or close it with cover or a wall" (it said "with a wall"), in the agent's `rule_check` replies too. Round 4's `shorten_wall` and `open_gap` lines say "pieces left at least 0.5 m where they touch another wall, 2 m standing alone" (it said "at least 0.5 m"). Every request after the first changed one has a new key, so three recordings were made again: the paper run (from its request 2, 41 live requests), the proposer call (2) and no cover on A (round 4 only, 4). X near B never fails rule 9 or reaches round 4 and replays unchanged. 26 recordings no test asks for any more were deleted, and `bot_games.json` was recorded again from scratch.

Luna answers differ from run to run, so the paper run went another way, and **worse: it no longer meets the goal**. Round 1 moves only spawn B (spawn A stays), round 2 moves X 4.4 m down, round 3 adds one low cover that fixes rule 9, and rule 3 still fails after round 4 (an enemy from spawn B sees spawn A in 1.5 s, needs 5.0 s). The play is fair (gap 4.4). The run was recorded once and not asked again for a better answer. The end-to-end test follows it: round 4 is skipped, and the scene says rule 3 still fails.

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.6 / 49.8 | 0.6 | |
| 1 spawns | Move spawn B 7.3 m right and 4.3 m down (1) | 3, 9 | 9.4 / 90.0 / 9.7 | 40.6 | 12, $0.0073 |
| 2 objective | Move X 4.4 m down (1) | 3, 9 | 54.7 / 46.3 / 54.2 | 4.7 | 10, $0.0061 |
| 3 obstacles | Add a low cover 2.1 x 0.5 m, 9.3 m from spawn B (2) | 3 | 54.0 / 45.6 / 54.2 | 4.4 | 10, $0.0080 |
| 4 structure | skipped: no safe change | 3 | same | 4.4 | 10, $0.0083 |

**Before → after (the three re-recorded runs):**

| Run | Rounds, cards | Failing must rules at the end | Shares % / gap | Requests | Ledger |
|---|---|---|---|---|---|
| Paper | 3 rounds, 2 / 2 / 3 cards, goal met in round 3 → 4 rounds, 1 / 1 / 2 / 0 cards, goal not met | none → rule 3 | 53.3 / 46.2 / 53.5, gap 3.8 → 54.0 / 45.6 / 54.2, gap 4.4 | 23 → 42 | $0.0141 → $0.0297 |
| No cover on A | 4 rounds, cards 0 / 0 / 2 / 2 → 0 / 0 / 2 / 1; goal met in round 4 both times | none → none | gap 1.5 → 1.9 (round 3: 20.5 both) | 25 → 26 | $0.0222 → $0.0237 |
| Proposer call (round 1) | 3 proposals, 1 tool call, no refusals → the same | | | 2 → 2 | $0.0033 → $0.0057 |

No cover on A's round 4 now adds a 7.2 m wall and a 1.6 m wall (before: a 9 m wall and one more card); the run still ends fair. X near B: unchanged (15 requests, $0.0099).

**Spend (live 2026-12-04):** paper 41 live requests **$0.028981** (the ledger's $0.029728 includes one replayed request), proposer call 2 requests **$0.005712**, no cover on A 4 live requests **$0.005643**. Total **$0.040336** (approved estimate about $0.02, range $0.02 to $0.05, cap $0.10). The paper run asked for 41 requests where the estimate assumed the old run's 22, so it cost about twice the estimate.

## Rule 3 at 0 s says "right from spawn B" (#556), X near B and no cover on A re-recorded 2026-12-03

The rule's own sentence changed at 0 s ("An enemy sees spawn A right from spawn B (needs 5.0 s)" for "... reaches a spot that sees spawn A in only 0.0 s"), so each request that carried the old sentence got a new key. The paper run never carried it and replays unchanged. Only the missing requests were paid for: 14 for X near B, 2 for no cover on A; 19 recordings no longer asked for were deleted (12 that carried the old sentence, 7 that only the old runs requested).

Luna answers differ from run to run, so X near B went another way: round 1 now has no safe change (spawn A was moved before), round 2 moves X 9 m left (10 m left and 4.5 m up before). Gaps 33.9 / 10.2 / 0.4 → 33.9 / 33.9 / 1.7, still fair in round 2, goal met, 18 → 15 requests, $0.0096 → $0.0099. No cover on A has the same cards, approvals and gaps; 25 requests, $0.0219 → $0.0222. Live spend $0.0110.

## `rule_check` names the limit a proposal breaks (#511), paper, X near B and the proposer call re-recorded 2026-12-02

A `rule_check` reply now adds a `breaks` line when the checked actions break a spot limit ([rule](../decisions/fix-rounds.md#rule_check-names-the-limit-a-proposal-breaks-511)). Every request after the first such reply changes, so the paper run, the X near B run and the proposer call were re-recorded. No cover on A has no such reply and replays unchanged ($0).

In the new recordings 10 of the paper run's 26 `rule_check` replies carry `breaks` (move cap 2, on a wall or cover 2, clearance 6) and 2 of X near B's 15 (move cap). Validation refuses none of the proposals (paper 5 → 0, X near B 3 → 0), and one paper proposal is snapped and played.

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.6 / 49.8 | 0.6 | |
| 1 spawns | Move spawn A 5.1 m left and 14.1 m down, move spawn B 6.3 m right and 2.7 m up (3) | 3, 9 | 24.6 / 74.4 / 25.1 | 25.4 | 11, $0.0072 |
| 2 objective | Move X 10.8 m left (3) | 3, 9 | 53.5 / 47.3 / 53.1 | 3.5 | 9, $0.0044 |
| 3 obstacles | Add a full cover 0.8 × 1.9 m at (48, 16.8), 5 m from spawn B, shrink cover 1 to 50% (3) | none | 53.3 / 46.2 / 53.5 | 3.8 | 3, $0.0026 |

**Before → after (paper sample):** after round 4 only rule 3 failed and the goal was not met (#505) → **no must rule fails and the goal is met in round 3**; the play is fair (gap 3.8, all three shares in 45–55%), and there is no round 4. Requests 40 → 23.

**X near B:** goal met in round 2 as before. Round 1 moves spawn A 1.5 m right and 1 m down (gap 33.9 → 10.2); round 2 moves X 10 m left and 4.5 m up (gap 2.3 → 0.4). Requests 21 → 18.

**No cover on A:** unchanged (25 requests, $0.021881).

**Spend (live 2026-12-02):** proposer call 2 requests **$0.003340**; paper 22 live requests **$0.013365** (the run's ledger is $0.014112 over 23 requests: one request replayed); X near B 9 live requests **$0.004714** (ledger $0.009597 over 18). Total **$0.021419** (approved estimate about $0.05, cap $0.08). The 52 recordings no test uses any more were deleted, and `bot_games.json` was recorded again for the recorded runs.

## A refused spot snaps to the nearest valid one (#505), paper re-recorded 2026-12-02

A proposal refused because its spawn or X stands on, or within 2 m of, a wall or cover, or because a new cover or wall comes within 4 m of a marker, now plays at the nearest spot that passes validation, up to 3 m away ([rule](../decisions/fix-rounds.md#a-refused-spot-snaps-to-the-nearest-valid-one-505)). The paper run's round 1 changed in its first call, so the whole run was re-recorded. The two planted maps and the proposer call replay unchanged ($0).

**Snaps in the new run:**
- Round 1: spawn B 1.45 m from wall 8 moves 0.6 m, to (57.5, 30.1), and plays as an option. Spawn A at (17, 41.5), asked twice, is still refused: its nearest valid spot is 3.3 m away.
- Round 2: two X moves 1.84 and 1.95 m from wall 13 move 0.2 and 0.1 m.
- Rounds 3 and 4: nothing refused.

So validation refusals in the paper run went 11 → 2. No snapped proposal became the approved card.

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.6 / 49.8 | 0.6 | |
| 1 spawns | Move spawn B 6.8 m right and 5.8 m down (3) | 3, 9 | 10.5 / 88.9 / 10.8 | 39.5 | 8, $0.0063 |
| 2 objective | Move X 0.3 m left and 4.4 m down (3) | 3, 9 | 54.7 / 46.0 / 54.4 | 4.7 | 10, $0.0062 |
| 3 obstacles | Add 2 full covers, 0.5 × 4 m, at (23.1, 23.5) and (23.1, 28.6) beside spawn A, shrink cover 1 to 70% (3) | 3 | 50.2 / 51.1 / 49.6 | 1.1 | 12, $0.0087 |
| 4 structure | skipped: no safe change | 3 | same | 1.1 | 10, $0.0078 |

**Before → after (paper sample):** rules 1, 2, 3 and 5 still failed after round 4 (only rule 9 fixed; rounds 1 and 2 had no safe change) → **only rule 3 fails**: an enemy from spawn B reaches a spot that sees spawn A in 3.6 s (needs 5.0 s). The play is fair (gap 1.1). Round 1's spawn B move fixes rules 1, 2 and 5 but plays far from fair. Round 2's X move brings it back near fair. Round 3's two thin full covers screen spawn A, and shrinking cover 1 fixes rule 9. This is as good as before #480 (only rule 3 failed), but the goal is still not met. Requests 39 → 40.

**Spend (live 2026-12-02):** 35 live requests, **$0.025493** (approved estimate about $0.033, cap $0.08). The run's ledger is $0.028980 over 40 requests: 5 requests of round 1's first call replayed from the earlier recording. The recordings no test uses any more were deleted, and `bot_games.json` was recorded again from scratch for the three runs and the end-to-end test.

## Four placements of the drawing (#480) and the outside-answer line (#491), all re-recorded 2026-12-02

The bots now play each map at 4 sub-cell placements and pool the rounds ([bots](../decisions/bots.md#four-placements-of-the-drawing-pooled-2026-12-02-480)), so every seeded game changed, and the proposer prompt is `fix_round` v3 (#491). Recorded together with the rest of the batch merged (#455, #448, #450, #461, #483, #459, #490, #460, #449, #482), so the changes below are not #480's alone; #455 refuses fixes that would change ground called outside, which the paper sample has.

**Why the paper run now misses the goal (checked 2026-12-02, replay only):** every proposal of rounds 1, 2 and 4 was scored again with the placements forced off (played as drawn). The refusals, the misses and the cards are the same either way, and no spawn or X move becomes a card; shares differ only on far-unfair wall options. So the new outcome comes from Luna's new answers (spawns refused by validation, X moves that fix no rule), not from the placements.

**Before → after:**
- **Paper:** only rule 3 failed after round 4 (spawn B moved, X moved, cover 1 shrunk to 60%, fair, gap 1.2) → **rules 1, 2, 3 and 5 still fail** (rounds 1 and 2 have no safe change; round 3 shrinks cover 1 to 50%, which fixes rule 9; fair, gap 1.4). Requests 36 → 39. The goal was met in neither.
- **No cover on A:** as drawn gap 36.4 → 40.6 (spawn A side 14.4 → 9.6%); goal met in round 4 either way: remove covers 4 to 6 → round 3 adds 3 low covers (gap 20.5), round 4 adds two walls of 8 and 9 m (gap 1.5). Requests 29 → 25.
- **X near B:** as drawn gap 22.8 → 33.9; goal met in round 2 either way: move spawn B 2 m up, then X 10 m left (gap 4.3) → move spawn A 1.5 m right and 1 m down (gap 10.2), then X 10.5 m left and 0.5 m up (gap 2.3). Requests 10 → 21.

| Map | Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|---|
| Paper | start | | 1, 2, 3, 5, 9 | 50.2 / 50.6 / 49.8 | 0.6 | |
| | 1, 2 | skipped: no safe change | same | same | 0.6 | 11 and 6, $0.0116 |
| | 3 | Shrink cover 1 to 50% (3) | 1, 2, 3, 5 | 51.4 / 49.1 / 51.2 | 1.4 | 12, $0.0113 |
| | 4 | skipped: no safe change | same | same | 1.4 | 10, $0.0106 |
| No cover on A | start | | none | 9.4 / 90.1 / 9.6 | 40.6 | |
| | 1, 2 | skipped: no safe change | none | same | 40.6 | 6 and 9, $0.0102 |
| | 3 | Add 2 low covers 1.6 m near spawn A and one 2 m near X (2) | none | 29.5 / 70.5 / 29.5 | 20.5 | 7, $0.0074 |
| | 4 | Add a 9 m and an 8 m wall (2) | none | 50.0 / 51.5 / 49.3 | 1.5 | 3, $0.0042 |
| X near B | start | | none | 16.2 / 83.9 / 16.2 | 33.9 | |
| | 1 | Move spawn A 1.5 m right and 1 m down (3) | none | 39.8 / 59.6 / 40.1 | 10.2 | 12, $0.0074 |
| | 2 | Move X 10.5 m left and 0.5 m up (3) | none | 49.4 / 52.3 / 48.5 | 2.3 | 9, $0.0050 |

The end-to-end test follows the paper run: rounds 1, 2 and 4 skipped, round 3 and the two Openings fences approved; the markers stay as drawn.

**Spend (live 2026-12-02):** paper 39 requests **$0.033430**, no cover on A 25 requests **$0.021881**, X near B 21 requests **$0.012497**, proposer call 2 requests **$0.004086**; total **$0.071894** (approved about $0.07, cap $0.12). The 85 recordings no run uses any more were deleted; `bot_games.json` refreshed.

## Markers shown stable under float noise (#449, #482), paper re-recorded 2026-12-02

Rule 9's markers are shown rounded half up after a 1e-9 m snap ([rule](../decisions/rules.md)), so a few marker positions in the paper run's map text moved one 0.1 m step and round 3's first three requests changed. The two planted maps and the proposer call replay unchanged ($0).

**Before → after (paper sample):** the same run: the same cards and approvals in every round, only rule 3 fails after round 4, the play is fair (gap 1.2). Requests 37 → 36.

**Spend (live 2026-12-02):** 3 live requests, **$0.002431**. The three old recordings of those requests stay in the folder unused; `bot_games.json` refreshed for the new rounds.

## The camping-spot screen is checked (#334), paper re-recorded 2026-12-01

The map text suggests only a screen that validation accepts ([rule](../decisions/fix-rounds.md#the-camping-spot-screen-is-checked-before-it-is-suggested-334)). On the paper sample as drawn, spawn B's 11 m screen left slits at both ends and now reads "move a spawn", so the paper run's first request changed and the whole run was re-recorded, with the single proposer call (`record_fix_round`). The two planted maps replay unchanged ($0).

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.6 / 49.8 | 0.6 | |
| 1 spawns | Move spawn B 13.3 m right and 5.3 m down (1) | 3, 9 | 21.8 / 78.0 / 21.9 | 28.2 | 7, $0.0056 |
| 2 objective | Move X 0.3 m left and 2.9 m down (3) | 3, 9 | 49.8 / 49.9 / 50.0 | 0.2 | 6, $0.0043 |
| 3 obstacles | Shrink cover 1 to 60% (2) | 3 | 48.8 / 50.3 / 49.2 | 1.2 | 12, $0.0084 |
| 4 structure | skipped: no safe change | 3 | same | 1.2 | 12, $0.0073 |

**Before → after (paper sample):** rules 1, 2, 3 and 5 still fail after round 4 → **only rule 3 fails** (an enemy from spawn B reaches a spot that sees spawn A in 2.0 s), and the play is fair (gap 1.2). Round 1's spawn B move fixes rules 1, 2 and 5; its far play counts two misses, so 4 against 5 before, and round 2's X move brings it back to fair. Round 3's second card puts two full covers along the screen beside spawn A (and shrinks cover 1); the first card is approved. The goal is still not met. Requests 40 → 37.

**Spend (live 2026-12-01):** paper run 37 live requests, **$0.025738**; proposer call 2 requests, **$0.002465**; total **$0.028203**. The recordings that only the old paper run and the old proposer call used were deleted; `bot_games.json` gained the games of the new rounds and of the end-to-end test's path (rounds 1–3 and the two fences).

## A far play counts two misses (#402), paper re-recorded 2026-12-01

A play more than 15 points from 50% counts two misses, not one ([rule](../decisions/fix-rounds.md#a-play-far-from-fair-counts-as-two-misses-decided-2026-12-01-402)). The two planted maps replay unchanged (same cards, $0). The paper run's round 1 had one card, whose play was 23% for spawn A's side; with the rule it has none, so rounds 2 to 4 started from a different map and were re-recorded.

| Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|
| start | | 1, 2, 3, 5, 9 | 50.2 / 50.6 / 49.8 | 0.6 | |
| 1 spawns | skipped: no safe change | 1, 2, 3, 5, 9 | same | 0.6 | 12, $0.0076 (replayed) |
| 2 objective | skipped: no safe change | 1, 2, 3, 5, 9 | same | 0.6 | 5, $0.0055 |
| 3 obstacles | Shrink cover 1 to 50% (2) | 1, 2, 3, 5 | 51.3 / 49.1 / 51.1 | 1.3 | 11, $0.0104 |
| 4 structure | skipped: no safe change | 1, 2, 3, 5 | same | 1.3 | 10, $0.0109 |

**Before → after (paper sample):** goal met in round 4 (spawn A and X moved to far-off plays, covers added, cover 1 removed) → **the goal is not met**: rules 1, 2, 3 and 5 still fail after round 4 and the scene is built from that map with a note. Rule 9 is fixed by shrinking cover 1, and the play stays fair (gap 1.3). Every move of a spawn or X that fixes rules 1, 2 and 5 played 27 or more points from fair, and the covers and walls Luna tried in rounds 3 and 4 fixed no other rule within the 3 allowed to count as a gain. This is the trade-off the rule's decision named: no far play, at the price of an unfinished map. Requests 34 → 38.

**Spend (live 2026-12-01):** 26 live requests, **$0.026737** (round 1's 12 requests replayed); run ledger $0.034361 with them. The 22 recordings that only the old paper run used were deleted; `bot_games.json` gained the games of the new rounds and of the end-to-end test's path (round 3 and the two fences).

**Re-recorded for #419 (live 2026-12-01):** rule 9 reads the fenced maps of round 4 differently, so its prompts changed: 8 live requests, **$0.009406** (rounds 1–3 replayed). Same outcome, the same cards and approvals; run ledger $0.035531 over 40 requests. 6 recordings the run no longer uses are removed.

## Bots that play for X (#358), re-recorded 2026-11-30

Same prompt (v2) and ranking; the bots now fight slower with distance, take 4 hits and play rounds of about 20 s ([playing for X](../decisions/bots.md#playing-for-x-slower-fights-the-anchor-retakes-x-2026-11-30-358-confirmed-by-the-user)). Every bot number in Luna's map text changed, so all three runs were re-recorded.

| Map | Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|---|
| Paper sample | start | | 1, 2, 3, 5, 9 | 50.2 / 50.6 / 49.8 | 0.6 | |
| | 1 spawns | Move spawn A 5.1 m left and 8.1 m down (3) | 3, 5, 9 | 23.1 / 77.4 / 22.9 | 27.4 | 12, $0.0076 |
| | 2 objective | Move X 11.3 m left and 5.4 m down (3) | 3, 9 | 81.2 / 17.5 / 81.9 | 32.5 | 6, $0.0039 |
| | 3 obstacles | Full covers 0.9 x 0.6 m at (15.6, 29.8) near spawn A and 1.5 x 4.8 m at (41.8, 19.6) near spawn B, a low cover 2 x 1 m at (40, 34) near X (3) | 9 | 50.0 / 47.5 / 51.2 | 2.5 | 10, $0.0103 |
| | 4 structure | Remove cover 1 (2) | none | 50.9 / 49.0 / 50.9 | 1.0 | 6, $0.0025 |
| No cover on A's side | start | | none | 13.6 / 84.8 / 14.4 | 36.4 | |
| | 1 spawns | Move spawn B 2 m right and 1 m down (1) | none | 19.4 / 80.6 / 19.4 | 30.6 | 6, $0.0054 |
| | 2 objective | skipped: no safe change | none | same | 30.6 | 7, $0.0051 |
| | 3 obstacles | skipped: no safe change | none | same | 30.6 | 8, $0.0063 |
| | 4 structure | Remove covers 4, 5 and 6, on B's side (3) | none | 53.6 / 45.8 / 53.9 | 4.2 | 8, $0.0062 |
| X closer to B | start | | none | 28.6 / 72.8 / 27.9 | 22.8 | |
| | 1 spawns | Move spawn B 2 m up (3) | none | 45.5 / 56.6 / 44.5 | 6.6 | 7, $0.0059 |
| | 2 objective | Move X 10 m left (3) | none | 45.7 / 53.1 / 46.3 | 4.3 | 3, $0.0022 |

**Before → after (bots of #357 → playing for X)**
- Paper sample: goal met in round 4 both times. Before: spawn B moved, round 2 skipped, cover 1 shrunk, a wall in place of wall 16. Now: spawn A and X move (they fix rules 1, 2 and 5 but make the play unfair, 23% and then 82% for spawn A's side, because fewer failing rules rank before fairness), round 3's covers fix rule 3 and bring the play back to fair, and removing cover 1 fixes rule 9. No wall changes.
- No cover on A's side: start gap 33.7 → 36.4; fair in round 3 with two low covers on A's side → fair in round 4 by removing three of B's covers (gap 4.2; the objective and obstacle rounds found no safe change).
- X closer to B: fair after round 2 both times (gap 1.6 → 4.3), now by moving spawn B and X instead of spawn A and X.
- Requests 65 → 73. `bot_games.json` refreshed: 250 games, none capped (no option of these runs reached the tick cap).

**Spend (live 2026-11-30):** paper $0.0203 plus $0.0040 for a first attempt that crashed after 6 requests (the recordings were kept and replayed); no cover $0.0229; X closer $0.0059 for round 1 (stopped by the record script's old cap) and $0.0022 for round 2; total about **$0.055**. The 64 recordings that only the old runs used were deleted.

## Before: playtest and re-test at 4000 rounds per side (#323)

Same prompt (v2) and ranking; the playtest stage and the fix round's re-test now play 4000 rounds per side instead of 1000 ([round counts](../decisions/bots.md#round-counts-4000-per-side-for-a-verdict-2026-11-27-323)). The bots' numbers feed Luna's map text, so every request changed and Luna's answers differ too: the runs below are not the v2 answers re-scored.

| Map | Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|---|
| Paper sample | start | | 1, 2, 3, 5, 9 | 52.9 / 49.1 / 51.9 | 2.9 | |
| | 1 spawns | Move spawn B 6.3 m right and 5.3 m down (3) | 3, 9 | 48.9 / 50.6 / 49.1 | 1.1 | 7, $0.0057 |
| | 2 objective | skipped: no safe change | 3, 9 | same | 1.1 | 7, $0.0055 |
| | 3 obstacles | Shrink cover 1 to 70% (2; 1 since #325) | 3 | 50.1 / 52.0 / 49.0 | 2.0 | 10, $0.0075 |
| | 4 structure | Add a 6.2 m wall at (23.1, 25.5), 5 m from spawn A, remove wall 16 (2) | none | 50.8 / 48.7 / 51.1 | 1.3 | 8, $0.0065 |
| No cover on A's side | start | | none | 16.3 / 82.7 / 16.8 | 33.7 | |
| | 1 spawns | Move spawn B 2.5 m right and 1 m down (2) | none | 31.6 / 67.8 / 31.9 | 18.4 | 6, $0.0060 |
| | 2 objective | skipped: no safe change | none | same | 18.4 | 10, $0.0063 |
| | 3 obstacles | Two low covers on A's side, 1.3 x 1.3 m at (14, 29) and 1.6 x 1.6 m at (14, 35) (1) | none | 47.0 / 52.0 / 47.5 | 3.0 | 2, $0.0022 |
| X closer to B (since #357) | start | | none | 26.6 / 74.3 / 26.2 | 24.3 | |
| | 1 spawns | Move spawn A 1 m down (2) | none | 31.2 / 69.7 / 30.7 | 19.7 | 9, $0.0067 |
| | 2 objective | Move X 11.5 m left and 2.5 m up (3) | none | 49.3 / 51.6 / 48.9 | 1.6 | 5, $0.0025 |

**Before → after (v2 at 1000 → 4000 rounds per side)**
- Paper sample: rule 9 failed to the end (gap 3.0, scene with a note) → goal met in round 4 (every must rule passes, gap 1.3). Round 3 fixes rule 9 by shrinking cover 1; round 4 fixes rule 3 (spawn camping) with a 6.2 m wall near spawn A in place of wall 16. Round 1's card played 44.2% as laid out after approval in v2 → 48.9%.
- No cover on A's side: gap 34.7 → 6.1, not fair (56.1% as laid out) → 33.7 → 3.0, goal met in round 3 with two low covers on A's side; no round 4.
- X closer to B: fair after round 2 both times (gap 1.8 → 1.0).
- Requests 87 → 65.

**Since #325** (a failing must rule may not get worse): no model request changed (no Luna re-record, $0). Paper round 3 shows 1 card instead of 2: two full covers near spawn A are refused, as rule 9 would go from 1 to 2 narrow passages. Another option reaches round 3's re-test, so one bot game was added to `bot_games.json`; nothing else changes.

**Since #357** (on X needs sight of X, leaving X drops the hold clock): X closer to B ends some rounds by capture, so its numbers moved and its requests changed; X closer was re-recorded (14 new requests, **$0.009185** live on 2026-11-30), paper and no cover replay unchanged ($0). Before → after: start gap 24.9 → 24.3; round 1 Move spawn B 2 m left (3 cards), gap 12.5 → Move spawn A 1 m down (2 cards), gap 19.7; round 2 Move X 11.8 m left and 1.8 m up, gap 1.0 → Move X 11.5 m left and 2.5 m up (3 cards), gap 1.6, fair. Requests 15 → 14. The recordings only the old X closer run used were deleted.

**Since #416** (the map grows at fully open sides): no model request changed, all three runs replay ($0); `bot_games.json` refreshed for the new code. A first rule that grew any side a marker faced over open ground changed the paper run's round 1 (Luna's tries of spawn A above the box and inside the open top-left grew the map); its re-record ($0.030994, 35 live requests) no longer met the goal and was discarded.

**Spend (live 2026-11-28):** paper $0.025130 (32 requests); no cover $0.014481 (18); X closer $0.011312 (15); total **$0.050923**. The v2 recordings that only the old runs used were deleted.

## Before: prompt v2 and fairness in the ranking (#309), 1000 rounds per side

Prompt v2 says the clearance is to the wall face and how to fix spawn camping and one-sided cover; the map text gives the camping spots with a screen near the spawn and the cover by side ([map description](../decisions/fix-map-description.md)). Ranking counts an unfair play as one more failing rule ([fix rounds](../decisions/fix-rounds.md#fairness-counts-as-one-failing-rule-decided-2026-11-27-309)).

| Map | Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|---|
| Paper sample | start | | 1, 2, 3, 5, 9 | 53.9 / 48.8 / 52.5 | 3.9 | |
| | 1 spawns | Move spawn B 13.3 m right and 4.3 m down (1) | 3, 9 | 44.2 / 50.6 / 46.8 | 5.8 | 12, $0.0079 |
| | 2 objective | Move X 0.8 m right and 0.1 m up (3) | 3, 9 | 48.4 / 51.5 / 48.5 | 1.6 | 7, $0.0057 |
| | 3 obstacles | Add a full cover 0.5 x 5.8 m at (22.5, 25.9), 4.4 m from spawn A (3) | 9 | 47.5 / 53.0 / 47.3 | 3.0 | 10, $0.0061 |
| | 4 structure | skipped: no safe change | 9 | same | 3.0 | 10, $0.0102 |
| No cover on A's side | start | | none | 15.3 / 82.9 / 16.2 | 34.7 | |
| | 1 spawns | Move spawn B 2.5 m right and 1 m down (1) | none | 32.1 / 68.3 / 31.9 | 18.3 | 6, $0.0046 |
| | 2 objective | skipped: no safe change | none | same | 18.3 | 9, $0.0055 |
| | 3 obstacles | Three low covers 2 x 2 m on A's side, at (14, 5), (19, 11) and (14, 29) (3) | none | 56.1 / 46.9 / 54.6 | 6.1 | 9, $0.0072 |
| | 4 structure | skipped: no safe change | none | same | 6.1 | 7, $0.0085 |
| X closer to B | start | | none | 25.3 / 74.2 / 25.6 | 24.7 | |
| | 1 spawns | Move spawn B 2 m up (2) | none | 30.3 / 67.4 / 31.5 | 19.7 | 10, $0.0073 |
| | 2 objective | Move X 11 m left and 2 m up (3) | none | 51.0 / 48.2 / 51.4 | 1.8 | 7, $0.0042 |

**Before → after (v1 → v2)**
- Paper sample: rule 3 (spawn camping) failed to the end, and round 4 added a wall → fixed in round 3 by a full cover along the screen the map text gives, no wall changed. Rule 9 is left instead: the original 1.7 m passage stays, and the new cover makes a 1.3 m one beside wall 17, which validation allowed because rule 9 already failed (follow-up: no-regression should refuse a failing rule that gets worse). Gap 1.4 → 3.0, fair both times.
- No cover on A's side: gap 34.7 → 10.1 with a full cover and an 11.4 m wall → 34.7 → 6.1 with three low covers mirrored from B's side in round 3 and no wall; team A 56.1% as laid out, so not fair yet.
- X closer to B: fair after round 2 both times (gap 3.5 → 1.8).
- Clearance: 15 v1 requests carried a refusal for a moved spawn too close to a wall (21 of them "1.8 m from wall 4") → none in v2.

**Spend (v2, live 2026-11-27):** one proposer call (`record_fix_round 1`) $0.003100; paper $0.029823 (39 requests); no cover $0.025772 (31); X closer $0.011521 (17); total **$0.070216**. The v1 recordings were deleted.

## Before: prompt v1 (first recordings)

| Map | Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|---|
| Paper sample | start | | 1, 2, 3, 5, 9 | 53.9 / 48.8 / 52.5 | 3.9 | |
| | 1 spawns | Move spawn B 10.3 m right and 5.3 m down (3) | 3, 9 | 48.3 / 48.6 / 49.9 | 1.7 | 9, $0.0049 |
| | 2 objective | skipped: no safe change | 3, 9 | 48.3 / 48.6 / 49.9 | 1.7 | 9, $0.0057 |
| | 3 obstacles | Add a low cover 2 x 2 m, shrink cover 1 to 50% (3) | 3 | 44.1 / 52.1 / 46.0 | 5.9 | 8, $0.0069 |
| | 4 structure | Add a 4.8 m wall (3) | 3 | 51.4 / 51.4 / 50.0 | 1.4 | 9, $0.0084 |
| No cover on A's side (60 × 40 m) | start | | none | 15.3 / 82.9 / 16.2 | 34.7 | |
| | 1 spawns | skipped: no safe change | none | same | 34.7 | 6, $0.0044 |
| | 2 objective | skipped: no safe change | none | same | 34.7 | 6, $0.0043 |
| | 3 obstacles | Add a full cover 2.4 x 2.4 m (1) | none | 22.7 / 76.5 / 23.1 | 27.3 | 9, $0.0055 |
| | 4 structure | Add a 11.4 m wall (1) | none | 39.9 / 59.0 / 40.4 | 10.1 | 9, $0.0080 |
| X closer to B (60 × 40 m) | start | | none | 25.3 / 74.2 / 25.6 | 24.7 | |
| | 1 spawns | Move spawn B 1 m left and 3 m up (3) | none | 34.9 / 68.1 / 33.4 | 18.1 | 12, $0.0066 |
| | 2 objective | Move X 10.5 m left and 3 m up (2) | none | 53.5 / 49.9 / 51.8 | 3.5 | 7, $0.0047 |

**Spend (v1).** First recording (re-playing the map after a skip, which the graph no longer does): paper $0.022569, no cover $0.021473, X closer $0.011286, total $0.055328. Re-recorded through the graph, only the requests that changed: paper rounds 3–4 $0.015341, no cover rounds 2–3 $0.009806 and round 4 $0.008025, X closer $0 (unchanged), total $0.033172. All recordings: **$0.088500**.

**Results (v1)**
- Paper sample: round 1 hides the spawns from each other (rules 1, 2, 5 fixed), the play stays fair and no wall changes. Round 3 fixes rule 9 without a wall but leaves team A at 44.1% as laid out. The card's re-test had it fair (52.1%, gap 3.5); the playtest after approval did not ([ranking](../decisions/fix-rounds.md#fairness-counts-as-one-failing-rule-decided-2026-11-27-309)). Round 4 adds a wall and makes it fair again; rule 3 (spawn camping) still fails, so the scene is built with the note.
- X closer to B: fair after round 2, by moving X 11 m towards the middle.
- No cover on A's side: nothing in rounds 1–2; much fairer by the end (gap 34.7 → 10.1, team A 15% → 40% as laid out) from a full cover in round 3 and an 11.4 m wall in round 4, each the round's only card. Not fair yet; the planted cause (low cover only on B's side) was never addressed directly, e.g. with low cover for A.

**What Luna did that surprised us (v1; fixed by #309 where marked)**
- Spawns moved to exactly 2 m from a wall's centre line, so 1.8 m from its face: refused by the 2 m clearance (the first recording's three proposals failed this check too). Fixed: the prompt says 2.2 m from a wall's listed line.
- On the cover map it tried spawn moves of 1–2 m and X moves along the centre line, which change little when cover decides the play.
- Call 2 sometimes repeats a proposal from call 1; the bots don't play the same layout twice.
- A card's label didn't say where a new cover goes (first recording: two round 3 cards with the same label). Fixed: it gives the centre and the nearest spawn or X.

The planted maps are `backend/tests/fixtures/planted-*.layout.json`. On the cover map the four low covers at x = 46 m, near spawn B, decide: without them the gap is 3.0 (fair), without the four at x = 41 m it stays 34.8. Removing covers 2, 3 and 6 alone gives 14.7 (round 1 seeds, measured with the bots only). Replay: part of the default run (`scripts/test.sh`, about 22 s for the three: the bots' games are read from `backend/tests/fixtures/bot_games.json` and replayed only while the bots' code is unchanged, see [CI](../decisions/ci.md)). Recording: `MODEL_MODE=record uv run python -m tests.record_fix_runs <map> <spent so far> [cap]` (in `backend/`; the graph with the real stages and placeholder scene files; requests already recorded are replayed, so a rerun pays only for new ones).

**End to end.** `backend/tests/test_end_to_end_fix_rounds.py` runs the paper sample through the API (`POST /runs` with the paper layout, check, playtest, four rounds answered with the best card or skip, scene) on the #323 recordings: `scripts/test.sh tests/test_end_to_end_fix_rounds.py`. It starts from the fixture layout, not an upload: the recorded reader output is a different map (13 walls and 4 covers, the fixture has 23 and 2), so its Luna requests were never recorded; upload to scene without fix rounds is `test_end_to_end.py`.
