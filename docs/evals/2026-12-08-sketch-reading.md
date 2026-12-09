# Sketch reading eval, 2026-12-08

**48 of 48 sketches reach a map (up from 30 of 48), because the reader fixes #714, #720 and #721 stopped the letters check from asking about specks, split letters and a lost A; code + Jev walls F1 0.987 and covers 0.995 on the 40 generated, 0.980 and 0.988 on the 8 hand-drawn, markers 144 of 144 right.**

Why code + Jev F1 fell against the earlier run (`sketch-reading-2026-12-05-155501`, [write-up](2026-12-05-sketch-reading.md)): generated walls 0.994 → 0.987, openings 0.983 → 0.973, hand-drawn covers 1.000 → 0.988.

- None of the 30 sketches scored in the earlier run changed score. The fall comes from the 18 sketches scored for the first time: slabs-whiteboard (wall 0.82, opening 0.75), courtyard-whiteboard (wall 0.93), lanes-paper (cover 0.86), 03-rooms and 04-cut-corners (covers 0.96 and 0.95).
- The code arm always scored all 48 sketches and went up on generated (walls 0.977 → 0.988, covers 0.981 → 0.992) and stayed the same on hand-drawn.

Run `sketch-reading-2026-12-08-092512`: how well the reader finds walls, covers and markers on 40 generated sketches and 8 hand-drawn maps, scored by the rule in [eval-matching](../decisions/eval-matching.md).

## Generated (40 scored, 0 skipped)

| Arm | Wall F1 | Cover F1 | Opening F1 | Markers | Count failures | Mistakes caught |
|---|---|---|---|---|---|---|
| code | 0.988 | 0.992 | 0.973 | 120 of 120 | 0 | no mistakes |
| code+jev | 0.987 | 0.995 | 0.973 | 120 of 120 | 0 | no mistakes |

## Hand-drawn (8 scored, 0 skipped)

| Arm | Wall F1 | Cover F1 | Opening F1 | Markers | Count failures | Mistakes caught |
|---|---|---|---|---|---|---|
| code | 0.980 | 0.988 | 1.000 | 24 of 24 | 0 | no mistakes |
| code+jev | 0.980 | 0.988 | 1.000 | 24 of 24 | 0 | no mistakes |

## Per sketch

The arms differ on two sketches. On courtyard-whiteboard code scores wall 0.99 and code + Jev 0.93: cutouts 0 and 1 have fallback walls, Jev names them "other", and the check turns them back into walls (15 walls against the reading's 12), which adds two extra top walls at about (56.6, 3.1) and (31.6, 3.6) that the app would show (follow-up #797). Cause (#797): cutouts 0 and 1 are the lower edge of the whiteboard's frame, read as drawing because no sheet is found on this photo and joined into lines by the dashed-line joiner, so they are not in the key; the third, cutout 13, is a real wall stub after a gap ([sketch reading](../decisions/sketch-reading.md#other-blobs-give-back-their-walls-797-2026-12-09-fix-parked-until-after-the-hand-in)). rooms-digital goes the other way (code 0.95 wall / 0.89 cover, code + Jev 1.00 / 1.00): the code arm keeps the B as a cover.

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
| bunker-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| bunker-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| bunker-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| bunker-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| bunker-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| bunker-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| bunker-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| bunker-whiteboard | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| courtyard-whiteboard | code | 0.99 | 1.00 | 3 of 3 | wall [5]: covered 0.80 |
| courtyard-whiteboard | code+jev | 0.93 | 1.00 | 3 of 3 | extra wall near (56.6, 3.1); extra wall near (31.6, 3.6) |
| lanes-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| lanes-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| lanes-paper | code | 1.00 | 0.86 | 3 of 3 | cover 2: not found |
| lanes-paper | code+jev | 1.00 | 0.86 | 3 of 3 | cover 2: not found |
| lanes-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| lanes-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| lanes-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| lanes-whiteboard | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| pillars-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| pillars-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| pillars-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| pillars-whiteboard | code | 1.00 | 1.00 | 3 of 3 |  |
| pillars-whiteboard | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| ring-digital | code | 0.96 | 1.00 | 3 of 3 | opening at (34.0, 51.1): key open, read narrow |
| ring-digital | code+jev | 0.96 | 1.00 | 3 of 3 | opening at (34.0, 51.1): key open, read narrow |
| ring-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| ring-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| ring-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| ring-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| ring-whiteboard | code | 0.97 | 1.00 | 3 of 3 | extra opening at (47.9, 42.3), 2.3 m |
| ring-whiteboard | code+jev | 0.97 | 1.00 | 3 of 3 | extra opening at (47.9, 42.3), 2.3 m |
| rooms-digital | code | 0.95 | 0.89 | 3 of 3 | extra cover near (64.3, 47.8); extra wall near (64.6, 45.3) |
| rooms-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| rooms-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| rooms-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| rooms-tablet | code | 1.00 | 1.00 | 3 of 3 |  |
| rooms-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| rooms-whiteboard | code | 0.95 | 1.00 | 3 of 3 | extra wall near (75.9, 35.6) |
| rooms-whiteboard | code+jev | 0.95 | 1.00 | 3 of 3 | extra wall near (75.9, 35.6) |
| slabs-digital | code | 1.00 | 1.00 | 3 of 3 |  |
| slabs-digital | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| slabs-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| slabs-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| slabs-tablet | code | 0.95 | 1.00 | 3 of 3 | opening at (52.1, 46.3): key narrow, read open |
| slabs-tablet | code+jev | 0.95 | 1.00 | 3 of 3 | opening at (52.1, 46.3): key narrow, read open |
| slabs-whiteboard | code | 0.82 | 1.00 | 3 of 3 | opening at (49.0, 45.3): key narrow, read open; extra opening at (62.0, 11.6), 0.5 m; extra wall near (27.3, 49.6) |
| slabs-whiteboard | code+jev | 0.82 | 1.00 | 3 of 3 | opening at (49.0, 45.3): key narrow, read open; extra opening at (62.0, 11.6), 0.5 m; extra wall near (27.3, 49.6) |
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
| zigzag-tablet | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| zigzag-whiteboard | code | 1.00 | 0.86 | 3 of 3 | cover 3: not found |
| zigzag-whiteboard | code+jev | 1.00 | 0.86 | 3 of 3 | cover 3: not found |
| 01-lanes-paper | code | 0.97 | 1.00 | 3 of 3 | wall [1]: covered 0.83; extra wall near (69.6, 14.5) |
| 01-lanes-paper | code+jev | 0.97 | 1.00 | 3 of 3 | wall [1]: covered 0.83; extra wall near (69.6, 14.5) |
| 02-diagonals-paper | code | 0.94 | 1.00 | 3 of 3 | wall [1]: covered 0.70; extra wall near (71.5, 15.8) |
| 02-diagonals-paper | code+jev | 0.94 | 1.00 | 3 of 3 | wall [1]: covered 0.70; extra wall near (71.5, 15.8) |
| 03-rooms-paper | code | 1.00 | 0.96 | 3 of 3 | cover 0: partial 0.72; cover 1: partial 0.73 |
| 03-rooms-paper | code+jev | 1.00 | 0.96 | 3 of 3 | cover 0: partial 0.72; cover 1: partial 0.73 |
| 04-cut-corners-paper | code | 1.00 | 0.95 | 3 of 3 | cover 1: partial 0.71; cover 2: partial 0.77 |
| 04-cut-corners-paper | code+jev | 1.00 | 0.95 | 3 of 3 | cover 1: partial 0.71; cover 2: partial 0.77 |
| 05-courtyard-paper | code | 0.96 | 1.00 | 3 of 3 | wall [1]: covered 0.85; extra wall near (73.1, 10.1) |
| 05-courtyard-paper | code+jev | 0.96 | 1.00 | 3 of 3 | wall [1]: covered 0.85; extra wall near (73.1, 10.1) |
| 06-no-cover-a-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| 06-no-cover-a-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
| 07-x-near-b-paper | code | 0.95 | 1.00 | 3 of 3 | extra wall near (72.1, 7.0) |
| 07-x-near-b-paper | code+jev | 0.95 | 1.00 | 3 of 3 | extra wall near (72.1, 7.0) |
| 08-spawn-a-open-paper | code | 1.00 | 1.00 | 3 of 3 |  |
| 08-spawn-a-open-paper | code+jev | 1.00 | 1.00 | 3 of 3 |  |
