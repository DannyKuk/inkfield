# When a reading matches the key: the reasons

The rule and its case table are in [evals.md](evals.md#when-a-reading-matches-the-key). This page says where each number comes from and how the less obvious cases count. Confirmed by the user, 2026-12-05.

## Where the numbers come from

| Number | Used for | Source |
|---|---|---|
| 0.8 m | how far a drawn wall or a cover's outline may lie from the key | `NEAR_M` in the reader's truth test (`test_reader_new_samples.py`), which the whiteboard and tablet samples pass. It sits just above the reader's straight-line tolerance (0.5 m on an 80 m map: `width / 160`) plus half a pen stroke, and an honest hand error of about 2 mm on an A4 sheet (0.55 m). It is under the reader's 1 m bridge, so a pen gap the reader leaves open still shows as an opening. |
| 90 % | a wall's share that must be covered to count as a full match | `WALL_SHARE` in the same test |
| 20° | how much a drawn wall may turn from the key wall and still cover it; key pieces that turn less are one wall | `STRAIGHT_DEG` in the rules grid (pieces end to end that turn less are one straight run) and the reader's 20° for stroke ends that point at each other |
| 0.5 m | shortest extra stretch of wall that counts; shortest run along a key wall that makes a reading wall its partner (openings) | one cell of the 0.5 m walk grid; anything longer can shut a cell |
| 0.5 m and 2.0 m clear | an opening's class: shut, narrow, open | rule 9 (`closed_below_m`, `min_width_m` in `config/rules.toml`), measured clear of the 0.4 m wall thickness |
| 4 m clear | widest gap that is an opening; past it is open floor | `map_area.max_gap_m`: the system's own "a wall end this close is a gap in a line". On the samples rule 9's gap finder at 4 m gives 6 openings beside 14 walls (arena), 15 beside 23 (paper), 3 beside 17 (digital). |
| 1.5 m | how far a cover's middle or a marker may lie from the key | the cover and marker checks in the same truth test. On the bots' scale it is the reach at which low cover shields a bot (`SHIELD_M`), and about 2 % of a spawn-to-spawn walk, far under rule 1's margin. The generated samples land within 0.3 m, so 1.5 m leaves room for a hand-drawn letter's own lopsidedness. |
| 7.2 m | a cover's longest side above which the reader calls it full | `LOW_COVER_MAX` (0.09 of the photo's width on an 80 m map) |

## Alignment

- **Generated sketches** use the camera warp they were made with, as the reader's truth test does; nothing is fitted. The command still fits every generated key made without perspective (20 of the 40: a plain scale, turn and offset) onto its warped copy, to check the fitting code: it must land within 0.1 m everywhere, or the scorer has a bug and the run stops. The value is logged per sketch. Sketches made with perspective are exempt: they are scored with their known warp, which a scale, turn and offset cannot match to 0.1 m (0.5 to 0.7 m at the corners).
- **Hand-drawn photos** get one fit by a fixed procedure, never a search for the best score: start from the box round the key's walls and covers placed on the box round the reading's (same middle, scale from the long sides, no turn), then trimmed least squares: sample both sides' walls and cover outlines every 0.25 m, pair each reading point with the nearest key point within 3 m, solve for scale, turn and offset (no mirror, the same scale on both axes), and repeat with the pairing distance halved down to 0.8 m until it moves less than 1 mm. Markers take no part, since they are scored.
- **Why not markers:** three points barely fix four numbers, and fitting on what is scored hides its errors. On a map that is the same turned 180°, markers would also pick between two equal fits by their labels, so a swapped A and B would look right.
- **Failure:** the fit fails when less than half of the key's wall length lies within 0.8 m of a reading wall afterwards, or it turned more than 20° (photos are taken upright; a symmetric map could otherwise settle the wrong way round). A failed fit is a logged result with that reason: every key item of the case is a miss. The overlay image shows why.
- **Scale** is fitted and logged, not scored: the reader takes a map's width from the photo (80 m), not from the drawing, so the scale says how the photo was framed. It still shows up where it matters, because the reader's own limits act in its metres: a drawing small in the photo can read a full cover as low or let the reader bridge a narrow gap, and a drawing that fills the photo can read a low cover as full. Those count as misses. The paper sample's drawing spans about 60 of its 80 m (scale 0.75), so photos are framed with the sheet filling the width.

## Openings

Amended and its case table confirmed by the user, 2026-12-05: an opening is matched by the two obstacles it lies between, not by its place. Measuring the reading along the key gap's line missed a cover corner 0.2 m off that line, and matching by place called a gap extra when a 0.1 m tilt moved its narrowest point to the other end of the same pair (58 extra openings on the 40 generated sketches).

- **Obstacles:** a key wall (key pieces that turn under 20° are one wall, as in the wall match) or a key cover. In the reading, each drawn wall piece and each cover.
- **Partners:** a reading wall partners each key wall it runs along for at least 0.5 m (all of it if shorter): within 0.8 m and turning under 20°, as the wall match counts it. A reading cover partners the key cover it is paired with (middles within 1.5 m), whatever its height. The match's exceptions carry over: walls drawn along a missed key cover's outline partner that cover, and a reading cover whose outline lies on key walls partners those walls. A reading piece with no partner is an extra wall or cover and takes no part in openings: the reading's gaps are found without it.
- **Key openings** are the gaps rule 9's gap finder (`find_gaps`) reports in the key under 4 m clear: the narrowest open gap between each two obstacles that come that close (a door, an open wall end near another obstacle, a corridor, a slot between covers). Walls that touch at a corner give none. Wider is open floor; drawing it shut shows as an extra wall.
- **Reading a key opening** between key obstacles P and Q: the class (shut, narrow, open) of the narrowest gap the finder reports in the reading between a partner of P and a partner of Q, wherever along them it lies. A gap from a piece that stands for both is not the opening's (that piece runs across it: a door drawn shut with a break left elsewhere is the door's miss and an extra opening). With no such gap it is shut when a partner of P touches a partner of Q (one piece partnering both, such as a stroke across a door, touches both) or a third paired piece stands between them under 4 m clear; open when they stand 4 m or more clear. When P or Q has nothing paired to it, the opening is not scored (no TP, no FN), as a key wall inside a gap drawn open drops out: the missing obstacle's own miss is the one count.
- **Two gaps between the same two obstacles** (a wall bent under 20° whose two ends both come near one straight wall): each key gap takes the reading gap of that pair whose middle is nearest its own, each reading gap once; a key gap left over reads as with no gap. The narrowest alone would give both the class of one end. None of the 8 keys and 40 generated keys has such a pair.
- **Extra opening:** a reading gap, narrow or open and under 4 m clear, between partners of two key obstacles that have no gap under 5.5 m clear in the key (they touch, stand further apart, or a third key obstacle stands between them). Two pieces partnering the same key wall count too: a gap drawn into a closed wall. Not extra: a gap with an unpaired piece (that piece is the one mistake), a gap between pieces of one missed key item (a cover drawn as walls with an open corner is the cover's miss), and any further reading gap of a pair the key has a gap for. Extras within 0.8 m of each other count once.
- **Near-openings are ignored** (user, 2026-12-05): where rule 9's gap finder at 5.5 m reports two key obstacles 4 to 5.5 m clear, a reading gap between their partners counts neither as an opening nor as an extra. A 0.5 m slip on each side moves such a pair across the 4 m line, so scoring it would mark an honest drawing down; the keys keep pairs like this (02 at 4.25 m, 03 and 05 at 4.3 to 4.5 m) instead of being redrawn.
- Only the class is compared, not the width: within a class the rules and bots treat a 3 m and a 4 m door alike, so a width check would only flag drawing noise that plays the same.
- **Blind spot:** a pair the key has one gap for and the reading two (a U whose closed end is drawn open) gains no extra, because a wall drawn in pieces also gives a pair two gaps and must not count. No key has a pair that could.

### Openings: example cases (user, 2026-12-05)

Walls are centre lines 0.4 m thick; widths are clear. Openings are TP / FN / FP and also count in the wall F1. "Before" is the rule up to this amendment.

| # | Case | Key → reading | Openings | Other counts | Before | Why |
|---|---|---|---|---|---|---|
| 1 | Side-on gap tilted 0.1 m (03-rooms cover 1) | wall (0,0)–(20,0), 4 x 4 m low cover at x 8–12, y 2.6–6.6 (2.4 m, open) → the cover's right side 0.1 m nearer the wall | 1 / 0 / 0 | none | 1 / 0 / 1 | same pair, 2.3 m: open. The narrowest point moved to the cover's other corner, which is no new opening |
| 2 | Cover corner 0.2 m off a narrow gap (bunker) | wall (0,0)–(0,20), 3 x 3 m full cover at x 1.6–4.6, y 8–11 (1.4 m, narrow) → top-left corner at (1.8, 8.2) | 1 / 0 / 0 | cover match | 0 / 1 / 1 | the pair's narrowest is 1.4 m at the other corner: narrow. Along the key's line the corner was missed and the side read 4 m |
| 3 | Extra stroke 2 m from a wall | wall (0,0)–(10,0) → plus a stroke (5,2)–(5,3) | 0 / 0 / 0 | wall FP 1 | 0 / 0 / 1, wall FP 1 | the stroke partners nothing; its 1.6 m gap to the wall is the same mistake |
| 4 | Extra cover 2 m from a wall | wall (0,0)–(10,0) → plus a 2 x 2 m low cover at (4,2) | 0 / 0 / 0 | cover FP 1 | 0 / 0 / 1, cover FP 1 | as row 3 |
| 5 | Door drawn shut | walls (0,0)–(10,0) and (12.6,0)–(22.6,0) (2.2 m, open) → plus a stroke (10,0)–(12.6,0) | 0 / 1 / 0 | none | same | the stroke runs along both walls, so it partners both: shut. It is not also an extra wall |
| 6 | Stroke across a door | door of row 5 → plus a stroke (11.3,−1)–(11.3,1) | 1 / 0 / 0 | wall FP 1 | 0 / 1 / 0 | the stroke turns 90° from both walls, so it partners nothing and the door reads without it. One mistake: the stroke |
| 7 | Extra crate in a doorway | door of row 5 → plus a 1 x 1 m low cover in it | 1 / 0 / 0 | cover FP 1 | 0 / 1 / 0, cover FP 1 | as row 6 |
| 8 | Gap drawn into a closed wall | wall (0,0)–(20,0) → (0,0)–(9,0) and (12.5,0)–(20,0) (3.1 m) | 0 / 0 / 1 | wall TP 1 | same | both pieces partner the one key wall, which has no gap with itself |
| 9 | Key wall drawn in two pieces | door of row 5 → left wall as (0,0)–(5,0) + (5,0)–(10,0), or overlapping, or with a 0.3 m pen gap | 1 / 0 / 0 | wall TP 2 | same | every piece partners the left wall; the door is read between any of them and the right wall. A pen gap under 0.5 m is shut: nothing |
| 10 | Reading piece that pairs to nothing | door of row 5 → right wall drawn 1.5 m to the side | 0 / 0 / 0 | wall FN 1, FP 1 | 1 / 0 / 0 | nothing stands for the right wall, so the door is not scored, narrow or open (the wall's miss is the count); the gap to the misplaced piece is not an extra |
| 11 | Door's wall missing | door of row 5 → right wall left out | 0 / 0 / 0 | wall FN 1 | 1 / 0 / 0 | as row 10; replaces the earlier row "Door's wall missing: opening match" |
| 12 | Pair in the 4–5.5 m band | walls (0,0)–(10,0) and (14.8,0)–(24.8,0) (4.4 m) → drawn 3.4 m apart | 0 / 0 / 0 | none | same | the band is per pair: neither opening nor extra |
| 13 | Two gaps between one pair | wall (0,0)–(20,0) and a wall bent 17° (0,2.5)–(10,4)–(20,2.5): 2.1 m at each end, open → left end drawn at (0,1.6), 1.2 m | 1 / 1 / 0 | none | 1 / 1 / 0 | each key gap takes the pair's reading gap nearest it: the left end is a miss, the right a match. The narrowest alone would give 0 / 2 / 0 |
| 14 | Corner left open | walls (0,0)–(10,0) and (10,0)–(10,10) → second wall from (10,1.2) (0.8 m) | 0 / 0 / 1 | none | same | the key's two walls touch: no gap, so the reading's is extra |
| 15 | Short wall missing between two others | (0,0)–(10,0), (10,0)–(10,3), (10,3)–(20,3) → the middle one left out (2.6 m) | 0 / 0 / 1 | middle wall dropped | same | in the key the middle wall stands between the other two: no gap |
| 16 | Cover drawn as walls with an open corner | 4 x 4 m low cover → its outline as four walls, one corner 1.1 m open | 0 / 0 / 0 | cover FN 1 | 0 / 0 / 2 | the walls partner the missed cover; gaps between them are its miss |

On the 40 generated sketches (code arm) this rule gives 3 extra openings (before: 58) and 5 opening misses (before: 15); opening F1 0.969. The extras: a wall the reader left out over 2.3 m (ring-whiteboard), a 0.53 m break in a wall (slabs-whiteboard), and a gap through a 0.07 m split the reader left where three walls meet (rooms-tablet). The misses: four key gaps within 0.15 m of the 2 m line (arena-paper 2.01 m, arena-digital 2.09 m, ring-digital 2.13 m, slabs-tablet 1.86 m) and a 1.73 m slot between two covers the reader drew about 0.3 m short at their corners (slabs-whiteboard, read 2.4 m). Two openings of bunker-digital, whose left side the reader lost, are not scored. The 8 hand-drawn paper photos: 22 openings, all matched, no extras.

## How the less obvious cases count

- **One mistake, one count.** A gap drawn closed is the opening's miss; the stroke across it is not also an extra wall. A gap drawn into a closed wall is one extra opening; the wall's length inside it is not also missing, and a key wall wholly inside it (a short wall between two others, left out) drops out of the count. A cover read as walls is the cover's miss; the walls along its outline are not extras. A shape read as the other kind (a small room of walls read as a cover) is the key item's miss only.
- **Misplaced pieces count twice**, as in any detection F1: a wall 1.5 m from where it should be is a miss where it belongs and an extra where it is. A strongly bent wall is partly covered (partial) and its bulge is an extra stretch.
- **Splits and overlaps cost nothing:** recall is per key wall, and an extra is only reading wall that no key wall supports, so a wall drawn in two pieces or with two strokes scores as one wall.
- **A partial cover** (right place and height, less than 90 % of the key outline within 0.8 m) earns the larger of two shares: the key outline within 0.8 m of the reading's (the wall measure; it grades a shape drawn a little off), and the shared area over the larger area (it grades a shape drawn the wrong size, whose outline lies wholly off). A 4 x 4 m crate drawn 2 x 2 m earns 0.25 (area), a 2 x 2 m crate 1.4 m off along its diagonal (1 m each way) 0.38 and 1.4 m off along one side 0.59 (outline; 0.40 and 0.60 exact, the 0.05 m outline sampling gives the lower), a 1 x 6 m crate turned 90° 0.37 (outline). Overlap alone (IoU) would mark down a small crate 0.5 m off, which the wall rule accepts.
- **Height wrong is a miss**, not partial: full cover blocks sight and low does not, so rules 2, 5 and 8 and the bots' fights change.
- **A marker across a wall** from its key point is a miss even within 1.5 m: line of sight and walk times from it change.
- **Letter strokes left as walls** are extras: removing them is the reader's job (#138, #214).
- **What is compared:** the layout `read_markers` returns, after the count check, with the read stage's questions (block or room, wall under a letter, outside the map) left unanswered. `outside` and `fence` are ignored; the reader sets neither.
- **The code-only arm** has unlabelled marker blobs, so it scores marker places only: each key marker needs one blob or cutout within 1.5 m, not across a wall. Labels are scored only in the code + Jev arm.

## What the eight key maps must avoid

No tolerance keeps the game the same next to a limit, so the keys stay clear of them, for a hand slip of 0.5 m and a photo framed at 0.75 to 1.33 of the key's scale:

- open gaps of 3 m clear or more, so both sides slipping 0.5 m inward still leave 2 m;
- narrow gaps of about 1.25 m clear, so one side slipping 0.5 m either way stays narrow. Both sides slipping the same way can still flip it, and at a 0.75 framing a gap slipped to 0.75 m nears the reader's bridge (collinear stroke ends under 1 m apart, about 0.6 m clear): those are expected misses;
- low covers with a longest side of 5 m or less, full ones of 10 m or more (none between: at that framing 5 to 10 m crosses the reader's 7.2 m);
- markers at least 2 m from a wall or cover, so a 1.5 m slip never crosses one.
- obstacle pairs under 4 m clear only where an opening is meant, and none between 3.5 and 4 m; pairs 4 to 5.5 m clear are allowed, the scorer ignores them (above).

The keys' narrow case (03-rooms) is a 2.2 m crate in each room's door, 1.3 m clear of the wall end. A narrow door between two walls fails rule 9 on a fair key: walking round a wall piece of 8 m or more (shorter reads as a letter) is over its 10 m detour. Beside the crate rule 9 passes up to a 2.3 m crate and fails from 2.4 m; a 2 m crate drawn with a 1.5 mm pen reads as a letter, so the guide asks for lines 1 mm or thinner.

## How the scorer fills the gaps the rule leaves (#689)

Code: `backend/app/evals/sketch_match.py` (the rule), `sketch_fit.py` (the fit), `sketch_eval.py` (the command). Nothing here changes a confirmed number.

- **Frame:** everything is scored in the reading's metres (the photo's 80 m width). A generated sketch's key is its `truth_image`; a photo's key is the layout moved by the fit, scale included. The 0.8 m, 1.5 m and class limits act in that frame, as the reader's own limits do.
- **Extra stretches:** reading wall that no key wall supports (within 0.8 m and under 20°) is walked every 0.05 m; points within 0.5 m of each other are one stretch, and it counts when its far ends are 0.5 m apart or more. A stretch near a missed opening or a missed cover's outline (within 0.8 m) is not an extra.
- A key cover's partial credit uses the exact overlap of the two shapes.
- **Extra cover:** an unpaired reading cover whose outline lies 90 % within 0.8 m of key walls is the walls' miss, not an extra cover.
- **Letter mistake:** a cutout whose label differs from the key marker it stands on (within 1.5 m; none: "other"), or that got no answer. The count check **catches** it when it asks the user instead of returning a layout; a swapped A and B passes it.
- **Count check fails:** the sketch is not scored in the code + Jev arm (walls, covers and markers), and is counted as a count failure.
- **Code-only arm:** walls and covers are the reading's as they are, so a letter drawn as a closed shape or as strokes is an extra; markers need a blob or cutout within 1.5 m.
- **Fit:** made once per photo on the code reading, so both arms share it. It lands on a key moved by a plain scale, turn and offset within 0.01 m. The 0.1 m check on generated sketches is under Alignment. The fit's mean and 90th percentile distance are logged per photo, which shows a slight keystone.
