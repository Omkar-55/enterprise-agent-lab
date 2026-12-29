#!/usr/bin/env bash
# Copies the recorded-demos site into a clean folder and refuses to finish if
# anything other than the site is in it. Usage: build_pages_site.sh <empty output folder>
set -euo pipefail

src="generative_ui_agents/static_demos"
out="${1:?usage: build_pages_site.sh <output folder>}"
mkdir -p "$out"
[ -z "$(ls -A "$out")" ] || { echo "$out is not empty"; exit 1; }

# Only the files the pages load. The build script, tests and README stay out.
cp "$src"/{index.html,play.html,player.js,replay.css} "$out"/
for part in kit img sessions; do cp -R "$src/$part" "$out/$part"; done

fail() { echo "Refusing to publish: $1"; exit 1; }

odd="$(find "$out" ! -type d ! \( -type f \( -name '*.html' -o -name '*.js' -o -name '*.css' -o -name '*.json' -o -name '*.png' -o -name '*.jpg' -o -name '*.gif' \) \) )"
[ -z "$odd" ] || fail "unexpected files: $odd"
hidden="$(find "$out" -mindepth 1 -name '.*')"
[ -z "$hidden" ] || fail "hidden files: $hidden"

# Keys, tokens, private keys, .env mentions, and paths from someone's machine. Prints file names only.
secrets='sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|xox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY|[A-Z]+_API_KEY|(^|[^A-Za-z0-9_])\.env([^A-Za-z0-9_]|$)'
paths='/(home|Users|root|tmp|mnt|private|var)/[A-Za-z0-9._-]+|[A-Za-z]:\\+Users|localhost|127\.0\.0\.1'
found="$(grep -rlaE -e "$secrets" "$out" || true)"
[ -z "$found" ] || fail "possible key or .env reference in: $found"
found="$(grep -rlaE -e "$paths" "$out" || true)"
[ -z "$found" ] || fail "local path or address in: $found"

echo "Site is clean: $(find "$out" -type f | wc -l | tr -d ' ') files"
find "$out" -type f | sort
