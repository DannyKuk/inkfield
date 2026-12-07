"""Writes docs/prompts.md, the list of prompts, from the front matter in prompts/*.md.

cd backend && uv run python -m scripts.make_prompt_list
"""

import re
from pathlib import Path

from app.prompts import PROMPTS_DIR, Prompt, parse_prompt

ROOT = PROMPTS_DIR.parent
APP_DIR = ROOT / "backend" / "app"
OUT = ROOT / "docs" / "prompts.md"

HEAD = """# Prompts

Generated from the front matter of `prompts/*.md` by `backend/scripts/make_prompt_list.py`; do not
edit by hand (a test fails when it is out of date). How prompts are loaded:
[decisions/prompts.md](decisions/prompts.md). What each one scored:
[evals/overview.md](evals/overview.md).

| Prompt | Version | Used by | Purpose |
| --- | --- | --- | --- |
"""


def load_all(prompts_dir: Path = PROMPTS_DIR) -> list[Prompt]:
    files = sorted(prompts_dir.glob("*.md"))
    return [parse_prompt(path.read_text(encoding="utf-8"), path.name) for path in files]


def app_users(name: str) -> list[str]:
    call = re.compile(rf"""load_prompt\(\s*["']{name}["']""")
    return sorted(
        path.relative_to(ROOT / "backend").as_posix()
        for path in APP_DIR.rglob("*.py")
        if call.search(path.read_text(encoding="utf-8"))
    )


def render() -> str:
    rows = []
    for prompt in load_all():
        users = app_users(prompt.name)
        used = "live app: " + ", ".join(f"`{u}`" for u in users) if users else "spike only"
        rows.append(f"| `{prompt.name}` | {prompt.version} | {used} | {prompt.purpose} |\n")
    return HEAD + "".join(rows)


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
