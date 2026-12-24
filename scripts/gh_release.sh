#!/usr/bin/env bash
# Tag a released version and publish its GitHub release, with the version's
# CHANGELOG.md section as the notes. Run it on main right after the release
# commit is pushed.
#
#   scripts/gh_release.sh <version>            tag HEAD as v<version> and publish
#   scripts/gh_release.sh <version> <commit>   the same for an older release commit
#   scripts/gh_release.sh --notes <version>    print the notes only; changes nothing
#
# The newest version (the one in mfl/__init__.py) is marked "Latest"; any other
# is published without moving that mark. Running it again for a version that is
# already published changes nothing.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

notes_only=0
if [ "${1:-}" = "--notes" ]; then notes_only=1; shift; fi
version="${1:?usage: scripts/gh_release.sh [--notes] <version> [<commit>]}"
commit="${2:-HEAD}"
tag="v$version"

notes="$(mktemp)"
trap 'rm -f "$notes"' EXIT
# The section runs from its "## [x.y.z]" heading to the next "## [" heading.
awk -v head="## [$version]" '
  /^## \[/ { on = (index($0, head) == 1); next }
  on && /^---[[:space:]]*$/ { next }
  on { print }
' CHANGELOG.md | sed -e '/./,$!d' > "$notes"
if ! grep -q '[^[:space:]]' "$notes"; then
  echo "gh_release: CHANGELOG.md has no section for $version" >&2
  exit 1
fi
if [ "$notes_only" = 1 ]; then cat "$notes"; exit 0; fi

current="$(grep -oE '[0-9]+\.[0-9]+\.[0-9]+' mfl/__init__.py | tail -1)"
sha="$(git rev-parse --verify "$commit^{commit}")"
if [ "$commit" = "HEAD" ] && [ "$version" != "$current" ]; then
  echo "gh_release: HEAD holds $current, not $version; name the release commit" >&2
  exit 1
fi
if ! git merge-base --is-ancestor "$sha" origin/main; then
  echo "gh_release: $sha is not on origin/main; push the release commit first" >&2
  exit 1
fi

if git rev-parse -q --verify "refs/tags/$tag" >/dev/null; then
  [ "$(git rev-parse "$tag^{commit}")" = "$sha" ] || {
    echo "gh_release: $tag already names another commit; a shipped number is never reused" >&2
    exit 1
  }
else
  # The tag carries the release commit's date, so tags made later sort correctly.
  GIT_COMMITTER_DATE="$(git log -1 --format=%cI "$sha")" \
    git tag -a "$tag" "$sha" -m "mem-fusion $version"
fi
git push origin "refs/tags/$tag"

if gh release view "$tag" >/dev/null 2>&1; then
  echo "gh_release: $tag is already published"
  exit 0
fi
latest=false
[ "$version" = "$current" ] && latest=true
gh release create "$tag" --verify-tag --title "mem-fusion $version" \
  --notes-file "$notes" --latest="$latest"
