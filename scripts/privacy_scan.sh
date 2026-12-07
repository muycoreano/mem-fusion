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
hits="$(git diff --cached --name-only --diff-filter=ACMR -z | xargs -0 -r git grep --cached -n -i -I -E "$pattern" -- 2>/dev/null || true)"
if [[ -n "$hits" ]]; then
  echo "privacy_scan: BLOCKED. Private terms found in staged files:" >&2
  echo "$hits" | sed 's/^/  /' >&2
  exit 1
fi
echo "privacy_scan: clean"
