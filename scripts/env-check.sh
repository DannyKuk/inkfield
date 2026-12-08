#!/usr/bin/env bash
# Run it yourself: prints key names only (never values) of unused keys in .env and of missing required keys.
set -u
cd "$(dirname "$0")/.." || exit 1
ENV_FILE="${1:-.env}"
EXAMPLE=".env.example"

# Key names of a file: drop comments and lines without "=", keep the text before the first "=".
names() { sed -e '/^[[:space:]]*#/d' -e '/=/!d' -e 's/^[[:space:]]*export[[:space:]]\{1,\}//' "$1" | cut -d= -f1 | tr -d ' \t' | sort -u; }
# Known keys: every `KEY=` line of the example, commented or not, plus the names in the docs/setup.md table.
known() {
  sed -e 's/^#[[:space:]]*//' "$EXAMPLE" | grep -E '^[A-Z][A-Z0-9_]*=' | cut -d= -f1
  # shellcheck disable=SC2016
  grep -oE '^\| `[A-Z][A-Z0-9_]*`' docs/setup.md | tr -d '|` '
}
# Keys of .env that have a value, by name only.
filled() { sed -e '/^[[:space:]]*#/d' -e '/=./!d' -e 's/^[[:space:]]*export[[:space:]]\{1,\}//' "$ENV_FILE" | cut -d= -f1 | tr -d ' \t' | sort -u; }

[ -f "$ENV_FILE" ] || { echo "No $ENV_FILE found: copy .env.example to .env first."; exit 1; }

unused=$(comm -23 <(names "$ENV_FILE") <(known | sort -u))
missing=$(comm -23 <(names "$EXAMPLE") <(filled))

echo "Unused keys in $ENV_FILE (nothing reads them; safe to delete):"
if [ -n "$unused" ]; then printf '%s\n' "$unused" | sed 's/^/  /'; else echo "  none"; fi
echo "Required keys missing or empty in $ENV_FILE:"
if [ -n "$missing" ]; then printf '%s\n' "$missing" | sed 's/^/  /'; else echo "  none"; fi
[ -z "$unused$missing" ]
