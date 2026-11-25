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
if ! git -C "$root" rev-parse -q --verify origin/pr-assets >/dev/null; then
  # First use: create pr-assets as a true orphan (no parent, only a README), never a copy of main.
  blob=$(echo "Screenshots for pull requests. Uploaded by scripts/pr-image.sh." | git -C "$root" hash-object -w --stdin)
  tree=$(printf '100644 blob %s\tREADME.md\n' "$blob" | git -C "$root" mktree)
  first=$(git -C "$root" commit-tree "$tree" -m "Start pr-assets (screenshots for pull requests)")
  git -C "$root" push -q origin "$first:refs/heads/pr-assets"
  git -C "$root" fetch -q origin pr-assets
fi
git -C "$root" worktree add -q --detach "$tmp" origin/pr-assets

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
