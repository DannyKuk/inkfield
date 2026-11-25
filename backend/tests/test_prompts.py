import ast
from pathlib import Path

import pytest

from app.prompts import NAME, PROMPTS_DIR, PromptError, load_prompt, parse_prompt

APP_DIR = Path(__file__).resolve().parents[1] / "app"
MAX_WORDS = 25
MARKER = "# not-a-prompt"  # on a line of a long string that is not a prompt (say why)
# Calls whose string arguments are messages for people or API docs, not prompts.
MESSAGE_CALLS = ("Error", "Exception", "Warning", "Field")
HEAD = '---\nname: a\nversion: "1"\nmodel: m\n---\n'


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
        '---\nname: a\nversion: "1"\n---\nbody',  # no model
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
    a = parse_prompt(HEAD + "Hello {x}")
    b = parse_prompt(HEAD + "Hello there {x}")
    assert a.content_hash != b.content_hash


def test_name_must_be_an_identifier() -> None:
    for bad in ("../docs/decisions/prompts", "Example", "a/b", "", "a.b"):
        with pytest.raises(PromptError, match="invalid prompt name"):
            load_prompt(bad)
    with pytest.raises(PromptError, match="name"):
        parse_prompt('---\nname: "../x"\nversion: "1"\nmodel: m\n---\nbody')
    assert NAME.fullmatch("example")


def test_name_must_match_file_name(tmp_path: Path) -> None:
    (tmp_path / "one.md").write_text('---\nname: two\nversion: "1"\nmodel: m\n---\nbody\n')
    with pytest.raises(PromptError, match="!= file name"):
        load_prompt("one", tmp_path)


@pytest.mark.parametrize("token", ["{mapName}", "{Map}", "{map-name}", "{ map }", "{map name}"])
def test_mistyped_placeholders_raise(token: str) -> None:
    with pytest.raises(PromptError, match="looks like a placeholder"):
        parse_prompt(f"{HEAD}Hello {token}")


def test_escaped_brace_and_json_are_literal() -> None:
    p = parse_prompt(HEAD + 'Use \\{map} as {"k": 1} for {m}')
    assert p.placeholders == {"m"}
    assert p.render(m="X") == 'Use {map} as {"k": 1} for X\n'


def test_version_must_be_a_string() -> None:
    head = "---\nname: a\nmodel: m\nversion: "
    for raw in ("1.10", "0", "1"):
        with pytest.raises(PromptError, match="quote it"):
            parse_prompt(f"{head}{raw}\n---\nbody")
    assert parse_prompt(f'{head}"1.10"\n---\nbody').version == "1.10"
    assert parse_prompt(f'{head}"0"\n---\nbody').version == "0"
    with pytest.raises(PromptError, match="lacks 'version'"):
        parse_prompt("---\nname: a\nmodel: m\n---\nbody")


# --- The detector: no prompt text in code -------------------------------------------------


def text_of(node: ast.expr) -> str | None:
    """The text a string expression builds: literals, f-strings, a + b, sep.join([...])."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = [v.value if isinstance(v, ast.Constant) else "x" for v in node.values]
        return "".join(str(p) for p in parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = text_of(node.left), text_of(node.right)
        if left is None and right is None:
            return None
        return (left or "x") + (right or "x")
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "join"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.List | ast.Tuple)
    ):
        sep = text_of(node.func.value)
        parts = [text_of(e) for e in node.args[0].elts]
        if sep is not None and any(p is not None for p in parts):
            return sep.join(p or "x" for p in parts)
    return None


def is_message_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
    return name.endswith(MESSAGE_CALLS)


def looks_like_prompt(text: str) -> bool:
    words = len(text.split())
    return words > MAX_WORDS or (text.count("\n") >= 3 and words > 10)


def prompt_like_literals(source: str) -> list[int]:
    """Line numbers of string expressions that read like a prompt (long, or multi-line prose).

    An f-string, a concatenation and a join of literals each count as one string. Docstrings,
    exception messages, `Field(...)` calls and lines marked `# not-a-prompt` are skipped.
    """
    lines = source.splitlines()
    found: list[int] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]  # the docstring
            for child in body:
                visit(child)
            if not isinstance(node, ast.Module):
                for child in ast.iter_child_nodes(node):
                    if not isinstance(child, ast.stmt):
                        visit(child)  # decorators, defaults, annotations
            return
        if is_message_call(node):
            return
        if isinstance(node, ast.expr):
            text = text_of(node)
            if text is not None:
                span = lines[node.lineno - 1 : node.end_lineno or node.lineno]
                if looks_like_prompt(text) and not any(MARKER in line for line in span):
                    found.append(node.lineno)
                return
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(ast.parse(source))
    return found


def test_no_prompt_text_in_code() -> None:
    offenders = []
    for path in sorted(APP_DIR.rglob("*.py")):
        rel = path.relative_to(APP_DIR).as_posix()
        offenders += [f"app/{rel}:{line}" for line in prompt_like_literals(path.read_text())]
    assert not offenders, (
        f"prompt-like text in code, move it to prompts/*.md (or mark `{MARKER}`): {offenders}"
    )


WORDS = " ".join(["word"] * 30)


def test_detector_catches_plain_fstring_concat_and_join() -> None:
    assert prompt_like_literals(f'P = "You are a designer. {WORDS}"\n') == [1]
    assert prompt_like_literals(f'P = f"Map {{name}} is {{size}}. {WORDS}"\n') == [1]
    short = '"one two three four five six" '
    assert prompt_like_literals("P = (" + " + ".join([short] * 6) + ")\n") == [1]
    lines = ", ".join(f'"line {i} has some words"' for i in range(8))
    assert prompt_like_literals(f'P = "\\n".join([{lines}])\n') == [1]


def test_detector_multiline_rule() -> None:
    assert prompt_like_literals('P = """a\nb c d e\nf g h i\nj k l m"""\n') == [1]
    assert prompt_like_literals('P = """a\nb\nc\nd"""\n') == []  # few words: not prose


def test_detector_ignores_non_prompts() -> None:
    assert prompt_like_literals(f'"""Module docs {WORDS}"""\nx = "short"\n') == []
    assert prompt_like_literals(f'raise ValueError("{WORDS}")\n') == []
    assert prompt_like_literals(f'x = Field(description="{WORDS}")\n') == []
    assert prompt_like_literals(f'MSG = "{WORDS}"  {MARKER}: log text\n') == []
    assert prompt_like_literals(f'def f():\n    """{WORDS}"""\n') == []
    assert prompt_like_literals('x = "a short string " + name\n') == []
