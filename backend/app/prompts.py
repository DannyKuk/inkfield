"""Prompt loader: reads `prompts/*.md` (front matter plus text) and fills `{placeholder}`s."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
NAME = re.compile(r"[a-z][a-z0-9_]*")
PLACEHOLDER = re.compile(r"[a-z_][a-z0-9_]*")
# `\{` is an escaped literal brace; otherwise a `{...}` token is a placeholder, JSON-like text
# (anything with quotes, colons, ...) or, if it only has word characters, spaces, hyphens, dots or
# square brackets (and at least one word character), a typo.
TOKEN = re.compile(r"\\\{|\{([^{}\n]*)\}")
WORDLIKE = re.compile(r"(?=[^\w]*\w)[\w\-. \[\]]+")
REQUIRED_FIELDS = ("name", "version", "model")


class PromptError(ValueError):
    """A prompt file is malformed, or was rendered with the wrong values."""


def _check_template(template: str, source: str) -> None:
    for match in TOKEN.finditer(template):
        inner = match.group(1)
        if inner is None or PLACEHOLDER.fullmatch(inner) or not WORDLIKE.fullmatch(inner):
            continue
        raise PromptError(f"{source}: {match.group(0)!r} looks like a placeholder but is not one")


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    model: str  # the model this prompt was tuned for
    template: str
    purpose: str = ""  # one line for docs/prompts.md; not in the content hash

    @property
    def placeholders(self) -> set[str]:
        found = (m.group(1) for m in TOKEN.finditer(self.template))
        return {name for name in found if name is not None and PLACEHOLDER.fullmatch(name)}

    @property
    def content_hash(self) -> str:
        """Keys recorded model answers: a prompt edit changes it."""
        text = f"{self.name}\n{self.version}\n{self.model}\n{self.template}"
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def render(self, **values: object) -> str:
        missing = self.placeholders - values.keys()
        if missing:
            raise PromptError(f"prompt {self.name!r}: missing placeholders {sorted(missing)}")
        unused = values.keys() - self.placeholders
        if unused:
            raise PromptError(f"prompt {self.name!r}: no such placeholders {sorted(unused)}")

        def fill(match: re.Match[str]) -> str:
            inner = match.group(1)
            if inner is None:
                return "{"
            if PLACEHOLDER.fullmatch(inner):
                return str(values[inner])
            return match.group(0)

        return TOKEN.sub(fill, self.template)


def parse_prompt(text: str, source: str = "<string>") -> Prompt:
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # Windows line endings
    parts = text.split("---\n", 2)
    if len(parts) != 3 or parts[0].strip():
        raise PromptError(f"{source}: must start with a '---' front matter block")
    try:
        meta = yaml.safe_load(parts[1])
    except yaml.YAMLError as error:
        raise PromptError(f"{source}: front matter is not valid YAML") from error
    if not isinstance(meta, dict):
        raise PromptError(f"{source}: front matter must be a mapping")
    for field in REQUIRED_FIELDS:
        value = meta.get(field)
        if value is None:
            raise PromptError(f"{source}: front matter lacks {field!r}")
        if not isinstance(value, str) or not value.strip():
            # YAML would turn an unquoted 1.10 into the float 1.1
            raise PromptError(f"{source}: {field!r} must be a non-empty string (quote it)")
    if not NAME.fullmatch(meta["name"]):
        raise PromptError(f"{source}: name {meta['name']!r} must match {NAME.pattern}")
    template = parts[2].strip() + "\n"
    _check_template(template, source)
    purpose = meta.get("purpose", "")
    if not isinstance(purpose, str):
        raise PromptError(f"{source}: 'purpose' must be a string")
    return Prompt(meta["name"], meta["version"], meta["model"], template, purpose.strip())


def load_prompt(name: str, prompts_dir: Path = PROMPTS_DIR) -> Prompt:
    if not NAME.fullmatch(name):  # before touching the file system: no path traversal
        raise PromptError(f"invalid prompt name {name!r}, must match {NAME.pattern}")
    path = prompts_dir / f"{name}.md"
    if not path.is_file():
        raise PromptError(f"no prompt file {path.name} in {prompts_dir}")
    prompt = parse_prompt(path.read_text(encoding="utf-8"), source=path.name)
    if prompt.name != name:
        raise PromptError(f"{path.name}: front matter name {prompt.name!r} != file name")
    return prompt


def prompt_sections(text: str) -> dict[str, str]:
    """Split rendered prompt text on its `## name` headings."""
    parts = re.split(r"^## (\w+)\n", text, flags=re.MULTILINE)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2], strict=True)}


def prompt_options(text: str) -> dict[str, str]:
    """Read `- key: description` lines into a dict."""
    return dict(line[2:].split(": ", 1) for line in text.splitlines() if line.startswith("- "))
