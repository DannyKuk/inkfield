---
name: fix_suggestion
version: "1"
model: openai/gpt-6-luna
purpose: "The round section of an extra fix round, once the goal is met, aimed at an open suggestion (sight lines)."
---
Round {round} is an extra round. Every must rule passes and the bots say the map is fair, but this suggested rule is still open:
{aim}
Fix it, or make it clearly better: the line at least {shorter_m} m shorter, or the view across X at most half of what it is now and {view_max_m} m or less, as long as the other gets no worse. A fix must keep every must rule passing and the play fair, and must not make another suggestion fail; code throws away one that does. Only full cover and walls cut a line of sight. A blocker across a team's way to X tips the play: screen the line where it crosses near X, beside the ways to X, not across them.

Round {round} may change {round_change}. Allowed actions, with their parameters and change cost:
{actions}
Fixes the checks refused earlier in this round (do not repeat them):
{refused}
