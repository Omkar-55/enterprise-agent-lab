#!/usr/bin/env bash
# Install the skills in this folder for Claude Code.
#
#   ./install.sh                 # personal: ~/.claude/skills (all projects)
#   ./install.sh --project DIR   # one project: DIR/.claude/skills
#   ./install.sh --link          # symlink instead of copy (edits here apply live)
#
# Existing skills with the same name are replaced; nothing else is touched.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${HOME}/.claude/skills"
MODE=copy
while [[ $# -gt 0 ]]; do
  case "$1" in
    --project) DEST="$2/.claude/skills"; shift 2 ;;
    --link) MODE=link; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
mkdir -p "$DEST"
for skill in "$HERE"/skills/*/; do
  name="$(basename "$skill")"
  rm -rf "${DEST:?}/${name}"
  if [[ "$MODE" == link ]]; then ln -s "${skill%/}" "$DEST/$name"; else cp -R "${skill%/}" "$DEST/$name"; fi
  echo "installed $name -> $DEST/$name ($MODE)"
done
echo "Restart Claude Code (or start a new session) to pick them up."
