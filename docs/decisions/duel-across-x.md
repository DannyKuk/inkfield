# No long duel across X (#634)

**Built (2026-12-04), confirmed by the user on 2026-12-04:** a second check inside rule 8, pass at 2 m or less, suggest, no upper edge, main way only. Success means the far duel is gone and fights move to X; the top-2 kill-spot share may stay high. Measured with bots only, no model calls. How rule 8 reports its two checks: [Built](#built).

**Short version:**

- **The rule:** the two teams' ways to X must not see each other across X from far away. Fails when both teams walk 3 m or more of their way to X in view of the other team's way, on a clear line of at least **22 m** that passes within **8 m of X**. A suggestion.
- **"Way to X" is all the ground of the shortest walks**, not one line: every spot on a walk at most 1 m longer than the shortest. One line moves when a cover goes down; the ground doesn't. So a cover that only moves the duel by 2 m still fails: the 2 × 2 m cover on whiteboard-round-3 takes the view from 14 m to 10 m, and the duel goes on (69 % of kills).
- **Every sample map but paper fails.** On whiteboard-round-3, whiteboard-sketch and arena the bots agree: their two busiest kill spots are one duel, shot from 32–37 m. On digital the two busiest spots (63 % of kills) are also one duel across X, but shot from 21 m, just under the 22 m edge; the rule fails it on its longer lines (up to 30 m). Paper's spawns see each other, which is rule 2's case.
- **What the bots show:** on 17 changed copies of whiteboard-round-3, 4 of the 5 that pass end the far duel (0–1 % of kills shot far across X, against 53–99 % on the copies that fail outright; the fifth, a spawn move, keeps 35 % on B's second way) and move the fight to X (40–77 % of kills within 8 m of X, against 17 % as drawn). **They don't spread the kills:** the top 2 spots hold 60–83 % (64 % as drawn). The duel becomes a close fight at X.
- **What fixes it:** a full screen (mostly 1 × 8 or 2 × 6 m) a few metres east of X (74 of 2138 tried covers), one spawn move of 8.5 m, or closing a corridor. No X move within 6 m does.

## The rule

- **Way to X (route ground):** for each spawn, every walkable spot on `map_grid` with walk from the spawn + walk to X ≤ the shortest walk + **1 m**. Rules 6–8 use one shortest walk, but in open ground many walks are equally short, and code picks one of them by tie-breaking. On whiteboard-round-3 the rules' route and the bots' rush lane run 5 m apart east of X. The 1 m allows for the grid's rounding.
- **Approach:** that ground more than **10 m** (straight line) from its spawn and more than **8 m** from X. Near the spawn is for rules 2 and 3, and X's own 8 m is where fights should happen (rule 4's distance, and the bots' "near X").
- **Duel line:** a clear line between a spot of A's approach and a spot of B's approach, at least **22 m** long, that passes within **8 m of X** (across X). Walls and full covers block it. Low cover doesn't, as in rules 2, 5 and 8.
- **Value:** for each team, the metres of its walk to X (walk from spawn, in 1 m steps) where some spot of its ground is on a duel line. The smaller of the two counts. A line seen from one end is seen from the other, so both are 0 or both are more.
- **Verdict:** passes at **2 m or less** (grid noise: one or two steps), fails at 3 m or more. A spawn with no approach (way to X under ~18 m) has nothing to judge and passes.
- **Kind:** suggest. Location: the two stretches (A's and B's spots on a duel line) and the longest line.
- **Text, failing:** "Both teams' ways to X see each other across X from 22 m or more (A for 14 m of its walk, B for 14 m, longest line 40 m). Fights start there, far from X. Hide one way from the other near X, with a full cover or a wall."
- **Text, passing:** "The two ways to X don't see each other across X from far away."
- **Config:** `slack_m = 1`, `spawn_zone_m = 10`, `x_zone_m = 8`, `min_line_m = 22`, `across_m = 8`, `max_view_m = 2`.

**Why 22 m:** a bot's hit chance falls to its floor (6 % a tick) at 22 m (`0.7 × e^(−d/9)`), so from there on a duel is a slow trade that pins both teams where they first saw each other. Engaged bots stop walking, so the first sight decides where the kills happen. Any lower edge from 20 to 25 m gives the same verdict on the sample maps and #628's copies.

**No upper edge.** A 45 m duel across X is the same pattern. Rule 8 also fails lines over 40 m, from anywhere along the routes. The two can fail on the same map, each with its own text.

## Why a breadth and not one pair

A first try measured the first pair that sees each other when both teams walk the shortest route at the same pace. It was too fragile:

- On whiteboard-round-3 it read 11 m or 32 m, depending on whether one team may run 3 m ahead.
- On the 2 × 2 m cover copy it read 11, 20 or 29 m, depending on how wide a lane it allowed. The bots duel at 29 m there.
- A cover that hides that one pair "fixes" it, which is exactly the fake fix the issue warns about.

Counting the whole view over the route ground is steadier. A fix has to cut every far line between the two approaches, not one. Across all 28 maps here (cases, samples, copies), slack 0.5 or 2 m, a lower edge of 20 or 25 m, "across" at 6 m, or zones of 8 m (spawn) and 6 m (X) change no verdict of a map at 6 m or more, or of the two screens at 0 m. Only maps within a few metres of the 2 m line flip: slack 2 m fails the spawn move and the closed corridor (5 and 4 m), slack 0.5 m passes three screens that leave 3–5 m, and a 20 m edge fails the screen that leaves 2 m.

## What a fix may do

- **Any round may fix it:** move a spawn, move X, add or move cover, change walls. The view is measured again from scratch on the changed map. There is no "the spots moved, so it's fixed".
- **What works on whiteboard-round-3** (single changes, scored without bots):
  - **X moved up to 6 m** in 1 m steps: 112 placements, none passes (6–15 m).
  - **One spawn moved up to 6 m** in x and y (2 m steps): 83, one passes. Spawn B moved 6 m left and 6 m up, so its way runs west of its wall and reaches X from the north.
  - **A wall end extended by 1–8 m:** 168, two pass. B's wall extended 6 or 8 m, which closes its corridor, and B walks 7 m further.
  - **One full cover** (1 × 4 to 8 × 1 m, every 1 m, where it crosses a duel line): 2138, 55 pass at 0 m and 74 at 2 m or less. Almost all are a screen of 1 × 8 or 2 × 6 m, 4–14 m east of X (10 sit 3–5 m west of it); 32 of them leave both walks within 1.5 m of their length, the rest close B's corridor. No 2 × 2 m cover passes (best 10 m).
- **A sharp edge:** a 1 × 4 m screen at (45, 30) passes at 0 m, and the same screen 1 m higher reads 7 m. That is the real geometry (lines open past its end), but it means a fix can sit right at the edge (#647's "borderline" question).

## How it fits with the other rules

- **Rule 8 (lines over 40 m)** fails on every sample map already. Its longest line usually points the same way as the duel (whiteboard-round-3: 47.6 m from A's wall end east past B's corridor), so fixing one often fixes the other: the three passing screens also pass rule 8. Rule 8 can't see a duel under 40 m, and the duel rule doesn't see a long line that no enemy uses.
- **Rule 6 and #628's separate-routes draft** are about how many ways there are. This rule is about what the main way sees. Whiteboard-round-3 passes both and fails this one.
- **Rules 2, 3 and 5** cover the spawns. That is why the 10 m around each spawn is left out.
- **Rule 11 (timing)** is untouched. The rule doesn't use timing: a team that walks faster still sees the other way.

## Cases

Expected was set before running this rule. For the sample maps and #628's copies it comes from where the bots' kills were in #628 (top spots and who shot them from where). Value: the smaller of A's and B's metres in view; "longest" is the longest duel line.

| # | Map | Expected | A / B in view | Longest | Result |
|---|---|---|---|---|---|
| 1 | Open field 80 × 40 m, spawns 70 m apart, X in the middle | fail | 17 / 18 m | 49.5 m | fail |
| 2 | One 4 m corridor from spawn to spawn through X | fail | 17 / 18 m | 49.5 m | fail |
| 3 | Same corridor, X in a room off it (door at the middle): the corridor's lines pass 12 m from X | pass | 0 / 0 | — | pass |
| 4 | Open field, a full 4 × 10 m block 6 m each side of X | unsure | 22 / 22 m | 53.5 m | fail: lines past the blocks' ends pass 7 m from X |
| 5 | Same with low blocks (they block walking, not sight) | fail | 22 / 22 m | 54.8 m | fail |
| 6 | Open field, one 2 × 2 m full cover 6 m east of X | fail | 17 / 19 m | 50.1 m | fail |
| 7 | Open field, spawns 18 m from X | pass (nothing outside the zones) | — | — | pass |
| 8 | whiteboard-round-3 | fail (65 % of kills are this duel) | 14 / 14 m | 39.5 m | fail |
| 9 | whiteboard-sketch | fail (top spots: a 32.5 m duel) | 11 / 17 m | 38.8 m | fail |
| 10 | arena | fail (top spots: a 37 m duel) | 12 / 20 m | 43.0 m | fail |
| 11 | digital-sketch | unsure (top spots 20 m apart) | 11 / 8 m | 30.3 m | fail (the bots' top spots are a 21 m duel across X) |
| 12 | paper-sketch | pass here, rule 2's case (spawns see each other at 29 m) | 0 / — (B walks 12 m) | — | pass |
| 13 | one-lane copy | fail | 14 / 14 m | 39.5 m | fail |
| 14 | two-lanes copy | fail (B's rushers still die at their wall end, shot from 32 m) | 14 / 14 m | 36.8 m | fail |
| 15 | duel-blocked copy (2 × 2 m full cover on the line) | fail (spots moved 2 m) | 14 / 10 m | 35.4 m | fail |

Rows 1–7 are 80 × 40 m maps with spawns at (5, 20) and (75, 20) and X at (40, 20), unless the row says otherwise. Rows 3 and 7 pass for different reasons: in 3 the lines don't pass X; in 7 there is no approach to judge.

## Bot evidence

17 copies of whiteboard-round-3 plus the map as drawn: one change each, except #628's one-lane and two-lanes copies, which change two walls. Each runs 5 seeds (0–4), 1000 rounds a side, at the 4 placements. Numbers are the mean over the 5 seeds, with the range in brackets. The seeds agree within 2 points on most copies and within 4–7 points on three screen copies (top 2), so only differences larger than that count. The 11-point swings in the [jitter spike](../spikes/2026-12-x-jitter/README.md) came from moving X, not from the seed.

- **Far across X:** the share of kills shot from 22 m or more, with X within 8 m of the line between killer and victim and both more than 8 m from X.
- **Near X:** the share of kills within 8 m of X.
- **Top 2:** the share of kills in the two busiest 4 m circles.

| Copy | View (m) | Rule | Far across X | Near X | Top 2 | Spawn A side wins |
|---|---|---|---|---|---|---|
| As drawn | 14 | fail | 74.0 (73.7–74.3) | 16.7 (16.6–16.8) | 64.4 (63.9–64.7) | 54.1 |
| One lane | 14 | fail | 98.6 (98.4–98.8) | 0.7 (0.5–0.8) | 79.4 (78.9–80.2) | 56.3 |
| Two lanes | 14 | fail | 63.4 (63.1–63.7) | 23.1 (23.0–23.3) | 66.3 (65.8–66.6) | 51.6 |
| 2 × 2 m cover on the line | 10 | fail | 68.9 (68.4–69.6) | 18.7 (18.5–19.0) | 63.4 (63.3–63.6) | 57.4 |
| B's wall +3 m | 9 | fail | 69.7 (69.4–69.9) | 17.0 (16.9–17.1) | 65.4 (65.2–65.6) | 59.4 |
| Spawn B −6, +4 m | 7 | fail | 59.4 (58.8–60.0) | 16.7 (16.6–16.8) | 65.0 (64.8–65.1) | 42.7 |
| X +6, −4 m | 6 | fail | 60.2 (60.1–60.3) | 24.3 (24.0–24.6) | 72.5 (72.2–72.9) | 13.7 |
| Spawn A +6, −6 m | 6 | fail | 52.8 (52.5–53.3) | 32.9 (32.6–33.1) | 65.9 (65.7–66.2) | 68.4 |
| 1 × 4 m screen at (45, 29) | 7 | fail | 9.3 (9.2–9.5) | 56.2 (55.6–56.8) | 60.8 (58.9–63.2) | 58.1 |
| 1 × 4 m screen at (46, 29) | 5 | fail | 7.7 (7.6–7.7) | 61.8 (61.5–62.3) | 62.4 (61.8–63.6) | 56.6 |
| 2 × 6 m screen at (46, 28) | 4 | fail | 8.7 (8.6–9.0) | 54.2 (53.7–54.9) | 59.1 (57.1–61.1) | 51.6 |
| 1 × 4 m screen at (47, 29) | 3 | fail | 7.7 (7.6–7.9) | 63.3 (63.0–63.5) | 66.0 (63.9–70.5) | 58.2 |
| 2 × 6 m screen at (49, 30) | 2 | pass | 0.0 (0.0–0.0) | 56.3 (56.0–56.8) | 82.9 (82.3–83.7) | 52.7 |
| 2 × 6 m screen at (48, 30) | 0 | pass | 0.0 (0.0–0.0) | 69.3 (68.8–69.7) | 81.1 (80.6–81.3) | 53.7 |
| 1 × 4 m screen at (45, 30) | 0 | pass | 0.1 (0.0–0.1) | 67.7 (67.5–67.9) | 71.0 (70.9–71.1) | 66.7 |
| B's wall +6 m (closes its corridor) | 0 | pass | 1.2 (1.0–1.3) | 76.6 (75.9–76.8) | 68.9 (68.5–69.6) | 72.3 |
| Spawn B −6, −6 m | 0 | pass | 35.2 (34.4–35.7) | 39.7 (39.0–40.8) | 59.6 (59.3–60.0) | 52.8 |

The other rules give the same results as on the map as drawn (rules 8 and 9 fail), except: rule 8 passes with the three passing screens; rule 11 (timing) fails on spawn A +6, −6, spawn B −6, +4, X +6, −4 and the closed corridor; rule 7 also fails on X +6, −4. The win rate is not this rule's goal; some passing copies are one-sided (66.7 %, 72.3 %).

**The sample maps** (same runs; not comparable with the table above, as two are one-sided and each is its own map):

| Map | View (m) | Rule | Far across X | Near X | Top 2 | Spawn A side wins |
|---|---|---|---|---|---|---|
| whiteboard-sketch | 11 | fail | 54.8 (54.5–55.1) | 15.4 (15.1–15.7) | 66.1 (65.7–66.4) | 75.1 |
| arena | 12 | fail | 70.7 (70.3–71.1) | 7.7 (7.4–7.9) | 72.2 (72.2–72.3) | 73.3 |
| digital-sketch | 8 | fail | 20.4 (19.8–20.8) | 1.8 (1.6–1.9) | 62.8 (62.6–63.0) | 48.6 |
| paper-sketch | 0 | pass (rule 2 fails: the spawns see each other) | 0.0 | 0.0 | 100.0 | 49.8 |

Digital's two busiest spots are one duel across X at a median of 21 m, so the bots only partly agree with the rule there: it is the same pattern, just under the 22 m edge the bots' count uses. Paper passes this rule, yet every kill falls at the two spawn ends: rule 2 owns that map.

**What it says:**

- **The rule finds the duel the bots fight.** Every copy that fails with no screen near X keeps 53–99 % of its kills far across X. Every passing copy but one has 0–1 %. On the 2 × 2 m cover copy the spots the rule still counts are where the bots die (B at (54.0, 28.9), A at (27.4, 31.1)).
- **Passing moves the fight to X:** 40–77 % of kills near X, against 17 % as drawn and 1–33 % on the copies that fail outright.
- **Passing does not spread the kills.** Top 2 is 60–83 % against 64 % as drawn. The rushers now meet at close range on either side of X (around (34, 28) and (44, 29)), and those two spots take most kills. Kill spread is not what this rule improves.
- **Small leftover views (3–7 m) from a screen** keep only 8–9 % far across X: for the bots that is mostly broken already. The rule still fails them. Whether a player would use the gap the bots miss is a guess, not measured. That is the cost of the strict 2 m line (question 2).
- **Spawn B −6, −6 passes but still has 35 % far across X:** B's flank, anchor and support bots keep using the old corridor, which is now B's second way. This rule looks at the main way only (question 4).

## Choices (user's answers, 2026-12-04)

1. **Part of rule 8**, not a new rule 13. It is about what you can see, and rule 8's fixes (screens) fix it. Which recordings miss is measured offline before any paid re-record.
2. **Pass at 2 m or less.** A cover that only moves the duel still fails.
3. **No upper edge.** A map can fail rule 8's long-line check and this check on the same line, each with its own text.
4. **Main way only** for now. Second ways need #628's rule first (the spawn B move passes while B's flankers keep the old corridor).
5. **Suggest.** Passing moves fights to X but neither spreads them nor makes a map fair, and every sample map but paper fails today.

## Built

Code: `app/rules/duel.py` (the measure), called by rule 8 (`rule_sightlines.py`); config `[sightlines.duel]` in `config/rules.toml`; tests `test_rules_duel.py` (every case row above, the five sample maps, #628's three copies and four screen copies built in the test).

**How rule 8 reports two checks (decided while building):**

- **Passes only if both pass.** Still a suggestion.
- **The explanation names whichever fails, both if both:** the long-line sentence first, then the duel sentence. A map that fails only the long line reads exactly as before. Passing, both passing sentences.
- **The number stays the longest line** (metres, against 40 m), whichever check fails. Every reader of rule 8's number compares it before and after a fix and calls it the longest sight line (the fix cards, the `rule_check` tool's "was"), so it must not switch meaning between two maps. The duel's metres are in the sentence.
- **The place:** the long line's two ends, as before, unless only the duel fails; then the longest duel line (A's end first). The map and the fix cards draw two points as a dashed line, so the place stays two points (confirmed by the user 2026-12-04). The two stretches are in the measure (`Duel.stretches`, one spot per metre in view) but not in the result: three or more points would be drawn as a badge each, and the cards' sight-line lane needs exactly two.

**What the fix agent sees:** the map text shows rule 8's number and place but no explanation, as for every rule. The `rule_check` tool's reply gives the explanation, cut at **300** characters (was 200, where the duel sentence's 219 characters lost its advice; raised on the user's decision 2026-12-04). A map that fails only the duel gets the sentence whole. A map that fails both gets the long-line sentence first and the duel sentence cut by its last 8 characters (the reply ends "...with a full cover or...", for "...or a wall."); on the sample maps the pair is 304–305 characters. The cut applies to every error the tools send back. The change alters the recorded `rule_check` replies, so those runs are re-recorded with the duel rule's. Re-recorded 2026-12-04 for $0.0433 (paper, no cover on A, X near B; see [fix-runs](../evals/fix-runs.md)).

**Spots every 0.5 m (every route-ground cell), not 1 m.** At 1 m the values moved by up to 2 m and flipped two screen copies (3 → 2 m and 4 → 2 m). At 0.5 m the built check gives exactly the prototype's numbers on all 28 maps. It is fast enough: only lines that add a metre of walk to a team are tested for sight, all at once with numpy, and blocked lines drop out as soon as one wall blocks them.

**Speed:** the duel check adds 0 to 6 ms to a whole check, which stays far inside its 200 ms budget.

| Map | Duel check | Whole check, without → with it |
|---|---|---|
| whiteboard-round-3 | 6 ms | 50 → 53 ms |
| whiteboard-sketch | 7 ms | 32 → 38 ms |
| arena | 9 ms | 35 → 41 ms |
| digital-sketch | 3 ms | 29 → 31 ms |
| paper-sketch | 2 ms | 50 → 50 ms |
| busy random map, 100 / 150 walls (rule 8 alone) | 14 / 26 ms | rule 8 11 → 26 ms / 22 → 49 ms |
| the band map at the size caps (wall clock) | about 1.1 s | 13.6 → 14.5 s on main with #647 (the cap test's limit is now 20 s) |

CPU time, best of 5, under the machine-wide test lock; the 28 case maps take 2 to 20 ms. The rules now share the walk fields from both spawns and X (rule 4 used to build the same three), and pair sight drops a line as soon as one blocker hides it. The band map is the slow case: 3,206 × 10,676 approach spots, 296,000 lines across X, 163,000 tested. Rule 8's busy-map speed limits went from 4× and 8× to 8× and 14× the reference workload to cover both checks. The cap test's limit went from 15 s to 20 s (1.35× the 14.5 s band time) so a busy machine doesn't fail it.

**Big open maps:** the route ground in open ground is wide when X is off the line between the spawns (the 8-move grid has many equally short walks). An empty 250 × 250 m field with X off that line has 15,900 spots per team and 17.4 million lines across X; its whole check takes about 3.6 s. The lines are measured and tested a few rows at a time and never held all at once (peak memory 140 MB, was 1.1 GB when they were), with the same values. An 80 × 60 m field like it checks in 70 ms.

**One earlier test changed its expectation:** a 5 m tilted corridor with two half-walls across it (doors on opposite sides) used to pass rule 8. The half-walls still break its long line (33.6 m), but a 27 m line runs through both doors across X, so the duel check fails it (A 6 m, B 7 m in view). That is the rule as confirmed.

## Limits

- **Speed:** see [Built](#built). The prototype took 0.1–0.25 s per map.
- **One map family:** the bot evidence is whiteboard-round-3 and its copies. Arena and whiteboard-sketch are one-sided (73–75 %), which muddies a comparison across maps.
- **The bots stop at first sight**, so where they first see each other decides where they die. Players move more, so the bots overstate how much one view decides.
- Experiment scripts (not in the repo): `duel.py`, `ground.py`, `search.py`, `sim_run.py`, `stats.py` in the session's scratch folder.
