import ast
import re
from pathlib import Path

import pytest

from app.prompts import NAME, PROMPTS_DIR, PromptError, load_prompt, parse_prompt

APP_DIR = Path(__file__).resolve().parents[1] / "app"
FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
MAX_WORDS = 25
MARKER = "# not-a-prompt"  # on a line of a long string that is not a prompt (say why)
# Calls whose string arguments are messages for people, not prompts. `Field(...)` is handled
# separately: only its `description` is API documentation, `default="..."` is checked.
MESSAGE_CALLS = ("Error", "Exception", "Warning")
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


@pytest.mark.parametrize(
    "token",
    ["{mapName}", "{Map}", "{map-name}", "{ map }", "{map name}", "{map.width}", "{map[0]}"],
)
def test_mistyped_placeholders_raise(token: str) -> None:
    with pytest.raises(PromptError, match="looks like a placeholder"):
        parse_prompt(f"{HEAD}Hello {token}")


def test_windows_line_endings_load(tmp_path: Path) -> None:
    unix = '---\nname: crlf\nversion: "1"\nmodel: m\n---\nHello {x}\nbye\n'
    (tmp_path / "crlf.md").write_bytes(unix.replace("\n", "\r\n").encode())
    prompt = load_prompt("crlf", tmp_path)
    assert (prompt.version, prompt.model) == ("1", "m")
    assert prompt.template == "Hello {x}\nbye\n"
    assert parse_prompt(unix.replace("\n", "\r\n")).content_hash == parse_prompt(unix).content_hash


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


def call_name(node: ast.AST) -> str:
    if not isinstance(node, ast.Call):
        return ""
    func = node.func
    return func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")


def is_message_call(node: ast.AST) -> bool:
    return call_name(node).endswith(MESSAGE_CALLS)


def looks_like_prompt(text: str) -> bool:
    words = len(text.split())
    return words > MAX_WORDS or (text.count("\n") >= 3 and words > 10)


def prompt_like_literals(source: str) -> list[int]:
    """Line numbers of string expressions that read like a prompt (long, or multi-line prose).

    An f-string, a concatenation and a join of literals each count as one string. Docstrings,
    exception messages, the `description` of `Field(...)` and lines marked `# not-a-prompt` are
    skipped.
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
        if call_name(node) == "Field":
            assert isinstance(node, ast.Call)
            for arg in node.args:
                visit(arg)
            for keyword in node.keywords:
                if keyword.arg != "description":  # `default="..."` is still checked
                    visit(keyword.value)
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
    assert prompt_like_literals(f'x = Field(1, description="{WORDS}", ge=0)\n') == []
    assert prompt_like_literals(f'MSG = "{WORDS}"  {MARKER}: log text\n') == []
    assert prompt_like_literals(f'def f():\n    """{WORDS}"""\n') == []
    assert prompt_like_literals('x = "a short string " + name\n') == []


def test_detector_checks_field_default() -> None:
    assert prompt_like_literals(f'x = Field(default="{WORDS}")\n') == [1]
    assert prompt_like_literals(f'x = Field("{WORDS}", description="short")\n') == [1]


# --- The same check for the frontend (TypeScript) ------------------------------------------

STRING_START = {'"', "'", "`"}
TS_MARKER = "// not-a-prompt"


ESCAPES = {"n": "\n", "r": "\n", "t": "\t"}


def ts_string_literals(source: str) -> list[tuple[int, str]]:
    """(line, text) of every string and template literal in TypeScript source.

    A small scanner, not a parser: it skips `//` and `/* */` comments, reads '...', "..." and
    `...` literals, decodes `\\n`, `\\r` and `\\t`, and replaces each `${...}` in a template with
    `x` (literals nested inside `${...}` are scanned too). Regex literals and JSX text are not
    seen (a quote inside a regex can confuse it); that is accepted, see below.
    """
    found: list[tuple[int, str]] = []
    scan_code(source, 0, 1, found, in_expr=False)
    return found


def scan_code(
    source: str, i: int, line: int, found: list[tuple[int, str]], in_expr: bool
) -> tuple[int, int]:
    """Scan code from `i`; with `in_expr`, stop after the `}` that closes a `${`."""
    depth, n = 0, len(source)
    while i < n:
        ch = source[i]
        if source.startswith("//", i):
            while i < n and source[i] != "\n":
                i += 1
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            end = n if end == -1 else end + 2
            line += source.count("\n", i, end)
            i = end
        elif ch in STRING_START:
            i, line = scan_literal(source, i, line, found)
        else:
            if in_expr and ch == "}" and depth == 0:
                return i + 1, line
            depth += {"{": 1, "}": -1}.get(ch, 0)
            line += ch == "\n"
            i += 1
    return i, line


def scan_literal(source: str, i: int, line: int, found: list[tuple[int, str]]) -> tuple[int, int]:
    quote, start_line, n, text = source[i], line, len(source), []
    i += 1
    while i < n and source[i] != quote:
        char = source[i]
        if char == "\\":
            escaped = source[i + 1 : i + 2]
            text.append(ESCAPES.get(escaped, escaped))
            line += escaped == "\n"
            i += 2
            continue
        if quote == "`" and source.startswith("${", i):
            i, line = scan_code(source, i + 2, line, found, in_expr=True)
            text.append("x")
            continue
        if char == "\n":
            line += 1
            if quote != "`":  # an unterminated quote: not a string, stop here
                break
        text.append(char)
        i += 1
    found.append((start_line, "".join(text)))
    return i + 1, line


CSS_TOKEN = re.compile(r"[a-z!\[&-][a-z0-9!\[\]&_:\-/.%#()>*=@]*[a-z0-9\])]")


def is_css_classes(text: str) -> bool:
    """Tailwind class lists (`flex items-center hover:bg-x/50 [&_svg]:size-4`) are not prose.

    A word counts as a class when it has a `-`, `:` or `[`, is lowercase and carries no prose
    punctuation (`JSON:`, `top-left.`, `score=<n>;` do not match). Two in five is enough.
    """
    words = text.split()
    classes = [w for w in words if re.search(r"[-:\[]", w) and CSS_TOKEN.fullmatch(w)]
    return len(classes) * 5 >= len(words) * 2


def ts_prompt_like_literals(source: str) -> list[int]:
    """Line numbers of TypeScript string literals that read like a prompt.

    Same rule as the Python check (more than 25 words, or 4+ lines with more than 10 words), run
    on each literal on its own. Limits: it does not join `"a " + "b"` pieces or array joins, does
    not see JSX text between tags, and can miss text next to a regex literal. Those are cheap to
    add if a prompt ever slips through; the review checklist covers the rest. Literals where two
    in five words look like Tailwind classes (`items-center`, `hover:x`) are skipped. A literal is
    also skipped when `// not-a-prompt` is on the line it starts on, or alone on the line before
    (say why). Test files are not scanned.
    """
    lines = source.splitlines()
    return [
        line
        for line, text in ts_string_literals(source)
        if looks_like_prompt(text)
        and not is_css_classes(text)
        and TS_MARKER not in lines[line - 1]
        and not (line >= 2 and lines[line - 2].strip().startswith(TS_MARKER))
    ]


def test_no_prompt_text_in_frontend() -> None:
    offenders = []
    paths = [*FRONTEND_SRC.rglob("*.ts"), *FRONTEND_SRC.rglob("*.tsx")]
    for path in sorted(paths):
        if re.search(r"\.(test|spec)\.tsx?$", path.name):
            continue
        rel = path.relative_to(FRONTEND_SRC).as_posix()
        offenders += [f"frontend/src/{rel}:{n}" for n in ts_prompt_like_literals(path.read_text())]
    assert FRONTEND_SRC.is_dir()
    assert not offenders, (
        f"prompt-like text in frontend code, move it to prompts/*.md (or mark `{TS_MARKER}`): "
        f"{offenders}"
    )


def test_ts_detector_catches_prompt_like_literals(tmp_path: Path) -> None:
    fake = tmp_path / "bad.ts"
    fake.write_text(
        f'export const A = "ok";\n'
        f"export const SYSTEM = `You are a level designer.\n"
        f"Review the map ${{name}} and answer in JSON. {WORDS}`;\n"
        f'const B = "{WORDS}";\n'
        f'const C = "{WORDS}"; {TS_MARKER}: UI help text\n'
        f"// a comment {WORDS}\n"
    )
    assert ts_prompt_like_literals(fake.read_text()) == [2, 4]
    assert ts_prompt_like_literals("const s = `a\nb c d e\nf g h i\nj k l m`;\n") == [1]
    classes = " ".join(["flex items-center hover:bg-x/50"] * 12)
    assert ts_prompt_like_literals(f'const cls = "{classes}";\n') == []
    assert ts_prompt_like_literals("const s = `a ${b} c`; const t = 'it\\'s fine';\n") == []


def test_ts_detector_review_holes() -> None:
    prose = [
        "Return JSON only: {'score': 1}. Use metres (not feet). Keep x/y pairs, top-left first. "
        "Describe every cover spot, every lane and the spawn balance in plain words please.",
        "Rate the map from 1-10 for: balance, flow, cover. Output format: score=<n>; "
        "then one sentence per criterion, and keep each sentence short and concrete, no lists.",
    ]
    for text in prose:
        assert looks_like_prompt(text) and not is_css_classes(text)
        assert ts_prompt_like_literals(f'const P = "{text}";\n') == [1]
    # escapes are decoded, so the multi-line rule applies to "\n"-joined text
    four = r'"one two three four five\nsix seven eight nine ten\neleven twelve a b\nc d e f"'
    assert ts_prompt_like_literals(f"const P = {four};\n") == [1]
    # the marker on the line before a multi-line template literal
    body = "`a\nb c d e\nf g h i\nj k l m`"
    assert ts_prompt_like_literals(f"// not-a-prompt: sample\nconst P = {body};\n") == []
    assert ts_prompt_like_literals(f"const P = {body};\n") == [1]
    # templates nested inside ${...}
    nested = "const P = `head ${ok ? `" + WORDS + "` : ``} tail`;\n"
    assert ts_prompt_like_literals(nested) == [1]
    # a marker that belongs to another statement does not cover the next line
    prompt = f'const P = "{WORDS}";\n'
    assert ts_prompt_like_literals(f'const HELP = "x"; // not-a-prompt: help\n{prompt}') == [2]
    assert ts_prompt_like_literals(f'const HELP = "see // not-a-prompt";\n{prompt}') == [2]
