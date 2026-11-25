# Rules: config, result, registry

**Decision (2026-11-25):** the rule framework lives in `backend/app/rules/` next to the geometry ([rules-geometry.md](rules-geometry.md)); tests in `backend/tests/test_rules_framework.py`.

- **Config:** one file, `config/rules.toml` at the repo root, a table per rule with a comment per value. `type` (`must` / `suggest`) is in the config too. Loaded by `app.rules.config.load_config()` relative to the code (not the working directory); tests and tuning can pass their own dict or path.
- **Result:** frozen dataclass `RuleResult`: `id` (rule number from design §6), `name`, `kind`, `passed`, `value`, `threshold`, `unit`, `explanation` (plain-English sentence from a code template, no model), `location` (points in metres for the UI). Yes/no rules use `value` 1.0 = "yes, it can see" against threshold 0.0; `value` is `None` when nothing can be measured (rule 1: a spawn is sealed off). `to_dict()` for JSON.
- **Registry:** a rule is a function `(RuleContext) -> RuleResult` decorated `@rule(<number>)`, in its own module `app/rules/rule_<name>.py`. `load_rules()` imports every `rule_*.py`, so #59-#62 add a file and touch nothing else; `run_all(layout)` (#63) runs them in rule order. `RuleContext` builds the grid, sight map and longest walk lazily and shares them between rules.
- **Rule 1 reference length:** "longest walkable distance" is the two-sweep estimate (farthest cell from spawn A, then farthest from that), a close lower bound of the walkable area's diameter and two Dijkstra runs instead of all pairs. Walking distance is on the grid, so it can be ~8% over a straight walk (see the geometry decision).
- **Rule 5** counts spawns that see X (0 passes); location lists X and the spawns that see it.
