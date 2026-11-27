---
name: tool_rule_check
version: "2"
model: openai/gpt-6-luna
---
Check a proposal before you make it. Give "actions" as a JSON list of 1 to 3 actions as text (this round allows: {kinds}), for example [{"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}]. Returns the rules failing now and after, which got fixed or broken, and why each failing rule fails. Changes nothing.
