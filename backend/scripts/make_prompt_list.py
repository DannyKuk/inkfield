"""Writes docs/prompts.md, the list of prompts, from the front matter in prompts/*.md.

cd backend && uv run python -m scripts.make_prompt_list
"""

import re
from pathlib import Path

from app.prompts import PROMPTS_DIR, Prompt, parse_prompt

ROOT = PROMPTS_DIR.parent
NOT_FOUND = "not found"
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


def _files(root: Path) -> list[Path]:
    return [
        p for p in root.rglob("*.py") if ".venv" not in p.parts and "__pycache__" not in p.parts
    ]


def _loaders(name: str, paths: list[Path]) -> list[str]:
    call = re.compile(rf"""load_prompt\(\s*["']{name}["']""")
    return sorted(
        path.relative_to(ROOT).as_posix()
        for path in paths
        if call.search(path.read_text(encoding="utf-8"))
    )


def used_by(name: str) -> str:
    backend = ROOT / "backend"
    app = [
        p for p in _files(backend / "app") if "evals" not in p.relative_to(backend / "app").parts
    ]
    evals = _files(backend / "app" / "evals") + sorted((backend / "tests").glob("eval_*.py"))
    tests = [p for p in _files(backend / "tests") if p not in evals]
    spikes = _files(ROOT / "docs" / "spikes") + _files(ROOT / "scripts")
    for label, paths in (
        ("live app", app),
        ("eval only", evals),
        ("spike only", spikes),
        ("tests only", tests),
    ):
        found = _loaders(name, paths)
        if found:
            return f"{label}: " + ", ".join(f"`{f}`" for f in found)
    return NOT_FOUND


def render() -> str:
    rows = []
    for prompt in load_all():
        rows.append(
            f"| `{prompt.name}` | {prompt.version} | {used_by(prompt.name)} | {prompt.purpose} |\n"
        )
    return HEAD + "".join(rows)


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
