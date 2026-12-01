import re
from pathlib import Path

from tests.bot_games import BACKEND, _imports, _module_file

ROOT = BACKEND.parent
PATTERNS = [
    line
    for line in (ROOT / ".githooks" / "budget-paths").read_text().splitlines()
    if line and not line.startswith("#")
]
ENTRY_POINTS = (
    "app.bots",
    "app.layout",
    "app.rules.base",
    "app.rules.grid",
    "app.rules.sight",
    "app.fixes.rank",
    "app.fixes.actions",
    "app.agent.playtest_stage",
    "app.agent.playtest_worker",
)
TIMED = [
    ROOT / "config" / "rules.toml",
    ROOT / "config" / "fix_rounds.toml",
    BACKEND / "tests" / "fixtures" / "paper-sketch.layout.json",
    BACKEND / "tests" / "fixtures" / "digital-sketch.layout.json",
    BACKEND / "tests" / "test_bots_big_maps.py",
    BACKEND / "tests" / "test_fix_rank.py",
]


def timed_code() -> list[Path]:
    """Every `app` module the two timed tests import, however deep, with their packages."""
    seen: dict[str, Path] = {}
    todo = list(ENTRY_POINTS)
    while todo:
        parts = todo.pop().split(".")
        for i in range(1, len(parts) + 1):
            name = ".".join(parts[:i])
            path = _module_file(name)
            if path and name not in seen:
                seen[name] = path
                todo += _imports(name, path)
    return sorted(seen.values())


def test_every_module_the_timed_tests_import_is_on_the_budget_path_list():
    missing = [
        rel
        for path in [*timed_code(), *TIMED]
        if not any(re.search(p, rel := path.relative_to(ROOT).as_posix()) for p in PATTERNS)
    ]
    assert not missing
