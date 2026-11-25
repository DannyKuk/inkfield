import ast
from pathlib import Path

import pytest

from app.prompts import PROMPTS_DIR, PromptError, load_prompt, parse_prompt

APP_DIR = Path(__file__).resolve().parents[1] / "app"
# Files allowed to hold long strings (none yet). Prefer moving the text to prompts/.
ALLOWLIST: set[str] = set()
MAX_WORDS = 25


def test_example_prompt_loads_and_fills() -> None:
    prompt = load_prompt("example")
    assert (prompt.name, prompt.version, prompt.model) == ("example", "1", "openai/gpt-6-luna")
    text = prompt.render(map_name="Dust", width=40, height=30)
    assert "Map name: Dust" in text
    assert "40 by 30" in text
    assert '{"summary": "..."}' in text  # JSON braces are not placeholders


def test_every_prompt_file_is_well_formed() -> None:
    for path in PROMPTS_DIR.glob("*.md"):
        load_prompt(path.stem)


def test_missing_placeholder_raises() -> None:
    with pytest.raises(PromptError, match="height"):
        load_prompt("example").render(map_name="Dust", width=40)


def test_unknown_value_raises() -> None:
    with pytest.raises(PromptError, match="typo"):
        load_prompt("example").render(map_name="a", width=1, height=2, typo=3)


@pytest.mark.parametrize(
    "text",
    [
        "no front matter {x}",
        "---\nname: a\nversion: 1\n---\nbody",  # no model
        "---\n: [bad\n---\nbody",
        "---\njust text\n---\nbody",
    ],
)
def test_malformed_prompt_raises(text: str) -> None:
    with pytest.raises(PromptError):
        parse_prompt(text)


def test_missing_file_raises() -> None:
    with pytest.raises(PromptError):
        load_prompt("does_not_exist")


def test_content_hash_changes_with_text() -> None:
    a = parse_prompt("---\nname: a\nversion: 1\nmodel: m\n---\nHello {x}")
    b = parse_prompt("---\nname: a\nversion: 1\nmodel: m\n---\nHello there {x}")
    assert a.content_hash != b.content_hash


def prompt_like_literals(source: str) -> list[int]:
    """Line numbers of string literals that read like a prompt: many words, or multi-line prose."""
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings:
                continue
            words = node.value.split()
            if len(words) > MAX_WORDS or (node.value.count("\n") >= 3 and len(words) > 10):
                found.append(node.lineno)
    return found


def test_no_prompt_text_in_code() -> None:
    offenders = []
    for path in sorted(APP_DIR.rglob("*.py")):
        rel = path.relative_to(APP_DIR).as_posix()
        if rel in ALLOWLIST:
            continue
        offenders += [f"app/{rel}:{line}" for line in prompt_like_literals(path.read_text())]
    assert not offenders, f"prompt-like text in code, move it to prompts/*.md: {offenders}"


def test_detector_catches_a_prompt() -> None:
    prompt_in_code = 'P = "You are a helpful level designer. ' + "word " * 30 + '"\n'
    assert prompt_like_literals(prompt_in_code) == [1]
    assert prompt_like_literals('"""Module docs ' + "word " * 40 + '"""\nx = "short"\n') == []
