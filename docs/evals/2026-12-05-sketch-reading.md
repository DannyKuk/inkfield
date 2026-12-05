# Sketch reading (2026-12-05)

**Code + Jev reads walls at F1 0.99 on the 25 of 40 generated sketches it scored and 0.96 on 5 of 8 hand-drawn photos (covers 0.996 and 1.00, markers 90 of 90 right); the other 18 stop at the letters check and ask the user (findings below).**

Results are lines in [`results.jsonl`](results.jsonl) (run `sketch-reading-2026-12-05-155501`, `eval: sketch-reading`, code at commit `29be3ad8`); the match rule and bars: [`decisions/evals.md`](../decisions/evals.md), [`decisions/eval-matching.md`](../decisions/eval-matching.md).

Re-run: `cd backend && uv run python -m app.evals.sketch_eval` (replay from the recorded Jev answers, $0, about 20 s; `--no-log` prints only). A replay of this run gave the same numbers, 0 live requests, $0.

## Against the bars

The bars are wall and cover F1 at least 0.9 and all markers right after the count check; the two sets are reported separately. "Code" is the reader without Jev (markers matched by position only), for comparison; it has no bar.

| Set | Arm | Wall F1 | Cover F1 | Markers right | Sketches that reached a map | Bar |
|---|---|---|---|---|---|---|
| 40 generated | code + Jev | 0.994 | 0.996 | 75 of 75 | 25 | passed |
| 40 generated | code | 0.977 | 0.981 | 117 of 120 | 40 | no bar |
| 8 hand-drawn | code + Jev | 0.965 | 1.000 | 15 of 15 | 5 | passed |
| 8 hand-drawn | code | 0.980 | 0.988 | 24 of 24 | 8 | no bar |

Jev only names the letters, so where both arms get a map they read the same walls and covers. Part of the code arm's lower generated numbers comes from `bunker-digital` and `rooms-digital` (see #714 below); without those two the code arm is wall 0.989 / cover 0.994 on the other 38, against the Jev arm's 0.994 / 0.996. The rest of the gap is which sketches the Jev arm scores: it never scores the 13 speck-stopped sketches (#720), which include `slabs-whiteboard` (wall 0.82) and `lanes-paper` (cover 0.86). So the Jev arm's numbers are not like for like with the code arm's.

## What stopped the letters check (18 of 48 sketches)

The count check is meant to stop and ask when the letters do not add up to one A, one B and one X; those sketches are counted, not scored. It stopped on 18, in three groups. It also stopped on the one real Jev mistake (`bunker-digital`), but only because the A was missing: the key's X is at (40, 30), the reader splits it into pieces at (41.2, 28.9) and (41.2, 31.4), and Jev names the first one X, which counts as wrong only because it is 1.6 m from the key's X (limit 1.5 m). The check stopped on "0 of A, 1 of B, 1 of X"; with the A read (#714) it would have passed. The cause is the reader, and the count check does not catch every Jev mistake.

| Sketches | Why | Issue |
|---|---|---|
| 13 generated (bunker-paper, courtyard-tablet and -whiteboard, lanes-digital, -paper and -tablet, pillars-digital and -whiteboard, ring-digital and -whiteboard, slabs-paper and -whiteboard, zigzag-tablet) | Jev named A, B and X correctly, but 2 to 18 specks of 3 to 5 px (0.1 to 0.2 m) are counted as small drawings that cannot be kept | [#720](https://github.com/DannyKuk/map-prototyper/issues/720) |
| 3 hand-drawn (03, 04, 08) | The handwritten B is read as two marks (a stroke and a loop with the same middle); Jev names both B | [#721](https://github.com/DannyKuk/map-prototyper/issues/721) |
| 2 generated (`bunker-digital`, `rooms-digital`) | The reader loses the left part of these two clean digital sketches, so there is no A to name; known | [#714](https://github.com/DannyKuk/map-prototyper/issues/714) |

The app's letters step calls the same check, so these 18 would ask the user there too. The bars are not failed, so no bar issue was filed; these three are findings under epic #21.

## The extra wall at the top right of photos 01, 02, 05 and 07

It is the drawn frame's right edge, not a label or the paper's edge, and not a reader mistake. In these photos the frame leans (the right edge sits about 1 m further out at the bottom than at the top on the 80 m map). The scorer's fit moves, turns and scales the key but does not tilt it (a choice in the matching rule), so near the top right the drawn line lies about 1.0 m from the key's, past the 0.8 m limit. The reader draws the edge as it is, so its top stretch counts as an extra wall; on `01-lanes-paper` the reading's right edge 14.5 m down is at x 69.6 where the key is 70.6. It costs 0.03 to 0.06 of that photo's wall F1 (0.94 to 0.97) and no cover or marker. No issue filed: the fix would be to fit a tilt, which the user decided against.

Other single sketches under 0.9: `slabs-whiteboard` wall 0.82 (an opening read as open, an extra wall piece) and cover 0.86 on `lanes-paper` and `zigzag-whiteboard` (one cover each not found). They do not move a set below the bar. The Jev arm does not score `slabs-whiteboard` or `lanes-paper` (speck-stopped, #720); it does score `zigzag-whiteboard`.

## Cost

48 live Jev requests (`typesafe/jev-1.14`, one per sketch, no Luna): **$0.0201** (about $0.0004 each; budget about $0.02, cap $0.05). The answers are recorded in `backend/tests/fixtures/recorded/typesafe__jev-1.14/`, so replay costs $0.

## Photos

The 8 photos were drawn by hand on paper over the printed sheets (metadata stripped, `docs/evals/photos/<sheet>-paper.png`), so each photo is paper only (no whiteboard or tablet). The freehand copy in `photos/freehand/` is not a case.

## Per sketch

| Sketch | Arm | Wall F1 | Cover F1 | Markers | Note |
|---|---|---|---|---|---|
| arena-digital | code | 0.98 | 1.00 | 3 of 3 | opening at (48.8, 33.2): key open, read narrow |
| arena-digital | code+jev | 0.98 | 1.00 | 3 of 3 | opening at (48.8, 33.2): key open, read narrow |
| arena-paper | code | 0.98 | 1.00 | 3 of 3 | opening at (48.9, 31.9): key open, read narrow |
| arena-paper | code+jev | 0.98 | 1.00 | 3 of 3 | opening at (48.9, 31.9): key open, read narrow |
| arena-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| arena-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| arena-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| arena-whiteboard | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| bunker-digital | code | 0.71 | 0.67 | 1 of 3 | opening at (9.3, 34.0): an obstacle not drawn, not scored; opening at (38.1, 50.2): an obstacle not drawn, not scored; cover 1: not found |
| bunker-digital | code+jev | | | | count check failed |
| bunker-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| bunker-paper | code+jev | | | | count check failed |
| bunker-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| bunker-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| bunker-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| bunker-whiteboard | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-tablet | code+jev | | | | count check failed |
| courtyard-whiteboard | code | 0.99 | 1.00 | 3 of 3 | wall [5]: covered 0.80 |
| courtyard-whiteboard | code+jev | | | | count check failed |
| lanes-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| lanes-digital | code+jev | | | | count check failed |
| lanes-paper | code | 1.00 | 0.86 | 3 of 3 | cover 2: not found |
| lanes-paper | code+jev | | | | count check failed |
| lanes-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| lanes-tablet | code+jev | | | | count check failed |
| lanes-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| lanes-whiteboard | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| pillars-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-digital | code+jev | | | | count check failed |
| pillars-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| pillars-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| pillars-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-whiteboard | code+jev | | | | count check failed |
| ring-digital | code | 0.96 | 1.00 | 3 of 3 | opening at (34.0, 51.1): key open, read narrow |
| ring-digital | code+jev | | | | count check failed |
| ring-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| ring-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| ring-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| ring-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| ring-whiteboard | code | 0.97 | 1.00 | 3 of 3 | extra opening at (47.9, 42.3), 2.3 m |
| ring-whiteboard | code+jev | | | | count check failed |
| rooms-digital | code | 0.55 | 0.57 | 2 of 3 | cover 0: not found; cover 1: not found; extra cover near (64.3, 47.8) |
| rooms-digital | code+jev | | | | count check failed |
| rooms-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| rooms-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| rooms-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| rooms-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| rooms-whiteboard | code | 0.95 | 1.00 | 3 of 3 | extra wall near (75.9, 35.6) |
| rooms-whiteboard | code+jev | 0.95 | 1.00 | 3 of 3 | extra wall near (75.9, 35.6) |
| slabs-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| slabs-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| slabs-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| slabs-paper | code+jev | | | | count check failed |
| slabs-tablet | code | 0.95 | 1.00 | 3 of 3 | opening at (52.1, 46.3): key narrow, read open |
| slabs-tablet | code+jev | 0.95 | 1.00 | 3 of 3 | opening at (52.1, 46.3): key narrow, read open |
| slabs-whiteboard | code | 0.82 | 1.00 | 3 of 3 | opening at (49.0, 45.3): key narrow, read open; extra opening at (62.0, 11.6), 0.5 m; extra wall near (27.3, 49.6) |
| slabs-whiteboard | code+jev | | | | count check failed |
| split-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| split-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| split-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| split-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| split-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| split-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| split-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| split-whiteboard | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| zigzag-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| zigzag-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| zigzag-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| zigzag-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| zigzag-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| zigzag-tablet | code+jev | | | | count check failed |
| zigzag-whiteboard | code | 1.00 | 0.86 | 3 of 3 | cover 3: not found |
| zigzag-whiteboard | code+jev | 1.00 | 0.86 | 3 of 3 | cover 3: not found |
| 01-lanes-paper | code | 0.97 | 1.00 | 3 of 3 | wall [1]: covered 0.83; extra wall near (69.6, 14.5) |
| 01-lanes-paper | code+jev | 0.97 | 1.00 | 3 of 3 | wall [1]: covered 0.83; extra wall near (69.6, 14.5) |
| 02-diagonals-paper | code | 0.94 | 1.00 | 3 of 3 | wall [1]: covered 0.70; extra wall near (71.5, 15.8) |
| 02-diagonals-paper | code+jev | 0.94 | 1.00 | 3 of 3 | wall [1]: covered 0.70; extra wall near (71.5, 15.8) |
| 03-rooms-paper | code | 1.00 | 0.96 | 3 of 3 | cover 0: partial 0.72; cover 1: partial 0.73 |
| 03-rooms-paper | code+jev | | | | count check failed |
| 04-cut-corners-paper | code | 1.00 | 0.95 | 3 of 3 | cover 1: partial 0.71; cover 2: partial 0.77 |
| 04-cut-corners-paper | code+jev | | | | count check failed |
| 05-courtyard-paper | code | 0.96 | 1.00 | 3 of 3 | wall [1]: covered 0.85; extra wall near (73.1, 10.1) |
| 05-courtyard-paper | code+jev | 0.96 | 1.00 | 3 of 3 | wall [1]: covered 0.85; extra wall near (73.1, 10.1) |
| 06-no-cover-a-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| 06-no-cover-a-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| 07-x-near-b-paper | code | 0.95 | 1.00 | 3 of 3 | extra wall near (72.1, 7.0) |
| 07-x-near-b-paper | code+jev | 0.95 | 1.00 | 3 of 3 | extra wall near (72.1, 7.0) |
| 08-spawn-a-open-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| 08-spawn-a-open-paper | code+jev | | | | count check failed |
