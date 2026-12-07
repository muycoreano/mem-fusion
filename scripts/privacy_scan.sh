#!/usr/bin/env bash
# Pre-commit privacy gate. Blocks a commit if any staged file contains a term
# from .privacy-terms.local (one case-insensitive regex per line; git-ignored,
# so the list of private terms never enters the repo).
set -euo pipefail
root="$(git rev-parse --show-toplevel)"
terms="$root/.privacy-terms.local"
[[ -f "$terms" ]] || { echo "privacy_scan: no .privacy-terms.local; skipping" >&2; exit 0; }
pattern="$(grep -v -e '^\s*#' -e '^\s*$' "$terms" | paste -sd'|' -)"
[[ -n "$pattern" ]] || exit 0
hits="$(git diff --cached --name-only --diff-filter=ACMR -z | xargs -0 -r git grep --cached -n -i -I -E "$pattern" -- 2>/dev/null || true)"
if [[ -n "$hits" ]]; then
  echo "privacy_scan: BLOCKED. Private terms found in staged files:" >&2
  echo "$hits" | sed 's/^/  /' >&2
  exit 1
fi
echo "privacy_scan: clean"
