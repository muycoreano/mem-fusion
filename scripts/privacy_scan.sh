#!/usr/bin/env bash
# Pre-commit privacy gate. Blocks a commit if any staged file contains a term
# from .privacy-terms.local or .git/info/privacy-terms (one case-insensitive
# regex per line; never committed). Fails closed if no list is found.
# With --text FILE..., scans those files instead of the staged ones.
set -euo pipefail
root="$(git rev-parse --show-toplevel)"
terms="$root/.privacy-terms.local"
[[ -f "$terms" ]] || terms="$(git rev-parse --git-common-dir)/info/privacy-terms"   # shared by all worktrees
[[ -f "$terms" ]] || { echo "privacy_scan: BLOCKED. No term list (.privacy-terms.local or .git/info/privacy-terms)" >&2; exit 1; }
pattern="$(grep -v -e '^\s*#' -e '^\s*$' "$terms" | paste -sd'|' -)"
[[ -n "$pattern" ]] || exit 0
# `privacy_scan.sh --text FILE...` scans files that are not staged, such as the text of an
# issue, a comment or a pull request, before it is posted.
if [[ "${1:-}" == "--text" ]]; then
  shift
  [[ $# -gt 0 ]] || { echo "privacy_scan: --text needs at least one file" >&2; exit 2; }
  if hits="$(grep -n -i -I -E "$pattern" -- "$@")"; then
    echo "privacy_scan: BLOCKED. Private terms found:" >&2
    echo "$hits" | sed 's/^/  /' >&2
    exit 1
  fi
  echo "privacy_scan: clean"
  exit 0
fi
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
