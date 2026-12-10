#!/usr/bin/env bash
# Move the Dakota pin to the newest commit with a successful build.yml push
# run on the pinned branch. That run filled Bluefin's public cache, so the
# junctioned elements download instead of building. Prints the commit; exits
# 0 with no write when already pinned.
#
# Needs: gh (authenticated), curl, sha256sum.
set -euo pipefail
cd "$(dirname "$0")/.."

UPSTREAM=${DAKOTA_REPO:-projectbluefin/dakota}
BRANCH=${DAKOTA_BRANCH:-testing}
VERSIONS=include/versions.yml

sha=$(gh api \
    "repos/${UPSTREAM}/actions/workflows/build.yml/runs?branch=${BRANCH}&event=push&status=success&per_page=1" \
    --jq '.workflow_runs[0].head_sha // empty')
if ! [[ "$sha" =~ ^[0-9a-f]{40}$ ]]; then
    echo "update-dakota: no successful build.yml push run on ${UPSTREAM}@${BRANCH}" >&2
    exit 1
fi

current=$(sed -n 's/^ *dakota-ref: *"\([0-9a-f]\{40\}\)".*/\1/p' "$VERSIONS")
if [[ -z "$current" ]] || ! grep -q '^ *dakota-tarball-sha256:' "$VERSIONS"; then
    echo "update-dakota: ${VERSIONS} has no complete Dakota pin" >&2
    exit 1
fi
if [[ "$current" == "$sha" ]]; then
    echo "update-dakota: already at ${UPSTREAM}@${sha}"
    exit 0
fi

url="https://github.com/${UPSTREAM}/archive/${sha}.tar.gz"
digest=$(curl -fsSL "$url" | sha256sum | cut -d' ' -f1)
if ! [[ "$digest" =~ ^[0-9a-f]{64}$ ]]; then
    echo "update-dakota: no SHA-256 for ${url}" >&2
    exit 1
fi

tmp=$(mktemp "${VERSIONS}.XXXXXX")
trap 'rm -f "$tmp"' EXIT
cp -p "$VERSIONS" "$tmp"
sed -e "s#^ *dakota-ref: .*#  dakota-ref: \"${sha}\"#" \
    -e "s#^ *dakota-tarball-sha256: .*#  dakota-tarball-sha256: \"${digest}\"#" \
    "$VERSIONS" > "$tmp"
mv "$tmp" "$VERSIONS"
trap - EXIT
echo "update-dakota: ${current} -> ${sha}"
