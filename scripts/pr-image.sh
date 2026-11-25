#!/usr/bin/env bash
# Uploads screenshots for a pull request to the orphan `pr-assets` branch (folder pr-<n>/) and prints
# the Markdown to paste into the PR. Images render for anyone who can see the repo.
#   scripts/pr-image.sh <pr-number> <image> [<image> ...]
# Look at every image first: no keys, no personal data. Photos (jpg/heic) are refused: they can carry
# GPS metadata; export a screenshot as .png instead.
set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo "usage: scripts/pr-image.sh <pr-number> <image.png> [...]" >&2
  exit 2
fi
pr=$1; shift
root=$(git rev-parse --show-toplevel)
repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)

for f in "$@"; do
  [[ -f $f ]] || { echo "no such file: $f" >&2; exit 1; }
  lower=$(printf '%s' "$f" | tr '[:upper:]' '[:lower:]')  # macOS ships bash 3.2: no ${f,,}
  case $lower in
    *.png|*.gif|*.webp|*.svg) ;;
    *) echo "refused: $f (use .png/.gif/.webp/.svg; photos can carry GPS metadata)" >&2; exit 1 ;;
  esac
done

tmp=$(mktemp -d)
trap 'git -C "$root" worktree remove --force "$tmp" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT

git -C "$root" fetch -q origin pr-assets 2>/dev/null || true
if git -C "$root" rev-parse -q --verify origin/pr-assets >/dev/null; then
  git -C "$root" worktree add -q "$tmp" origin/pr-assets --detach
else
  git -C "$root" worktree add -q --detach "$tmp"
  git -C "$tmp" checkout -q --orphan pr-assets-tmp
  git -C "$tmp" rm -rq . >/dev/null 2>&1 || true
  echo "Screenshots for pull requests. Uploaded by scripts/pr-image.sh." > "$tmp/README.md"
  git -C "$tmp" add README.md
fi

mkdir -p "$tmp/pr-$pr"
for f in "$@"; do cp "$f" "$tmp/pr-$pr/"; done
git -C "$tmp" add "pr-$pr"
git -C "$tmp" commit -q -m "Screenshots for #$pr"
git -C "$tmp" push -q origin HEAD:refs/heads/pr-assets

echo
for f in "$@"; do
  name=$(basename "$f")
  echo "![${name%.*}](https://github.com/$repo/blob/pr-assets/pr-$pr/$name?raw=true)"
done
