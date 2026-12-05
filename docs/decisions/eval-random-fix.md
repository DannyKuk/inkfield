# The random proposer: draws and reasons (#693)

**Draft, not yet confirmed by the user.** The rule and its cases are in [evals](evals.md#the-random-proposer-693); this page holds what each action draws and why the rule reads as it does.

## What each action draws

Per proposal: the number of actions, then for each action its kind (evenly among the round's kinds), then its parameters. Lengths and distances are drawn on a 0.1 m grid with a 0.5 m floor, so no draw is a move too small to change anything. Directions are even over 0–360°. A cover or wall named by index is drawn evenly among the layout's own; new shapes and moved points that land outside `size_m` are redrawn.

The "small first" prior (open question 1, recommended): actions 1, 2 or 3 at weights 3 : 2 : 1, cut to the round's most; every length or distance **log-uniform** between its floor and its limit (half the draws of a 16 m move cap are under 2.8 m). Under "the same limits only" every log-uniform below reads uniform and the count is 1–3 evenly.

| Action | Round | Drawn | Limit it comes from |
|---|---|---|---|
| `move_spawn` | 1 | one action: spawn A or B evenly; two actions: one per spawn. Distance 0.5 m to the move cap | `move_cap_fraction` |
| `move_objective` | 2 | always one action. Distance 0.5 m to the move cap | `move_cap_fraction` |
| `add_cover` | 3 | centre on an open floor cell of the map area (walkable, not in a wall or cover); an axis-aligned box given as centre and size, each side 0.5–6 m; low or full evenly | `[add_cover]` |
| `move_cover` | 3 | distance 0.5 m to the move cap | `move_cap_fraction` |
| `resize_cover` | 3 | shrink or grow evenly, by 0.1 to 0.5 (factor 0.5–0.9 or 1.1–1.5, on a 0.05 grid) | `[resize_cover]` |
| `set_cover_height` | 3 | always the other height: the same height changes nothing | – |
| `add_wall` | 4 | end a on an open floor cell of the map area, a direction, length 1–12 m | `[add_wall]` |
| `shorten_wall` | 4 | end a or b evenly; by 0.5 m to the wall's length less 0.5 m | `[wall_piece]` |
| `open_gap` | 4 | width 1 m to 6 m (at most the wall's length); centre even along the wall where the whole gap fits | `[open_gap]` |
| `remove_cover` | 4 | a cover | – |
| `remove_wall` | 4 | a wall | – |

The draw stays inside each action's own limits, the ones the prompt states. Everything else (clearance, keep-out, on the map, the outside answers, short wall pieces, a wall named twice, the rules) is left to validation, as for a model.

## Why the rule reads as it does

- **Only the model is replaced.** The draws enter `BotRound.test` where a model's proposals do, so code's gap fillers, wall-cut settling, lengthening of a lone new wall, variants, bots, ranking, re-test and cards are the same code for every arm. What is compared is the choice of change, nothing else.
- **Redrawn, not counted.** A model is told the limits, may test ideas with `rule_check`, and a refused spot is snapped (#505). A random draw that counts as refused would play almost nothing, which no model needs to beat. Redrawing until valid is what "draws valid changes" in the plan says.
- **The redraw budget matches a model call at most.** 50 draws per slot checked without the rules (`snap_spot_checks`) and 16 rules runs per call (`snap_round_rule_runs`): about what one model call can spend on the rules, 5 `rule_check` calls, validation of its 3 proposals and the snap's searches. Counted, never timed, so a busy machine draws the same as a quiet one. How long a call's draws take on the eval maps is not measured yet (a rules run takes 2 s at the caps).
- **No snap.** A draw reaches `BotRound.test` only once validation took it, so the snap never runs for the random arm.
- **One random arm for every model.** The draws never depend on a model's answers, so one run of 3 repeats is the baseline for all arms. Matching the count or cost to a model would need one random run per arm and would hand random that model's judgement.
- **Small first.** The prompt tells every model to prefer the smallest change; the prior gives random the same instruction and nothing else. Uniform sizes would make random's options dearer (a uniform move up to 16 m averages 8 m, cost 3 per spawn move; log-uniform: median 2.8 m, cost about 1.7), so a cost comparison would mostly measure scale.
- **Seeds.** The proposer's seed is an explicit number, so a re-run draws the same changes with no recording. The bots keep the app's seeds (`seed + 100 × round`), the same dice for every arm and repeat on the same map, so only the proposer differs.
