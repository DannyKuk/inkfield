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

The prompt names both minimums (#624): the action lines for `shorten_wall` and `open_gap` read "pieces left at least 0.5 m where they touch another wall, 2 m standing alone". The code builds the line from `wall_piece.min_length_m` and `wall_piece.alone_min_length_m` (`_limit` in `answer.py`), so the prompt file's text is unchanged; its version went from 4 to 5 because the request the model reads changed. The line changes every recorded round-4 request, so no cover on A's round 4 was re-recorded on 2026-12-04 (the other runs never reach round 4 with that line); no recording holds a gap or shortening, so the refusal text changes none of them.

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
