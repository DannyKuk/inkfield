---
name: tool_rule_check
version: "3"
model: openai/gpt-6-luna
purpose: "Tool description: checks a fix proposal against the rules before it is made."
---
Check a proposal before you make it. Give "actions" as a JSON list of 1 to 3 actions as text (this round allows: {kinds}), in the same shape as the actions in your answer, for example [{"action": "move_spawn", "spawn": "b", "to": {"x": 52.7, "y": 18.7}}]; fields the action does not use may be left out or null. Returns the rules failing now and after, which got fixed or broken, and why each failing rule fails. Changes nothing.
