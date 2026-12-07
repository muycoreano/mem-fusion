#!/usr/bin/env bash
# Pre-commit privacy gate. Blocks a commit if any staged file contains a term
# from .privacy-terms.local or .git/info/privacy-terms (one case-insensitive
# regex per line; never committed). Fails closed if no list is found.
set -euo pipefail
root="$(git rev-parse --show-toplevel)"
terms="$root/.privacy-terms.local"
[[ -f "$terms" ]] || terms="$(git rev-parse --git-common-dir)/info/privacy-terms"   # shared by all worktrees
[[ -f "$terms" ]] || { echo "privacy_scan: BLOCKED. No term list (.privacy-terms.local or .git/info/privacy-terms)" >&2; exit 1; }
pattern="$(grep -v -e '^\s*#' -e '^\s*$' "$terms" | paste -sd'|' -)"
[[ -n "$pattern" ]] || exit 0
# System grep, not `git grep`: git's regex engine on macOS ignores \b, which silently
# disabled every word-boundary term. Read each staged blob and scan it.
hits=""
while IFS= read -r -d '' f; do
  h="$(git show ":$f" 2>/dev/null | grep -n -i -I -E "$pattern" || true)"
  [[ -n "$h" ]] && hits+="$(printf '%s\n' "$h" | sed "s|^|$f:|")"$'\n'
done < <(git diff --cached --name-only --diff-filter=ACMR -z)
# Self-test: the scanner must catch a known term, or it is broken.
first="$(grep -v -e '^\s*#' -e '^\s*$' "$terms" | head -1)"
probe="$(printf '%s' "$first" | sed 's/\\b//g; s/[()?|]//g')"
printf '%s\n' "$probe" | grep -q -i -E "$pattern" || { echo "privacy_scan: BLOCKED. Self-test failed: scanner can't match '$probe'" >&2; exit 1; }
if [[ -n "$hits" ]]; then
  echo "privacy_scan: BLOCKED. Private terms found in staged files:" >&2
  echo "$hits" | sed 's/^/  /' >&2
  exit 1
fi
echo "privacy_scan: clean"
