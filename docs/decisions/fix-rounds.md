# Staged fix rounds with a change cost

**Decision (2026-11-25, the user's design):** fixes come in rounds, cheapest kind of change first: spawns → objective → obstacles (including shrinking or moving existing cover) → structure. The agent only escalates when the goal is still missed and says why. Every round ends with 2–3 bot-checked options the user approves or skips.

**Why**
- The drawing is the user's idea; the tool should change as little as possible. Spawn and objective positions are the usual tuning knobs of level designers; walls carry the idea.
- Spike: with the priority and a change cost, Luna fixed the user's paper map in 3 rounds by moving spawn B and X only. ([spike](../spikes/README.md#4-gpt-6-luna-as-the-designer))
- Rules alone are not enough: spawns in opposite corners with *exactly* equal walks still gave one team 82% of the wins (cover and sightlines decide), so the bots judge every option. ([spike](../spikes/README.md#6-spawns-in-opposite-corners))

**Consequences**
- Change cost: move spawn 1, move X 2 (+ a distance cost, to be tuned: the spike's +1 per 10 m let B move 18 m), add low/full cover 3/4, cover height 3, add wall 5, remove cover 5, remove wall 6.
- Before an option is shown, the best fixes are re-tested on fresh seeds with sides swapped (600 rounds vary by about ±4%; later spike rounds partly chased that noise).
- Model calls take 12–70 s; the UI shows live progress per round.
