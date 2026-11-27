# Eval log: what each fix changed

One row for every fix to the sketch reader, the rules, the map area or the bots: what main did, and what it does after. Newest first.
A fix PR adds its row here from its Tested numbers. `new` means nothing existed before; `not measured` means the PR gave no number.

| Date | PR (issue) | Change | Measure | Main before → after | Details |
|---|---|---|---|---|---|
| 2026-11-27 | (#325) | Validation refuses a fix that makes a failing must rule worse (more narrow passages, less camping time, a lower distance share, a bigger sealed area, more spawns that see X) | The decision's table (20 rows: W1 measured, the rest on given rule results); paper round 3's recorded card (full cover beside wall 17) | new: 20 of 20; that card allowed (rule 9: 1 → 2 passages) → refused; recorded runs not measured until re-recorded | [fix rounds](../decisions/fix-rounds.md#a-failing-rule-that-gets-worse) |
| 2026-11-27 | (#253) | Outside answers that cut off a region kept on the map ask the user to change one | Answer sets on the 63 multi-question fuzz layouts (of 4000) that drop a region kept on the map without a word | 1 (seed 1619) → 0 (that set now asks); single answers unchanged | [map area](../decisions/map-area.md) |
| 2026-11-27 | (#277) | The room check samples along whole straight walls, not per piece | Random maps cut unevenly (short end piece on 80% of walls, exact end points) whose questions differ from drawn whole (2000; 6000) | 3 → 0; 7 → 0; maps drawn whole unchanged (2000) | [map area](../decisions/map-area.md) |
| 2026-11-27 | (#309) | Fix-round prompt v2 (wall-face clearance, how to fix spawn camping and one-sided cover), camping spots and cover by side in the map text, an unfair play counts as a failing rule in the ranking | Recorded fix runs: gap and failing must rules, start → last round | paper 3.9, rules 1/2/3/5/9 → 1.4, rule 3 (wall added) → 3.0, rule 9 (no wall changed); no cover on A 34.7 → 10.1 → 6.1; X closer to B 24.7 → 3.5 → 1.8 (fair); moved-spawn clearance refusals in 15 requests → 0 | [fix runs](fix-runs.md) |
| 2026-11-27 | (#234) | Luna's fix rounds recorded through the graph on the paper sample and two planted unfair maps | Gap (worst win share from 50%) and failing must rules, start → last round | new: paper 3.9, rules 1/2/3/5/9 → 1.4, rule 3 (fair with walls as drawn after round 1); no cover on A 34.7 → 10.1; X closer to B 24.7 → 3.5 (fair) | [fix runs](fix-runs.md) |
| 2026-11-27 | (#248) | Rule 9: a shallow wall bend beside sealed floor is no passage on its own | Rule 9 table rows wrong (plain), and the hand-drawn bent closet and airlock rows | 46 of 243 → 0 (crooked-12cm 4 → 2 markers); hand-drawn bends 16 of 16 → 0; walked bends (pinch, round tower, bent corridors, pinch behind a 0.5 m door, bent strip behind a 0.4 m gap) unchanged | [rules](../decisions/rules.md) |
| 2026-11-27 | (#257) | Short wall pieces get the outside question of the wall drawn whole | Random maps cut unevenly whose questions differ from drawn whole (300; 2000) | 9 → 0; 60 → 4 (rounding only; 56 → 0 with exact end points) | [map area](../decisions/map-area.md) |
| 2026-11-27 | (#214) | Ask whether a wall was drawn under a letter, once per sheet | 80 px A on a 97 px wall: walls in the layout; both samples | 0 (deleted, not asked) → 6 on "keep the wall", 0 on "just the letter"; both samples on "just letters" or skip unchanged | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-27 | #263 (#220) | Rule 9 clears a few covers in open ground; lanes and rings stay | Rule 9 markers on the cluster rows (main → branch) | crates-l 3 → 0 (turned 2 → 0); 1 m blocks 2x2/3x3/5x5/6x6 2/4/8/10 → 0; small ring 2 → 0; rings 8, 2–3 m blocks 2/4, wide 6x6 10, field 5, containers 1/2/4, corridors 1/2 unchanged | [rules](../decisions/rules.md) |
| 2026-11-27 | #258 (#252) | A door ending in a very short wall piece closes | Random maps cut unevenly that differ from drawn whole (2000) | 1808 → 0 (ignoring direction) | [map area](../decisions/map-area.md) |
| 2026-11-27 | #255 (#216) | Several "outside" answers no longer lose unshown ground | Layouts losing unshown ground (4000 fuzz) | 11 → 1 (seed 1619 left) | [map area](../decisions/map-area.md) |
| 2026-11-27 | #254 (#217) | A wall in pieces closes a door like the wall drawn whole | Random maps whose questions differ in pieces (300) | 9 → 0; wing yard asked, 722 cells → not asked | [map area](../decisions/map-area.md) |
| 2026-11-27 | #251 (#180) | A room against the outline no longer keeps the outside | Paper sample with an 11 × 5 m room on the bottom wall | asks nothing → asks | [map area](../decisions/map-area.md) |
| 2026-11-27 | #247 (#208) | No shield between two bots in the same low cover | New rows failing on old code (bots tests) | 6 failing → 0; seeded results unchanged | [bots](../decisions/bots.md) |
| 2026-11-26 | #222 (#191) | Rule 9 edge cases: crooked pieces, turned crates | 2 m crate 0.7 m behind a door counts as a lane | only when centred → at any shift | [rules](../decisions/rules.md) |
| 2026-11-26 | #221 (#190) | Rule 9 walk test counts doors of narrow and diagonal halls | Wrong markers on 6972 hall layouts | 1347 → 0; crate fields 5–17 s → 0.8–2.6 s | [rules](../decisions/rules.md) |
| 2026-11-26 | #218 (#177) | Loosely drawn outlines (doubled lines, overshoot) ask about outside | Doubled line and 2.5 m overshoot | asks nothing → asks; no-answer maps equal main (600 fuzz) | [map area](../decisions/map-area.md) |
| 2026-11-26 | #209 (#178) | Bot inside a low cover is covered from the far side | Case rows failing with the old rule | 11 of 19 failing → 0 | [bots](../decisions/bots.md) |
| 2026-11-26 | #203 (#182) | Ask before dropping ground behind a closed gap | Ground of 10 m² or more behind a gap | dropped silently → asked first | [map area](../decisions/map-area.md) |
| 2026-11-26 | #192 (#129) | Rule 9 gives one marker per door and per lane | Rule 9 table rows wrong (43) | 19 → 3 (walk test limits); 195 doors 1.0 s → 0.3 s | [rules](../decisions/rules.md) |
| 2026-11-26 | #188 (#186) | Define what rule 9 counts as one passage | Example layouts with expected markers | new: 43 rows, main wrong on 19 | [rules](../decisions/rules.md) |
| 2026-11-26 | #187 (#130) | A row of covers counts as a passage (decision, no code) | Behaviour | not measured (docs fixed to match code) | [rules](../decisions/rules.md) |
| 2026-11-26 | #183 (#159) | Follow the drawn outline when it has a gap | Paper sample: cells spawn A reaches | 6826 → 6244 (582 outside cells gone) | [map area](../decisions/map-area.md) |
| 2026-11-26 | #179 (#149) | Bots use low cover off the lanes, only from the front | Planted map: counted-covered hits with no cover toward shooter | 87% → not measured | [bots](../decisions/bots.md) |
| 2026-11-26 | #167 (#55) | Marker count check asks the user | Wrong confident marker answer | new: asks unless exactly one A, B, X | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-26 | #176 (#151) | Side lean on a mirrored map was chance (no code change) | Team A win rate | 48.85% (seeds 0–5) → 50.05% (seeds 0–55) | [bots](../decisions/bots.md) |
| 2026-11-26 | #166 (#54) | Jev reads the legend cutouts | Marker letters | new: one Jev request | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-26 | #174 (#139) | Same reading on a slightly turned or scaled photo | Photo turned 3°, scaled 0.9 | no sheet, 8 blobs → sheet, 4 covers, 3 markers | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-26 | #172 (#138) | Cut out a letter that touches a wall | Letter touching a wall | part of the wall → cutout, wall whole | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-26 | #168 (#137) | Read all four sides of a big closed rectangle | Sides read | lower half of one side lost → all four | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-26 | #155 (#114) | One definition of the map area for rules and bots | Rule and bot grids on paper sample | could differ → equal, 6826 cells | [map area](../decisions/map-area.md) |
| 2026-11-26 | #154 (#66) | Bots sanity tests: a mirrored map is fair | Spawn A win rate, mirrored map | new: 50.6% (11805 of 23342) | [bots](../decisions/bots.md) |
| 2026-11-26 | #150 (#127) | Rule 8 fast on maps with many walls | Rule 8 time, 100 / 200 walls | 80–140 / 430–530 ms → 12 / 35 ms | [rules](../decisions/rules.md) |
| 2026-11-26 | #144 (#63) | check() runs all rules in one call | Time on both samples | new: 30–40 ms (budget 200) | [rules](../decisions/rules.md) |
| 2026-11-26 | #135 (#60) | Rules 4 and 6 | Rule time on samples | new: 2.5 ms and 2 ms | [rules](../decisions/rules.md) |
| 2026-11-26 | #134 (#61) | Rules 7 and 8, main routes | Rule time on samples | new: 0.4 ms and 4–5 ms | [rules](../decisions/rules.md) |
| 2026-11-26 | #131 (#62) | Rules 9 and 10, passages and sealed areas | Rule time on samples | new: 0.2–2 ms and 2–3 ms | [rules](../decisions/rules.md) |
| 2026-11-26 | #141 (#53) | Marker cutouts and paper acceptance test | Paper sample F1, cutouts | new: 0.991, 3 markers, 7 cutouts | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-26 | #136 (#118) | Keep small drawings near the paper edge | X, box and short wall near the edge | thrown away → kept; paper sample ink dropped same | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-26 | #123 (#65) | Bots run with sides swapped, metrics, kill zones | 600 + 600 rounds, paper sample | new: 0.8–0.9 s | [bots](../decisions/bots.md) |
| 2026-11-26 | #120 (#59) | Rules 3 and 11, timing | Rule time on samples | new: 11 ms and under 3 ms | [rules](../decisions/rules.md) |
| 2026-11-25 | #119 (#52) | Drop ink off the paper | Paper edge and desk read as walls | walls → ignored (13,378 px on paper sample) | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-25 | #117 (#51) | Close nearly closed shapes into covers | Open small shapes | not measured | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-25 | #116 (#50) | Join dashed pencil lines | Fake doors in paper sample top wall | not measured (top wall now one wall) | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-25 | #115 (#64) | Port the bot simulation to metres | Spawn A win rate, paper sample | new: 50.5% / 49.8% swapped | [bots](../decisions/bots.md) |
| 2026-11-25 | #110 (#58) | Rules framework, rules 1, 2 and 5 | run_all time, paper / digital | new: 6 / 4 ms | [rules](../decisions/rules.md) |
| 2026-11-25 | #103 (#49) | Port ink mask, parts and tracer to metres | Digital sample F1 | new: 0.996 (paper photo 0.83) | [sketch reading](../decisions/sketch-reading.md) |
| 2026-11-25 | #101 (#57) | Rule geometry: grid, sight, walking distances | Time per sample | new: about 10 ms | [rules](../decisions/rules.md) |
