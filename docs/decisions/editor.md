# Editor: editing rules

**Decision (2026-11-28, #336; confirmed by the user 2026-11-29):** how the map editor ([ui.md screen 7](../ui.md#7-map-editor-17)) places, drags, joins and erases things, and what it refuses. The editor code (`frontend/src/lib/editor/`) follows this table, and its unit tests are these rows. What saving does to a run is decided in `editor-runs.md` (#337).

## Numbers

| Name | Value | Why |
|---|---|---|
| Grid | 0.5 m, halves round up (12.25 → 12.5) | same as the walk grid of the rules |
| Reach | 10 screen pixels, limit included: 1 m at 10 px per metre (an 80 m map in an 800 px panel), 0.5 m at 200% zoom | one number for snapping to wall ends, picking and erasing; the same on screen at any zoom. The examples below use 10 px per metre |
| Joint | wall ends less than 0.4 m apart, step by step, limit excluded; never both ends of one wall | rests on wall thickness: round ends under 0.4 m apart overlap and build as one corner. The samples' joined ends are 0.1–0.22 m apart and they show no intended separate ends under 0.6 m (the 0.5 m paper pairs are the open corner of cover shapes read as walls; the 0.6 m digital pair is one stroke traced as two lines) |
| Inside a wall | 0.2 m or less from its centre line, limit included | walls are 0.4 m thick |
| Touch slack | 0.01 m: a distance within 0.01 m of a limit counts as exactly at it, so it is in where the limit is included (reach 1.009 m: in) and out where it is excluded (joint 0.395 m: out) | so float noise (10.5 − 10.3 = 0.19999…) never flips a case |
| Map edge | no slack: `0 ≤ x ≤ width`, `0 ≤ y ≤ depth`, as the backend checks it | a reader map can be 80 × 53.333 m, not a multiple of 0.5 |

## Principles

- **Only the point being placed or dragged snaps.** Opening the editor changes nothing; a point nobody touched keeps the exact value the reader gave it.
- **An edit is refused only for a problem it creates.** A problem already on the map (a zero-length wall from the reader, a marker on a stroke) is left to the rule checks.
- **A refused edit changes nothing** and is not an undo step: the click adds nothing, or the dragged item goes back where it started. The reason shows in a tooltip at the cursor.
- Every finished edit is one undo step: a wall or fence, a closed cover, a marker placed or moved, a drag, an erase.

## Snapping

| Situation | What happens |
|---|---|
| Click at (12.4, 14.6) with a wall end at (12.3, 14.7) | lands on (12.3, 14.7): a wall end within reach wins over the grid |
| Click at (14.0, 14.7), nearest wall end 1.7 m away | lands on the grid: (14.0, 14.5) |
| Two wall ends within reach | the nearest one wins |
| Grid point within reach of a wall end (1.0 m away counts) | can't be picked at this zoom (the wall end wins); zoom in and the reach shrinks |
| Placing a cover corner | snaps to the grid and to wall ends, like a wall end |
| Placing, moving or dragging A, B or X | grid only (a marker on a wall end would be inside the wall) |
| Cover corners and markers near the cursor | don't attract anything; only wall ends do. One exception: the first corner of the cover being drawn, to close it |
| Dragging a wall end | snaps, but never to the ends being dragged nor to the same wall's other end (so short walls can still be adjusted) |
| Moving a whole wall or cover by its middle | the *move* snaps, in 0.5 m steps; the points keep their shape. A reader cover corner at (20.3, 15.1) moved by (2.2, -0.1) lands on (22.3, 15.1) |
| Cursor inside the map, snapped point past the edge | clamped to the edge. On an 80 × 53.333 m map a click at (40, 53.3) snaps to 53.5 and lands on (40, 53.333) |
| Cursor outside the map | refused (see Refused) |
| Whole-shape move whose 0.5 m step pushes a point past the edge, though the unsnapped move stays inside | the move is cut so that point lands on the edge: a corner at y = 52.9 moved by 0.4 (step 0.5) lands on 53.333 |
| No key turns snapping off | later, if the user asks for it |

## Wall chains (Wall tool)

The Wall tool has a **Full / Low** choice (2026-12-03, #529), Full to start. Full draws the walls below. **Low draws a fence line**: each segment is one low cover with `fence: true`, the same shape the fix rounds' fences have, so the rules treat it as today's fence. Everything in the table (chain, closing, fold-back, snapping to wall ends) is the same for both.

| Situation | What happens | Reason shown |
|---|---|---|
| First click | starts a chain at that point; nothing is added yet | |
| Each next click | adds a wall from the last point to this one; the chain goes on from here | |
| Click on the chain's first point (it snaps there) after 2 or more walls | adds the closing wall and ends the chain: a closed room | |
| New wall folds back along the chain's last wall (e.g. a click on the previous point, or on the first point after 1 wall) | refused; the chain goes on | That wall would lie on top of the last one. |
| Click on another wall end | adds the wall, joined to that end; the chain goes on | |
| Click on the last point again (a double-click) | ends the chain; no wall is added | |
| Esc, right-click or another tool | ends the chain; the walls already added stay | |
| Undo during a chain | ends the chain and removes its last wall; with no wall yet it only ends the chain | |
| End near the middle of another wall | no snap to wall middles; an end within 0.2 m of another wall's line touches it, so the T-junction is closed | |
| Wall crossing a wall or a cover | allowed | |

### Fence lines (Wall, Low)

| Situation | What happens | Reason shown |
|---|---|---|
| A segment from a to b | a low cover of 4 corners: a to b widened by 0.199 m each side (0.398 m, just under a wall), corners rounded to 1 mm, `fence: true` | |
| Segment after the first of a chain, and the closing one | its start (and the closing segment's end) runs on 0.199 m past the point, so a corner of a traced room has no notch | |
| Fence along the map edge | each corner is held inside the map, so the fence is half as thick there | |
| Segment over a marker | refused | That would put A inside a cover. |
| Full / Low changed during a chain | the chain ends; the fences already added stay | |
| Select, Erase | a fence is a cover: picked inside it or by a corner, erased like a cover | |
| Wall and Cover | each keeps its own Full / Low | |

## Cover shapes (Cover tool, Full or Low)

One Cover tool with a Full / Low choice (Full to start; #529), in place of the two tools Low and Full.

Checked in this order, for placing and for dragging a corner: same spot, fewer than 3, no area, crossing. A line (0, 0), (1, 0), (2, 0) closed gets "no area".

| Situation | What happens | Reason shown |
|---|---|---|
| Each click | adds a corner | |
| Click on the first corner (within reach; it wins over a wall end) with 3 or more corners | closes the shape; the cover is added as one step | |
| Click on the first corner with fewer than 3 corners | refused | A cover needs at least 3 corners. |
| Click on, or drag a corner onto, a corner already placed (not the first while drawing) | refused | Two corners can't be in the same spot. |
| New edge, or the closing edge, crosses or touches an edge that isn't its neighbour, or folds back along its neighbour | refused | Cover edges can't cross each other. |
| Closing (or dragging a corner so) all corners are on one line | refused | This cover has no area: its corners are in a line. |
| Esc or another tool | the unfinished shape is dropped | |
| Full and Low | same rules; only `height` differs | |

## Dragging (Select tool)

| Situation | What happens |
|---|---|
| What a press picks, nearest first in each group | marker (on its badge or within reach) → wall end or cover corner → wall line → inside a cover |
| Drag a wall end | the whole joint moves: every wall end linked to it by steps under 0.4 m goes to the one new point (they become exactly equal). A joint never takes the grabbed wall's other end, so a wall under 0.4 m long (or zero-length) is dragged by its nearer end and the other stays |
| Sample: digital-sketch wall ends at (7.3, 31.3), (7.2, 31.1), (7.2, 31.5) | one joint: (7.3, 31.3) is 0.22 m from each of the others; those two are 0.4 m apart and linked only through it; dragging any of them moves all three |
| Drag a wall end onto another wall end | snaps there; from now on they are one joint |
| Pull a joint apart | not a drag; erase one wall and draw it again |
| Drag a wall by its line | the wall moves in 0.5 m steps; the joined ends of other walls move by the same step and keep their small offset (0.1–0.22 m stays), so corners stay joined |
| Drag a cover corner | that corner snaps; the others stay. Refused like placing: same spot, no area, crossing |
| Drag inside a cover | the cover moves in 0.5 m steps |
| Drag ends where it started | nothing changes; not an undo step |
| Drag onto a refused spot | the item shows in red with the reason; released there it goes back |
| Esc during a drag | the item goes back |

## Erasing (Erase tool, or Delete on the selected item)

Erase and Delete remove a whole item: a selected wall end removes its wall (not the joint's other walls), a selected cover corner removes the cover.

| Situation | What happens |
|---|---|
| Click 0.8 m, or exactly 1.0 m, from a wall's line | the wall is erased (within reach, limit included) |
| Click 1.2 m from everything | nothing happens, no message, no undo step |
| What a click erases, first match wins | a marker → a wall (end or line) → a cover (corner, edge or inside) |
| Click on a joint | only the wall whose line is nearest (on a tie the last drawn); the other walls of the joint stay |
| Erase A, B or X | allowed; the map goes back to "markers missing" (below) |

## Moving a marker (A, B, X tools)

The A, B or X tool with that marker already on the map **moves it** to the click (#529); it no longer refuses. The click is checked as placing is: outside the map, then inside a wall or a cover (the reasons in the table below). It lands on the grid like a placed marker. A click on the marker's own grid spot changes nothing and is no undo step; a move is one step. Select still drags a marker.

## Refused, with the words shown

Checked in this order; the first that fails is shown.

| Situation | Example (80 × 60 m map) | Reason shown |
|---|---|---|
| Cursor outside the map, or a whole shape moved past the edge unsnapped | click at (80.4, 10); a cover dragged so a corner leaves the map. (79.9, 10) is inside and snaps to (80.0, 10), on the edge: fine | That's outside the map (80 × 60 m). |
| Zero-length wall | a wall end dragged onto the grid point of its other end | A wall needs two different ends. |
| Chain wall on the last one | see Wall chains | That wall would lie on top of the last one. |
| Self-crossing cover (its other cases and their order: Cover shapes) | a corner dragged across the opposite edge | Cover edges can't cross each other. |
| Marker inside a wall | wall (10, 10)–(20, 10): A at (15, 10) refused, (15, 10.5) fine; a reader wall at y = 10.3: A at (15, 10.5) refused (0.2 m from its line) | A can't stand inside a wall. |
| Marker inside a cover | cover (20, 15)–(24, 19): A at (22, 17) or on its edge (24, 17) refused; (24.5, 17) fine | A can't stand inside a cover. |
| Wall or cover over a marker | a wall drawn or dragged through A; a cover closed around X | That would put A inside a wall. / That would put X inside a cover. |

## Blank map and missing markers

- **Draw a map** opens a blank map of **80 × 60 m** (the size in design §5 and the wireframe; the paper sample's size). The size is fixed for now.
- Blank means no walls, no covers, no markers, `theme` null, `outside` empty, no photo. The hint says "Pick a tool and click on the map to start."
- **Until A, B and X are all placed** (on a blank map, or after erasing one): no rule check is called; the rules panel says "Place A, B and X to check the rules."; Save is off, with the tooltip "Place A, B and X first." The layout contract needs all three, so the editor never sends a layout without them.
- When the third marker is placed, the rules are checked and Save turns on.

## Readings fixed while writing the code (#338)

Where the table is silent, the code does this. Each is a unit test.

- **Moved items and "a problem it creates":** a wall or cover that is moved or dragged is refused only for a problem it did not have before the drag (a zero-length wall, a marker under it, a cover problem of a kind it did not have), also when it is dragged by a corner or an end. A marker, and anything newly drawn, is judged outright.
- **Ties:** equal distances go to the item drawn last (within one wall, end b over end a). Snapping, picking and erasing alike.
- **Marker badge:** its radius is an input of the view (default: reach).
- **Half steps:** whole-shape moves round halves up on both signs: -0.25 gives 0, -0.75 gives -0.5.
- **"No area":** all corners on one line. A bow-tie whose areas cancel is a crossing, not "no area".
- **Select picks a cover** only from inside it (the edge is picked by Erase, which also takes corners). Erase takes the nearest cover, a click inside one counting as distance 0; ties go to the last drawn.
- **Whole-shape moves:** the "past the edge" test covers every moved point, also the joined ends of other walls.
- **Drag position:** a drag keeps the grab offset: the dragged point goes to snap(its original spot + the cursor's move), so a marker grabbed on its badge off-centre does not jump. With the cursor back at the press point the item is exactly its original (nothing snaps, no undo step).
- **Cursor off the map:** refused for every drag, whole-shape moves included, as well as for clicks.
- **Snapped onto a wall end outside the map:** refused as outside the map.
- **Undo and redo:** during a half-drawn cover, undo drops the shape and touches no history; redo drops the shape or chain first, then redoes. During a drag both do nothing.
- **Reason words:** "an A", "a B", "an X"; the map size prints with one decimal at most (80 × 53.3 m).

## Canvas (#339)

- **Zoom:** 100% shows the whole map with a margin of 1/40 of its longer side, so a point on the edge can be clicked. 100% to 800%; scroll zooms around the cursor, the Zoom buttons around the middle, and the percentage button goes back to 100%. The window never leaves the map and its margin.
- **Pan:** hold Space and drag, or drag with the middle button; with the Select tool, pressing empty ground while zoomed in also drags the map along. Over the map Space only pans (it does not scroll the page or press a focused button); it stops counting as held when the window loses focus.
- **When a tool acts:** on pointer down (a click draws at once). Right-click ends the chain or drops the unfinished cover.
- **Status line:** shows the cursor itself in metres at 0.1 m for every tool (not the snapped point, which is drawn on the map), "Cursor off the map" outside the map, the snap size and the map size.
- **Refusals:** the reason shows in a tooltip next to the cursor for 2.5 seconds, and for as long as a drag is refused; a refused drag shows the item in red.


## Live rule results (#342)

- **When:** the rules are checked 300 ms after the last edit (the map as drawn, through `POST /check`), also once when the editor opens. A new edit cancels the wait and drops the answer to the older map, even one that is already on its way.
- **While waiting:** the last result stays, faded, until the new one arrives; if the check fails, an alert with Try again shows over the faded last result.
- **Missing marker:** nothing is asked; the panel says "Place A, B and X to check the rules".
- **Bots:** always "Bots: not run yet" in the editor; they run on Save and re-check.

## Photo underneath (#344)

- **Source:** `GET /runs/{id}/sketch.png`, the picture the reader read. It is stretched over the whole map, corner to corner: its top-left is (0, 0) m and its bottom-right is `size_m` (the reader saves it as wide as the map). It does not take clicks and sits under the grid.
- **Controls:** a Photo switch and an opacity slider (5 to 100%, 40% to start). Off hides the picture and greys the slider. The choice is not kept between editor visits.
- **No photo:** a run that did not start from a picture (a drawn map, a sample layout) answers 404; the editor then shows no switch, no slider and no picture.

## Save and re-check (#346)

- **Button:** Save and re-check is on once the map has A, B and X and differs from how it opened. An unchanged map is sent only when the run failed or stalled, where saving is the way to restart it ([editor-runs.md](editor-runs.md) rows 8 and 9); on a finished run the server would refuse it as `no_change`, so the button stays off. While it is saving the button shows a spinner and "Saving…", Cancel is off and the tools and the canvas cannot be used, so nothing is edited that the save would drop.
- **Keys:** Ctrl or Cmd + S saves. It always stops the browser's own save dialog, but only saves when the button would be on, no text box has the focus and the discard question is not open. All editor keys are read in `lib/editor/keys.ts`.
- **Failure:** an alert says the map was not saved and why in plain words (server not reached, or the server's 409 reason, or a generic line); the editor stays open with every edit, and Save tries again.
- **After a 202:** the editor closes, the panel reads the layout again (an `edited` event counts like a finished Apply) and the line above the map names the new version ("Map version 3: Edited"). The event stream, closed at the old `finished`, is opened again; the server replays from the start and the app drops what it already shows.
- **Timeline:** at an `edited` event the timeline resets `finished`, `stoppedAs` and `error`, puts Check to Scene back to not started (Read stays done) and counts fix rounds from there, so each pass has its own count.
- **Base version:** the newest layout version when Edit map was pressed, sent as `base_version`; a stale one is the server's 409.
- **Layout:** the rules panel sits beside the canvas only when the editor itself is 48 rem wide or more (a container query, not the screen width), because the editor lives in half of the run view; narrower, the panel goes under the canvas.

## Keys and undo buttons (#340)

- **Keys:** the table in ui.md screen 7. V, W, C, A, B, X and E pick a tool; L and F pick Low and Full for the Wall or Cover tool (from any other tool they pick Cover with that height). Letter keys act only with no Ctrl, Cmd, Alt or Shift held; Backspace also deletes the selected item (the Delete key on a Mac keyboard). Esc cancels a drag, then the shape in progress, then deselects. Everything is read in `lib/editor/keys.ts`, from one listener in the editor.
- **Guards:** no key does anything while a text box has the focus, while the discard question or the shortcuts list is open, or while saving. Ctrl or Cmd + S still stops the browser's own save dialog in those cases. The photo slider does not count as a text box. A tool key is ignored while an item is being dragged. The editor also reads nothing while the pointer is locked in the 3D view (WASD walks there), while any other dialog of the page is open (a fix question can open over the editor), or while the focus is in another panel; only focus inside the editor or on the page itself counts.
- **Buttons:** Undo and Redo sit next to the tools and are off when there is nothing to undo or redo (and during a drag). Tooltips read "Wall (W): ..." and "Undo (Ctrl + Z)"; a Mac shows Cmd. The "Keyboard shortcuts ?" button and the ? key open the same list, which names the platform's key.
- **Not here:** the approval-strip keys (ui.md decision 6: 1 to 3, Enter, S) belong to the fix-round cards, not the editor.
