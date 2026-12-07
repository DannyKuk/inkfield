---
name: spike_fix_request
version: "1"
model: openai/gpt-6-luna
purpose: "Spike: asks for three small fixes for the current round."
---
Round: {round_name}. Allowed changes this round: {allowed}.

Propose exactly 3 different, small fixes (1 or 2 actions each). For each fix give a short title, a one-line reason in plain words that cites the rule ids, and the rule ids as numbers. Start with a one-sentence diagnosis of the map's main problem.

Map:
{map}

Rule check:
{rules}

Playtest:
{metrics}
