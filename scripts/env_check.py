"""Unused and missing keys of a .env file; prints key names only, never a value or line text."""

import io
import logging
import re
import sys
from pathlib import Path

from dotenv import dotenv_values
from dotenv.parser import parse_stream

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_NAME = 40  # a longer "name" is more likely a pasted secret than a setting
logging.getLogger("dotenv").setLevel(logging.CRITICAL)  # its warnings quote line numbers only


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def keys_of(text: str) -> tuple[list[str], int]:
    """Valid key names in a dotenv text, and how many statements could not be read as a name."""
    names, unreadable = [], 0
    for binding in parse_stream(io.StringIO(text, newline="")):
        if binding.error:
            unreadable += 1
        elif binding.key is not None:
            # a line without "=" (value None) may be a pasted secret, never a name
            if (
                binding.value is not None
                and NAME.match(binding.key)
                and len(binding.key) <= MAX_NAME
            ):
                names.append(binding.key)
            else:
                unreadable += 1
    return names, unreadable


def known_names(example: str, setup_doc: str) -> set[str]:
    commented = re.findall(r"^#\s*([A-Z][A-Z0-9_]*)=", example, re.M)
    table = re.findall(r"^\| `([A-Z][A-Z0-9_]*)`", setup_doc, re.M)
    return {n.lower() for n in [*keys_of(example)[0], *commented, *table]}


def main(env_file: Path) -> int:
    if not env_file.is_file():
        print(f"No {env_file.name} found: copy .env.example to .env first.")
        return 1
    example, setup_doc = read(ROOT / ".env.example"), read(ROOT / "docs" / "setup.md")
    names, unreadable = keys_of(read(env_file))
    # The app's own reader; an empty value counts as not set (env_ignore_empty).
    values = dotenv_values(stream=io.StringIO(read(env_file), newline=""))
    filled = {k.lower() for k, v in values.items() if v}
    known = known_names(example, setup_doc)
    unused = sorted({n for n in names if n.lower() not in known})
    missing = sorted({n for n in keys_of(example)[0] if n.lower() not in filled})

    print(f"Unused keys in {env_file.name} (nothing reads them; safe to delete):")
    print("\n".join(f"  {n}" for n in unused) or "  none")
    print(f"Required keys missing or empty in {env_file.name}:")
    print("\n".join(f"  {n}" for n in missing) or "  none")
    if unreadable:
        print(f"{unreadable} line(s) could not be read as KEY=value (not shown).")
    return int(bool(unused or missing or unreadable))


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / ".env")))
