# Fix rounds: a wall cut never leaves a short piece standing alone

**Decided (2026-12-04, #617), confirmed by the user on 2026-12-04.** Found in the second live run of the whiteboard sample: round 4 offered "Open a 2 m gap in the wall 4.3 m below X". The gap is centred 1.5 m from the wall's free end and is 2 m wide, so it left a **0.5 m** piece standing on its own (the ticket says 1.5 m: that is where the gap's centre sits). It was the agent's own proposal, not a variant. The check let it through: a piece left by a cut had to be at least 0.5 m, wherever it stood.

Code: `settle_cuts` and the round check in `app/fixes/actions.py`; the agent's answer is settled before its round check (`answer.py`), so options, cards and the fix memory carry the shortening. Tests: `test_fix_wall_cuts.py`, one per case row.

## The rule

A cut is `open_gap` or `shorten_wall`. Each piece of wall it leaves is either **joined** or **alone**:

- **Joined:** the piece touches another wall, within a wall's thickness: the two centre lines come within 0.4 m. Either the piece's kept end sits on another wall (a corner, a T, or the next piece of a wall drawn in pieces), or another wall's end sits on the piece (a T into it), or a wall crosses it. Judged against the other walls as the proposal's other actions leave them: a wall it removes is gone, a wall it shortens or cuts counts by its pieces as far as they lie on that wall, a wall it adds counts. A piece joins only a group of walls at least 2 m long in all (the alone minimum, user's decision 2026-12-04): the walls and pieces it touches, and all linked to them through joins within 0.4 m, not counting the piece itself. Two 0.5 m stubs meeting at a corner are a 1 m group: the L stands alone and snaps. A crooked wall traced in short strokes, or a 1.61 m wall touching longer walls, still holds a piece. Covers don't join: a stub by a crate still stands alone.
- **Alone:** anything else. Its cut end is always free, so a piece is alone exactly when nothing touches it.

The shortest piece that may stay: **joined 0.5 m** (unchanged: a door next to a corner is normal), **alone 2.0 m** (new, config `wall_piece.alone_min_length_m`). A 3.5 m high wall under 2 m long on its own reads as a post, not a wall, and is no wider than the narrowest passage rule 9 allows.

What happens to a cut that leaves a shorter piece:

1. **One piece too short (gap): snap.** The stub goes with the gap: the gap runs on to that end of the wall, so the change becomes "shorten the wall from that end" by stub + gap width. Everything the proposal asked to open stays open; the opening is wider by the stub. The card shows the shortening ("shorten the wall 4.3 m below X by 2.5 m"), its cost is the same (5), and it is validated and played like any proposal. If validation refuses it, the option is dropped with that reason; the asked cut is not played instead.
2. **Both pieces too short (gap): refuse.** Snapping would remove the whole wall, which is `remove_wall`, a different change at a different cost. Reason: "wall 0 is 5.0 m long: a 2.0 m gap at 2.5 m leaves a piece of 1.50 m standing alone (at least 2 m); remove the wall instead".
3. **Shortening too far: refuse.** A shortening leaves one piece; snapping it would also remove the wall. Same reason.
4. **The opening may pass the gap's 6 m maximum** after a snap (at most 6 + 2 m): it is then a shortening, which has no width cap.
5. **Variants are not snapped.** A version that moves the gap 1 m and leaves a short piece is refused like any other and not played.
6. **The agent's check tool refuses, the round snaps.** When the agent checks a cut that leaves a short piece, the tool refuses it with the reason ("... leaves a piece of 0.50 m standing alone (at least 2 m); shorten the wall from that end instead"), so it can propose the shortening itself. An answered proposal that still has one is snapped by code before validation. A gap that runs past the wall's end with its centre on the wall snaps the same way (it was refused before); a gap centred off the wall stays refused.
7. **Gaps in walls that meet settle together.** Each gap is judged against the other cuts as already settled, and settling repeats until nothing changes (at most once per action: a gap only ever becomes a shortening). The result doesn't depend on the order of the actions. The repeat matters when a stub under 0.5 m that another wall holds is all that links a second piece to that wall: once the stub goes with its gap, the second piece is judged again and may stand alone.

The prompt names both minimums (#624): the action lines for `shorten_wall` and `open_gap` read "pieces left at least 0.5 m where they touch another wall, 2 m standing alone". The code builds the line from `wall_piece.min_length_m` and `wall_piece.alone_min_length_m` (`_limit` in `answer.py`), so the prompt file's text is unchanged; its version went from 4 to 5 because the request the model reads changed. The line changes every recorded round-4 request, so those recordings were re-recorded on 2026-12-04; no recording holds a gap or shortening, so the refusal text changes none of them.

## Cases

Wall lengths in m; the gap's centre is measured from end a (`at_m`). Minimums: joined 0.5 m, alone 2.0 m.

| # | Wall, ends | Cut | Pieces left (a side / b side) | Result |
|---|---|---|---|---|
| 1 | 12, both free (the live case) | gap 2 m at 1.5 | 0.5 alone / 9.5 | Snap: shorten from a by 2.5 m; a 9.5 m wall stays |
| 2 | 12, both free | gap 2 m at 2.5 | 1.5 alone / 8.5 | Snap: shorten from a by 3.5 m |
| 3 | 12, both free | gap 2 m at 3.0 | 2.0 alone / 8.0 | As asked (2.0 m is allowed) |
| 4 | 12, a at a corner | gap 2 m at 1.5 | 0.5 joined / 9.5 | As asked: a door by the corner |
| 5 | 12, a at a corner | gap 2 m at 1.2 | 0.2 joined / 9.8 | Snap: shorten from a by 2.2 m (today: refused) |
| 6 | 12, both free; another wall's end meets it 0.8 m from a | gap 2 m at 2.5 | 1.5 joined (the T) / 8.5 | As asked |
| 7 | 12, a meets the next piece of the same drawn wall | gap 2 m at 1.5 | 0.5 joined / 9.5 | As asked: it reads as part of the longer wall |
| 8 | 5, both free | gap 2 m at 2.5 | 1.5 alone / 1.5 alone | Refused: remove the wall instead |
| 9 | 5, a at a corner, b free | gap 2 m at 2.5 | 1.5 joined / 1.5 alone | Snap: shorten from b by 3.5 m; a 1.5 m return at the corner stays |
| 10 | 12, both free | gap 6 m at 4.5 | 1.5 alone / 4.5 | Snap: shorten from a by 7.5 m (past 6 m: allowed, point 4 above) |
| 11 | 6, a free | shorten b by 4.5 | 1.5 alone | Refused: remove the wall instead |
| 12 | 12, both free; variant of row 3 with the gap 1 m nearer a | gap 2 m at 2.0 | 1.0 alone / 9.0 | That version is refused and not played; row 3 plays |
| 13 | 12, a at a corner that the same proposal shortens 3 m away | gap 2 m at 1.5 | 0.5 alone (3 m from the corner wall) / 9.5 | Snap: shorten from a by 2.5 m |
| 14 | 12, both free | gap 2 m at 0.5 (runs 0.5 m past end a); or at 11.5, past end b | 0 / 10.5; or 10.5 / 0 | Snap: shorten from that end by 1.5 m (refused before) |
| 15 | 12, a at the corner with wall 1 (10 m, its end b at the corner) | gap 2 m at 1.5, and wall 1 gap 2 m at 8.8, in either order | 0.5 alone / 9.5; wall 1: 7.8 / 0.2 alone | Snap both: wall 0 shorten from a by 2.5 m, wall 1 from b by 2.2 m (refused before) |
| 16 | as row 15 | gap 2 m at 1.5, and wall 1 gap 2 m at 8.5, in either order | 0.5 / 9.5; wall 1: 7.5 / 0.5; the two 0.5 m stubs meet at the corner | Snap both: an L of two stubs stands alone. Wall 0 from a by 2.5 m, wall 1 from b by 2.5 m |
| 17 | as row 15 | gap 2 m at 1.5, and wall 1 gap 6 m at 9.0 (runs 2 m past the corner) | 0.5 alone / 9.5; wall 1: 6.0 / 0 | Snap both: nothing past wall 1's end joins wall 0's stub. Wall 0 from a by 2.5 m, wall 1 from b by 4 m |

## A new wall standing alone (#658)

**Confirmed by the user (2026-12-04), all recommended answers.** `add_wall` allowed 1 m and up wherever the wall stands. The rule above says a wall under 2 m on its own reads as a post; the same holds for a wall the agent adds.

Code: `settle_new_walls` and the round check in `app/fixes/actions.py`, beside the cut code (same `_held` and `_others`); `rule_check` refuses through the round check; the map text's rule 3 screen is lengthened in `_Screens` (`describe.py`). Tests: `test_fix_lone_new_walls.py`, one per case row.

### The rule

- A new wall is **joined** or **alone** exactly as a piece left by a cut (above, same code): it touches, within 0.4 m between centre lines, a group of walls at least 2 m long in all, not counting itself. Judged against the walls as the proposal leaves them: removed walls gone, cut walls in their settled pieces, its other new walls as drawn. Covers don't join.
- Shortest new wall: **joined 1 m** (unchanged, `add_wall.min_length_m`: a short return off a wall's end is how the agent extends a wall), **alone 2 m** (the cut piece's number, `wall_piece.alone_min_length_m`; no new setting).
- **What happens: the tool refuses, the round lengthens**, the split cuts use:
  - The agent's `rule_check` refuses it: "a new wall 1.60 m long touching no other wall reads as a post (at least 2 m standing alone); make it at least 2 m or join it to a wall". Round 4 has no cover actions, so the reason can't suggest cover.
  - An answered proposal that still has one is lengthened by code to 2 m, both ends moved out evenly so the centre stays where the agent put it. Same cost (5); the card shows the 2 m wall; it is validated and played like any proposal: a refused spot is snapped as for any new wall (a snap that leaves it short and alone is not used), otherwise the option is dropped with the reason. The short wall is not played instead.
  - **Order:** cuts settle first, judged against the new walls as drawn; then every new wall is judged against the settled cuts and the other new walls as drawn, in one pass. Lengthening only adds wall, so no cut becomes short again.
  - **The screen the map text offers for rule 3** follows the same rule: a lone one-piece screen under 2 m is offered lengthened to 2 m. The recorded screens are 2.9 and 7.3 m, so no request changes.
  - **Variants are not lengthened:** a version that moves a lone wall's end 1 m in and leaves it under 2 m is refused and not played, as for cuts (point 5).
- Why lengthen, not refuse: the one short new wall recorded so far was on a card that played fine. Lengthening it by 0.4 m keeps the card and costs no model call; refusing drops it and may spend the round's second call. Refusing is simpler (no order to fix, the agent's geometry never changes) and was the alternative the user turned down.

### Cases

An existing 30 m wall runs along y = 0. "Joined" is what the cut rule's code (`_held`) says for each row.

| # | New wall | Touches | Joined? | Result |
|---|---|---|---|---|
| 1 | 1 m, open floor | nothing | alone | Lengthened to 2 m, 0.5 m each end |
| 2 | 1.6 m, 3.4 m from the nearest wall (the recorded case) | nothing | alone | Lengthened to 2 m, 0.2 m each end |
| 3 | 2.0 m, open floor | nothing | alone | As asked |
| 4 | 1 m from the 30 m wall's end, in line (continuing it) or at a corner | the 30 m wall | joined | As asked |
| 5 | 1 m, one end on the middle of the 30 m wall (a T) | the 30 m wall | joined | As asked |
| 6 | 1 m, end 0.3 m from the wall's centre line (the walls overlap) | the 30 m wall | joined | As asked |
| 7 | 1 m, end 0.5 m from the wall's centre line (a 0.1 m slit) | nothing | alone | Lengthened |
| 8 | 1 m, end on an existing 1.5 m wall with free ends | a 1.5 m group | alone | Lengthened |
| 9 | two new 1.6 m walls in an L, touching only each other | the other one, 1.6 m | both alone | Both lengthened; they run 0.2 m past each other at the corner |
| 10 | new 1 m and new 3 m walls in an L | the 1 m: the 3 m wall | joined (the 3 m is long enough) | As asked |
| 11 | three new 1 m walls end to end | each end one: the middle and the far end (2 m) | the ends joined, the middle alone | The middle is lengthened to 2 m and overlaps its neighbours |
| 12 | 1 m, touching only a wall the same proposal removes | nothing | alone | Lengthened |
| 13 | 1.6 m, on the free end of a wall the same proposal opens a gap in, leaving a 1.5 m stub | the stub | alone once the stub goes | The cut settles first: the stub, held only by a 1.6 m wall, goes with the gap. Then the new wall stands alone and is lengthened to 2 m |
| 14 | as 13, but the new wall is 2.0 m | the stub | the stub is held, the wall is 2 m | As asked: an L of 1.5 + 2 m |
| 15 | a variant of a lone 2.5 m new wall with one end 1 m in (1.5 m), or of a lengthened 2 m wall (1 m) | nothing | alone | That version is refused and not played; the original plays |
| 16 | wall 1 (12 m) shortened to a 1.5 m stub at its free end, and a new 1.6 m wall on that end | the stub, held only by a 1.6 m wall | the stub alone | Refused as asked: the cut is judged against the new wall as drawn, so lengthening it to 2 m never rescues the shortening (follows from the order above) |

### Recorded runs

- **When the rule was written, no card changed.** No recorded answer had a new wall under 2 m: 22 new walls in the replayed recordings then (shortest 2.94 m), 15 in the memory eval's (shortest 5.39 m), and none of the 53 the agent tried through `rule_check`. After #654's and this ticket's re-records the three runs have one new wall (11.3 m) and three 12.005 m walls refused by the 12 m cap; none under 2 m.
- The 1.6 m card was in the recording made for #624 and #627: one round-4 answer of no cover on A put five lone 1.6 m walls (3.4 to 5 m from the nearest wall) across its three proposals. #634's re-record replaced it.
- **Re-record:** the prompt's `add_wall` line now reads "length 1-12 m, 2 m standing alone" (built from config like the cut lines; prompt file version 5 to 6), so every round-4 request changes. After #654's re-record only no cover on A reaches round 4 (paper ends in round 3, X near B in round 2): 22 requests replayed, 12 live, $0.008639 of Luna, with the user's OK. The memory eval's recordings are not replayed by the tests and are not re-recorded.

### The user's answers (2026-12-04)

1. A new wall standing alone must be at least 2 m, with the cut piece's meaning of "alone" and the same config key.
2. A short lone new wall: the agent's check tool refuses it, the round lengthens it to 2 m around its centre (cost stays 5).
3. A joined new wall keeps the 1 m minimum: a 1 m return off a wall's end is a normal way to lengthen a wall.
4. Row 11 is accepted: the middle of three 1 m walls counts as alone, because a wall is not counted when linking through it. The agent can draw one 3 m wall; changing it would change the cut rule too.
5. Row 13: cuts settle first, then lone new walls are judged in one pass, so lengthening never undoes a settled cut.
6. The prompt's `add_wall` line names the minimum, so the agent proposes 2 m walls itself instead of learning it from refusals.
7. The rule 3 screen the map text suggests is lengthened too when it is a lone one-piece screen under 2 m, so the map text never suggests a wall the round would change.

Lengthening is by `settle_new_walls`, run after `settle_cuts` in the answer check; each wall is judged against the others as drawn, so the order of the actions does not matter. A bent screen (more than one piece) is left as it is: its pieces join each other. A screen's ends are printed to a tenth of a metre, so the screen is grown until the printed ends are at least 2 m apart.
