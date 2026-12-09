"""Every relative link and #anchor in the front-page docs resolves."""

import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]
FRONT = [ROOT / "README.md", ROOT / "docs" / "README.md"]
FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.S | re.M)
INLINE_CODE = re.compile(r"`[^`\n]*`")
MD_LINK = re.compile(r"(?<!\\)\]\(\s*(?:<([^>\n]+)>|([^)\s]+))(?:\s+\"[^\"]*\")?\s*\)")
REF_DEF = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(?:<([^>\n]+)>|(\S+))", re.M)
HTML_REF = re.compile(r"""\b(?:href|src|srcset)\s*=\s*["']([^"'\s]+)["']""")


def strip_code(text: str) -> str:
    return INLINE_CODE.sub("", FENCE.sub("", text))


def targets(path: Path) -> list[str]:
    text = strip_code(path.read_text())
    pairs = MD_LINK.findall(text) + REF_DEF.findall(text)
    return [a or b for a, b in pairs] + HTML_REF.findall(text)


def slugify(heading: str) -> str:
    """GitHub's anchor for a heading line (without the leading #s)."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    text = re.sub(r"[`*~]|(?<!\w)_+|_+(?!\w)|<[^>]+>", "", text).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    seen: dict[str, int] = {}
    found: set[str] = set()
    for line in FENCE.sub("", path.read_text()).splitlines():
        match = re.match(r"#{1,6}\s+(.*?)\s*#*\s*$", line)
        if not match:
            continue
        slug = slugify(match.group(1))
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(slug if count == 0 else f"{slug}-{count}")
    return found


def split(target: str) -> tuple[str, str]:
    base, _, fragment = target.partition("#")
    return unquote(base), unquote(fragment)


def is_external(target: str) -> bool:
    return bool(re.match(r"[a-z][a-z0-9+.-]*:", target, re.I)) or target.startswith("//")


def checked_files() -> list[Path]:
    """The two front pages, the Markdown they link, and every decision page."""
    files = set(FRONT) | set((ROOT / "docs" / "decisions").glob("*.md"))
    for page in FRONT:
        for target in targets(page):
            base, _ = split(target)
            if base and not is_external(target):
                linked = (page.parent / base).resolve()
                if linked.suffix == ".md" and linked.is_file():
                    files.add(linked)
    return sorted(files)


def broken_links(page: Path) -> list[str]:
    problems = []
    for target in targets(page):
        if is_external(target):
            continue
        base, fragment = split(target)
        linked = page if not base else (page.parent / base).resolve()
        if not linked.exists():
            problems.append(f"{target}: no such file")
        elif fragment and linked.suffix == ".md" and fragment not in anchors(linked):
            problems.append(f"{target}: no heading '#{fragment}' in {linked.name}")
    return problems


def test_the_checker_reads_github_anchors() -> None:
    assert slugify("6. Map rules") == "6-map-rules"
    assert slugify("Ethics and safety (2026)") == "ethics-and-safety-2026"
    assert slugify("The `backend` job: [split](x.md)") == "the-backend-job-split"
    assert slugify("`rule_check` names the limit (#511)") == "rule_check-names-the-limit-511"
    assert slugify("An _emphasised_ word") == "an-emphasised-word"


def test_the_checker_finds_a_missing_file_and_a_missing_heading(tmp_path: Path) -> None:
    (tmp_path / "b.md").write_text("# Title\n\n## Same\n\n## Same\n")
    (tmp_path / "a.md").write_text(
        "[ok](b.md#same-1) [no file](c.md) [no head](b.md#nope) [web](https://x.y/z.md) "
        "`[code](d.md)`\n```\n[fenced](e.md)\n```\n[ref][r] [spaced](<f g.md>)\n\n[r]: h.md\n"
    )
    assert broken_links(tmp_path / "a.md") == [
        "c.md: no such file",
        "b.md#nope: no heading '#nope' in b.md",
        "f g.md: no such file",
        "h.md: no such file",
    ]


@pytest.mark.parametrize("page", checked_files(), ids=lambda p: str(p.relative_to(ROOT)))
def test_every_relative_link_and_anchor_resolves(page: Path) -> None:
    assert broken_links(page) == []
