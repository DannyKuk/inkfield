"""Runs the map rules on each layout and times them; the same file runs in CPython and Pyodide."""

import json
import time


def _rules(layout_dict):
    from app.layout import Layout
    from app.rules.base import RuleContext, load_rules

    ctx = RuleContext(Layout.model_validate(layout_dict))
    return [fn(ctx).to_dict() for fn in load_rules().values()]


def _moved(layout_dict, key, dx, dy):
    moved = json.loads(json.dumps(layout_dict))
    x, y = moved["markers"][key]
    moved["markers"][key] = [x + dx, y + dy]
    return moved


DRAGS = [
    ("spawn_a", 1, 0),
    ("spawn_a", 0, 1),
    ("spawn_b", -1, 0),
    ("objective", 0, -1),
    ("objective", 2, 2),
]


def run(layouts_json):
    """{name: {rules, first_s, drag_s: [...]}} for {name: layout}."""
    t0 = time.perf_counter()
    from app.rules.base import load_rules

    load_rules()
    import_s = time.perf_counter() - t0
    out = {"import_s": import_s, "maps": {}}
    for name, layout in json.loads(layouts_json).items():
        t = time.perf_counter()
        rules = _rules(layout)
        first = time.perf_counter() - t
        drags, drag_rules = [], []
        for key, dx, dy in DRAGS:
            t = time.perf_counter()
            drag_rules.append(_rules(_moved(layout, key, dx, dy)))
            drags.append(time.perf_counter() - t)
        out["maps"][name] = {
            "rules": rules,
            "drag_rules": drag_rules,
            "first_s": first,
            "drag_s": drags,
        }
    return json.dumps(out)
