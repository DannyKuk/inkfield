# The map description for the proposer

**Decision (2026-11-27):** the proposer gets the map as plain text built by code (`backend/app/fixes/describe.py`), in the shape the spike's description had, with the rules and the earlier proposals added. See [fix rounds](fix-rounds.md) for the rounds and actions.

**What it holds, in order**
1. Map size, the three markers, the shortest walk from each spawn to X, ground the user marked as outside.
2. An ASCII grid: `#` wall or full cover, `c` low cover, `.` open, `~` outside the map (the rules' map area), `A` `B` `X` markers. 2 m per character; the step grows (2, 2.5, 5, 10, 20, 50 m) so the grid is never wider or taller than 60 characters. Rows are labelled with y in metres, columns with tens of metres.
3. Walls and covers in metres, by index (the index is what actions name). Walls are titled as centre lines, 0.4 m thick, so the 2 m marker clearance reads as 2.2 m from a listed line. Each cover gives its straight-line distance (from its bounding box's centre) to the nearer spawn.
4. Failing rules with id, name, kind, value against threshold and where; the passing ids in one line.
   - **Spawn camping spots** (rule 3), computed from the layout as the rule does: for each spawn, the cells that see it and that the other spawn walks to in under 5 s (count, area, bounding box), and the narrowest view from the spawn that holds them all. Under 120°, a straight screen whose middle is 5 m from the spawn (the 4 m keep-out plus 1 m) covers that view (padded by half a cell); its ends and length are given, with a note when it is longer than a cover may be. On the paper sample after round 1, a wall along it or a 1 × 6 m full cover there fixes rule 3 (5.3 and 5.1 s; a test checks both). A view of 120° or more, or a screen longer than a wall may be (12 m), says to move a spawn or use several walls; when a spot lies nearer the spawn than the screen along the view's middle (its cell's near edge 5 m or less ahead), the screen would not hide it, and the text says to move a spawn. Only one spot is reported by the rule itself, and Luna blocked that one in mid-map, which left the next spot failing.
   - **Cover by side:** low and full covers nearer each spawn. On the planted no-cover map, three low covers of 1.6 m at x = 14 m, mirroring covers 5–7 at x = 46 m near B, bring the gap from 35.0 to 5.1 points (bots only, 1000 rounds per side, one round-3 fix); Luna's recorded rounds 3 and 4 reached 10.1. The same covers at x = 19 m, mirroring 41 m, change nothing.
5. The playtest: win shares (pooled, as laid out, sides swapped), fair yes/no, first contact, round length, kills near X, the 5 hottest 4 m blocks of kill zones.
6. Earlier proposals of this run, oldest first: each one's actions and its measured result (failing rules, win share, fair).

**Only numbers reach the text**
- Rule names and units are read from the rule modules by id, never from the results (the camping spots are computed from the layout, not read from rule 3's result); a unit from the results is shown only if it is on a short list. Action kinds and word parameters (`a`, `b`, `low`, `full`) are checked against fixed lists; every other value must be a number. Unknown keys and strings are dropped (an unknown action reads "unknown action").
- The layout has no free text; the theme is not read. A test plants a string in every free-text field of the results and proposals and checks it never appears.

**Size cap:** 12,000 characters (about 3k tokens). The grid, rules and playtest are bounded by constants and always shown. The rest is shared: earlier proposals get up to half of what is left (newest kept, older ones counted), then covers and walls fill the rest by index, with a "N more not shown" line. Rule ids are de-duplicated (the first counts), at most 20 failing rules and 30 passing ids are listed, so the fixed part always fits. A final guard cuts at a line break, with room kept for its "(cut)" marker. Values of the wrong type (from a model's answer) read "?" or "unknown action"; they never raise. Two markers in one grid cell are noted under the grid. The paper sample is about 4,000 characters; a 240 x 160 m map with 700 shapes and 40 proposals stays under the cap.

**Same input, same text:** rules are sorted by id, no clock or randomness. Numbers are rounded to 0.1.

**Inputs are plain data:** the rules report (or its list of rules), the playtest report, and proposals as `{"round", "actions", "check", "playtest"}`; a proposal missing its results reads "not played".
