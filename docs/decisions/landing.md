# Landing page

## Replay data

The replay panel plays the whiteboard photo's saved run from static files in `landing/public/replay/` (2.6 MB, limit 3 MB). No backend, no model call. The files come from the two saved paths of the closed demo (#822: Approve and Skip in fix round 2).

| File | What |
|---|---|
| `whiteboard.json` | the whole run: maps, steps shared by both choices, then each choice's own steps and its final numbers (19 KB) |
| `bot-round.json` | the frames of one recorded bot round, the shape of the app's round frames plus `map`, `arrangement`, `team_at_spawn_a`, `team_at_spawn_b`, `winner_team` (23 KB) |
| `whiteboard.png` | the photo, no metadata chunks |
| `approve-industrial.glb`, `skip-industrial.glb` | the Industrial scene of each choice's final map |

**Source and script.** `landing/replay-source/whiteboard/{option_1,skip}.json` are the saved paths cut down to what the replay reads (the run's events, stage rows, kill maps, the other rounds' frames and the photo crops inside the reader question are dropped; no number is changed). `landing/replay-source/manifest.json` pins the photo and scenes by size and hash and records the commit they came from. `backend/scripts/make_replay_data.py` has two commands:

- `cd backend && uv run python -m scripts.make_replay_data` builds `landing/public/replay/*.json` from the source. Works without the demo branch.
- `... make_replay_data import <git ref>` re-cuts the source and copies the photo and scenes from a ref that holds `demo/seed/whiteboard/` (it was `issue-822-interactive-demo`). Only needed when the paths are recorded again.

`backend/tests/test_replay_data.py` rebuilds the files and compares them byte for byte, checks each number against the source, pins the headline numbers, checks size, host paths, keys, embedded images and the photo's PNG chunks.

**Numbers.** All are shares of decided rounds in percent, one decimal (the app's rounding). `normal` is team A's share with team A at spawn A, as drawn. `swapped` is team A's share with the sides swapped (team A at spawn B). `both` is not team A's share: it is spawn A's side over both arrangements, whichever team stood there (`spawn_a_win_rate`). A map "leans A" when `both` is above 55 and "leans B" when it is below 45. "Fair" needs all three inside 45-55 (`is_fair`). Wording follows the app: rule 12 reads "Bots: leans A, 64.2%" and the verdict "Leans A"; both get " (borderline)" when the playtest says another run could flip the result. A card's `after` is the fix search's own test of the change; a `retest` is the full playtest after Approve, so the two differ a little.

| Step | Approve path | Skip path |
|---|---|---|
| As read, playtest | leans A, 64.2% over both arrangements (normal 64.5, swapped 36.2) | same |
| Round 1 (spawns) | no safe change, skipped | same |
| Round 2 card, Move X 1.7 m right and 2.2 m up | 64.2 to 52.9 (fixes rule 12) | Skip |
| Re-test after Approve | fair (borderline): both 52.5, normal 51.8, swapped 46.8; rules 8 and 9 fail | none |
| Round 3 card, low cover 0.5 x 2.2 m | 52.5 to 50.3 (fixes rule 9) | 64.2 to 60.2 (fixes rule 9), 7.6 m from X |
| Final | fair: both 50.5, normal 50.9, swapped 50.0; 1 needs work (rule 8) | leans A: both 61.0, normal 61.3, swapped 39.3; 3 need work (rules 8, 11, 12) |
| Round 4 (structure) | none | no safe change, skipped |
| Scene | Industrial on the map with X moved and the low cover | Industrial on the map with the low cover only |

**Schema** (`schema: 1`; the TypeScript types are in `landing/src/replay/data.ts`):

- `maps`: map id to a layout as in [design.md §5](../design.md#5-layout-contract), unchanged. Ids: `as_read`, `approve_round2_move_x`, `approve_round3_add_cover`, `skip_round3_add_cover`.
- `steps` and each choice's `steps` are lists with a `kind`:
  - `photo`
  - `read_question` (`text`, `letters`, `answer`)
  - `read` (`map`)
  - `check` (`map`, `rules`, `failing`, `need_work`)
  - `playtest` (`map`, `team_a`, `verdict`, `verdict_text`, `bots`, `watch` = the round file, on the as-read map only)
  - `fix_round` (`round`, `title`, `text`, `failing`, `today`, then `card` or `no_safe_change` with `tried`; `answer` is `approve` or `skip`)
  - `retest` (`map`, `rules`, `bots`, `team_a`, `verdict`, `failing`, `need_work`)
  - `scene` (`map`, `glb`, `theme`, `sky`, `note`)
- `steps` ends at round 2's fix card, with no `answer`; the card's `map` is the map Approve gives. Each of `choices` (`approve`, `skip`) continues from there and has a `final` summary.
- A rule row is `id`, `name`, `kind` (`must` or `suggest`), `passed`, the check's own `explanation` and, when it fails, the `location` points. Rule 12 ("Bots say fair") is not a check rule: it comes as `bots` next to the numbers and counts in `failing` and `need_work`, as in the app.

**Decisions.**

- *One bot round: the as-read map's `swapped-1` round* (sides swapped, so team B stands at spawn A; 15.5 s, 6 kills; spawn A wins by elimination, so team B wins). The verdict on this map is "leans A": spawn A's side wins 64.2% of the decided rounds. The round shown should be one that side wins, so the story and the clip agree. Of the four saved rounds on the as-read map (normal-0, normal-1, swapped-0, swapped-1) spawn A wins the two swapped ones; this is the shorter. The as-read map is shared by both paths, so one round serves both. The JSON labels it: `arrangement`, `team_at_spawn_a`, `team_at_spawn_b`, `winner` (the spawn) and `winner_team`.
- *The photo and scenes are committed once*, in `public/replay/`; the source only pins their hashes. The source JSON is committed because the test must pass in CI after the demo branch is deleted.
- *Later rounds follow the saved path.* After the branch round the visitor makes no choice; round 3 on the Skip path shows its card and the saved Approve, as the demo did.
- *The reader question* keeps its text and the letters it asked about, without the photo crops.
