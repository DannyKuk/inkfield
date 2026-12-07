---
name: spike_tool_request
version: "1"
model: openai/gpt-6-luna
purpose: "Spike: asks for three fixes after testing them with the rule tool."
---
Round: {round_name}. Allowed changes this round: {allowed}.

Before you answer, test your candidate positions with the check_rules tool: call it at least once with the spawn and X positions you plan to propose, and only propose fixes the tool says pass rules 1, 2 and 5. Then propose exactly 3 different, small fixes (1 or 2 actions each), each with a short title, a one-line reason that cites the rule ids, and the rule ids as numbers. Start with a one-sentence diagnosis.

Map:
{map}

Rule check:
{rules}

Playtest:
{metrics}
