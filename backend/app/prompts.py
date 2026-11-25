"""Prompt loader. Prompts live only in `prompts/*.md` (docs/decisions/prompts.md).

A prompt file is YAML front matter (`name`, `version`, `model`) followed by the prompt text.
`{placeholder}` (a lowercase identifier in single braces) is filled by `render`; any other brace,
such as a JSON example, is left alone. A placeholder without a value raises, and so does a value
without a placeholder (a typo would otherwise silently drop data from the prompt).
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
REQUIRED_FIELDS = ("name", "version", "model")


class PromptError(ValueError):
    """A prompt file is malformed, or was rendered with the wrong values."""


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    model: str  # the model this prompt was tuned for
    template: str

    @property
    def placeholders(self) -> set[str]:
        return set(PLACEHOLDER.findall(self.template))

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
        return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), self.template)


def parse_prompt(text: str, source: str = "<string>") -> Prompt:
    parts = text.split("---\n", 2)
    if len(parts) != 3 or parts[0].strip():
        raise PromptError(f"{source}: must start with a '---' front matter block")
    try:
        meta = yaml.safe_load(parts[1])
    except yaml.YAMLError as error:
        raise PromptError(f"{source}: front matter is not valid YAML") from error
    if not isinstance(meta, dict):
        raise PromptError(f"{source}: front matter must be a mapping")
    absent = [field for field in REQUIRED_FIELDS if not meta.get(field)]
    if absent:
        raise PromptError(f"{source}: front matter lacks {absent}")
    return Prompt(
        name=str(meta["name"]),
        version=str(meta["version"]),
        model=str(meta["model"]),
        template=parts[2].strip() + "\n",
    )


def load_prompt(name: str, prompts_dir: Path = PROMPTS_DIR) -> Prompt:
    path = prompts_dir / f"{name}.md"
    if not path.is_file():
        raise PromptError(f"no prompt file {path.name} in {prompts_dir}")
    prompt = parse_prompt(path.read_text(encoding="utf-8"), source=path.name)
    if prompt.name != name:
        raise PromptError(f"{path.name}: front matter name {prompt.name!r} != file name")
    return prompt
