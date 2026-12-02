#!/usr/bin/env bash
# Sets an issue's Status (and optionally Area and Size) on the "Map prototyper roadmap" board (project 5),
# adding the issue first if it isn't on the board. Done is set by GitHub when the issue closes, or here if a card stays in another status.
#   scripts/board.sh <issue#> <Backlog|Ready|In progress|In review|Done> [area] [S|M|L]
#   areas: "Sketch reading" Rules Bots Agent Scene "Editor and UI" Evals "Showcase and docs" Infra
set -euo pipefail

OWNER=DannyKuk
REPO=map-prototyper
PROJECT_NUMBER=5
PROJECT_ID=PVT_kwHOBqTJc84BtKd4
STATUS_FIELD=PVTSSF_lAHOBqTJc84BtKd4zhrVOJY
AREA_FIELD=PVTSSF_lAHOBqTJc84BtKd4zhrVOS4
SIZE_FIELD=PVTSSF_lAHOBqTJc84BtKd4zhrVOTk

if [[ $# -lt 2 ]]; then
  echo "usage: scripts/board.sh <issue#> <Backlog|Ready|In progress|In review|Done> [area] [S|M|L]" >&2
  exit 2
fi
issue=$1

case $2 in
  Backlog) status=0b0d33cb ;;
  Ready) status=450d1a28 ;;
  "In progress") status=1a4f2aa3 ;;
  "In review") status=fddee04e ;;
  Done) status=fc98324f ;;
  *) echo "unknown status '$2'" >&2; exit 2 ;;
esac

area=""
case ${3:-} in
  "") ;;
  "Sketch reading") area=cc8aa823 ;;
  Rules) area=6bb9b1a6 ;;
  Bots) area=0188f937 ;;
  Agent) area=c581799f ;;
  Scene) area=0b78287c ;;
  "Editor and UI") area=dcc866ec ;;
  Evals) area=0d33f0f1 ;;
  "Showcase and docs") area=eb7b97d5 ;;
  Infra) area=b3624fd5 ;;
  *) echo "unknown area '$3'" >&2; exit 2 ;;
esac

size=""
case ${4:-} in
  "") ;;
  S) size=f5d3910a ;;
  M) size=04357730 ;;
  L) size=44cce740 ;;
  *) echo "unknown size '$4' (S, M or L)" >&2; exit 2 ;;
esac

find_item() {
  gh api graphql -F number="$issue" -f owner="$OWNER" -f repo="$REPO" -f query='
    query($owner: String!, $repo: String!, $number: Int!) {
      repository(owner: $owner, name: $repo) {
        issue(number: $number) { projectItems(first: 20) { nodes { id project { id } } } }
      }
    }' --jq ".data.repository.issue.projectItems.nodes[] | select(.project.id == \"$PROJECT_ID\") | .id"
}

item=$(find_item)
if [[ -z $item ]]; then
  # The board's auto-add workflow may add a new issue at the same moment; then look it up again.
  item=$(gh project item-add "$PROJECT_NUMBER" --owner "$OWNER" \
    --url "https://github.com/$OWNER/$REPO/issues/$issue" --format json --jq .id 2>/dev/null) || true
  for _ in 1 2 3 4 5; do
    [[ -n $item ]] && break
    sleep 2
    item=$(find_item)
  done
  [[ -n $item ]] || { echo "could not find or add #$issue on the board" >&2; exit 1; }
fi

set_field() {
  gh project item-edit --project-id "$PROJECT_ID" --id "$item" --field-id "$1" --single-select-option-id "$2" >/dev/null
}
set_field "$STATUS_FIELD" "$status"
[[ -n $area ]] && set_field "$AREA_FIELD" "$area"
[[ -n $size ]] && set_field "$SIZE_FIELD" "$size"
echo "#$issue -> $2${3:+, $3}${4:+, $4}"
