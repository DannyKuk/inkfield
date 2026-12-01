import re
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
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
# The timed tests' entry points, then the rules that load by name at run time.
SCRIPT = """
import sys
import app.bots, app.layout, app.rules.base, app.rules.grid, app.rules.sight
import app.fixes.rank, app.fixes.actions, app.agent.playtest_stage, app.agent.playtest_worker
app.rules.base.load_rules()
for name, module in list(sys.modules.items()):
    path = getattr(module, "__file__", None)
    if name.split(".")[0] == "app" and path:
        print(path)
"""


def loaded_app_files() -> list[Path]:
    out = subprocess.run(
        [sys.executable, "-c", SCRIPT], cwd=BACKEND, capture_output=True, text=True, check=True
    ).stdout
    return sorted({Path(line).resolve() for line in out.splitlines()})


def test_every_module_the_timed_tests_load_is_on_the_budget_path_list():
    files = loaded_app_files()
    assert any(f.name == "rule_sightlines.py" for f in files)
    missing = [
        rel
        for path in [*files, *TIMED]
        if not any(re.search(p, rel := path.relative_to(ROOT).as_posix()) for p in PATTERNS)
    ]
    assert not missing
