# The map description for the proposer

**Decision (2026-11-27):** the proposer gets the map as plain text built by code (`backend/app/fixes/describe.py`), in the shape the spike's description had, with the rules and the earlier proposals added. See [fix rounds](fix-rounds.md) for the rounds and actions.

**What it holds, in order**
1. Map size, the three markers, the shortest walk from each spawn to X, ground the user marked as outside.
2. An ASCII grid: `#` wall or full cover, `c` low cover, `.` open, `~` outside the map (the rules' map area), `A` `B` `X` markers. 2 m per character; the step grows (2, 2.5, 5, 10, 20, 50 m) so the grid is never wider or taller than 60 characters. Rows are labelled with y in metres, columns with tens of metres.
3. Walls and covers in metres, by index (the index is what actions name).
4. Failing rules with id, name, kind, value against threshold and where; the passing ids in one line.
5. The playtest: win shares (pooled, as laid out, sides swapped), fair yes/no, first contact, round length, kills near X, the 5 hottest 4 m blocks of kill zones.
6. Earlier proposals of this run, oldest first: each one's actions and its measured result (failing rules, win share, fair).

**Only numbers reach the text**
- Rule names and units are read from the rule modules by id, never from the results; a unit from the results is shown only if it is on a short list. Action kinds and word parameters (`a`, `b`, `low`, `full`) are checked against fixed lists; every other value must be a number. Unknown keys and strings are dropped (an unknown action reads "unknown action").
- The layout has no free text; the theme is not read. A test plants a string in every free-text field of the results and proposals and checks it never appears.

**Size cap:** 12,000 characters (about 3k tokens). The grid, rules and playtest are bounded by constants and always shown. The rest is shared: earlier proposals get up to half of what is left (newest kept, older ones counted), then covers and walls fill the rest by index, with a "N more not shown" line. Rule ids are de-duplicated (the first counts), at most 20 failing rules and 30 passing ids are listed, so the fixed part always fits. A final guard cuts at a line break, with room kept for its "(cut)" marker. Values of the wrong type (from a model's answer) read "?" or "unknown action"; they never raise. Two markers in one grid cell are noted under the grid. The paper sample is about 4,000 characters; a 240 x 160 m map with 700 shapes and 40 proposals stays under the cap.

**Same input, same text:** rules are sorted by id, no clock or randomness. Numbers are rounded to 0.1.

**Inputs are plain data:** the rules report (or its list of rules), the playtest report, and proposals as `{"round", "actions", "check", "playtest"}`; a proposal missing its results reads "not played".
