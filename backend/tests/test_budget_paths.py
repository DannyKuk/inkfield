import re

from tests.bot_games import BACKEND, code_files

ROOT = BACKEND.parent
PATTERNS = [
    line
    for line in (ROOT / ".githooks" / "budget-paths").read_text().splitlines()
    if line and not line.startswith("#")
]
TIMED = [
    ROOT / "config" / "rules.toml",
    ROOT / "config" / "fix_rounds.toml",
    BACKEND / "tests" / "fixtures" / "paper-sketch.layout.json",
    BACKEND / "tests" / "fixtures" / "digital-sketch.layout.json",
    BACKEND / "tests" / "test_bots_big_maps.py",
    BACKEND / "tests" / "test_fix_rank.py",
]


def test_every_file_the_bots_time_is_on_the_budget_path_list():
    missing = [
        rel
        for path in [*code_files(), *TIMED]
        if not any(re.search(p, rel := path.relative_to(ROOT).as_posix()) for p in PATTERNS)
    ]
    assert not missing
