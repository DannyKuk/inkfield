# Prompts

Generated from the front matter of `prompts/*.md` by `backend/scripts/make_prompt_list.py`; do not
edit by hand (a test fails when it is out of date). How prompts are loaded:
[decisions/prompts.md](decisions/prompts.md). What each one scored:
[evals/overview.md](evals/overview.md).

| Prompt | Version | Used by | Purpose |
| --- | --- | --- | --- |
| `example` | 1 | tests only: `backend/tests/test_prompts.py` | Loader example: describes a map in one sentence (tests only). |
| `fix_memory` | 1 | live app: `backend/app/fixes/answer.py` | Hints from fixes that helped other maps, added to the fix round. |
| `fix_round` | 7 | live app: `backend/app/fixes/answer.py` | Proposes the fixes for one staged round, from the rule results and playtest numbers. |
| `fix_suggestion` | 1 | live app: `backend/app/fixes/answer.py` | The round section of an extra fix round, once the goal is met, aimed at an open suggestion (sight lines). |
| `marker_cutouts` | 1 | live app: `backend/app/reader/markers.py` | Reads the spawn and objective markers from small cutouts of the sketch. |
| `scene_dressing` | 2 | live app: `backend/app/scene/dressing.py` | Places props around a finished map to dress the 3D scene. |
| `shapes_block_or_room` | 1 | live app: `backend/app/reader/shapes.py` | Tells a block of cover from a closed room in top-down pictures of the sketch. |
| `spike_fix_request` | 1 | spike only: `docs/spikes/2026-11-agent-runtime/luna_check.py` | Spike: asks for three small fixes for the current round. |
| `spike_fix_system` | 1 | spike only: `docs/spikes/2026-11-agent-runtime/luna_check.py` | Spike: system prompt of the first fix-round experiments. |
| `spike_tool_request` | 1 | spike only: `docs/spikes/2026-11-agent-runtime/luna_check.py` | Spike: asks for three fixes after testing them with the rule tool. |
| `tool_line_of_sight` | 1 | live app: `backend/app/fixes/tools.py` | Tool description: can two points on the map see each other. |
| `tool_rule_check` | 3 | live app: `backend/app/fixes/tools.py` | Tool description: checks a fix proposal against the rules before it is made. |
| `tool_walking_distance` | 1 | live app: `backend/app/fixes/tools.py` | Tool description: walking distance between two points on the map. |
