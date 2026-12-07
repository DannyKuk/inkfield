"""Writes layouts.json (the fixture layouts) and web/appsrc.zip (the rules source) into the working folder."""

import json
import sys
import zipfile
from pathlib import Path

repo = Path(sys.argv[1])
fixtures = repo / "backend/tests/fixtures"
layouts = {
    p.name.removesuffix(".layout.json"): json.loads(p.read_text())
    for p in sorted(fixtures.glob("*.layout.json"))
}
layouts |= {
    "eval/" + p.name.removesuffix(".layout.json"): json.loads(p.read_text())
    for p in sorted((fixtures / "eval_maps").glob("*.layout.json"))
}
Path("layouts.json").write_text(json.dumps(layouts))

app = [
    "__init__.py",
    "layout.py",
    "scene/__init__.py",
    "scene/themes.py",
    "fixes/__init__.py",
    "fixes/config.py",
]
files = [repo / "backend/app" / f for f in app] + sorted(
    (repo / "backend/app/rules").glob("*.py")
)
files += [repo / "config/rules.toml", repo / "config/fix_rounds.toml"]
Path("web").mkdir(exist_ok=True)
with zipfile.ZipFile("web/appsrc.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f, f.relative_to(repo))
print(len(layouts), "layouts,", len(files), "source files")
