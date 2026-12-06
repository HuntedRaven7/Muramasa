#!/usr/bin/env bash
# Compare the published stream image with the local build for PR comments.
set -euo pipefail

old="${1:?usage: image-diff.sh OLD NEW OUTPUT}"
new="${2:?usage: image-diff.sh OLD NEW OUTPUT}"
out="${3:?usage: image-diff.sh OLD NEW OUTPUT}"
read -r -a podmans <<< "${PODMAN:-podman}"

{
  echo "## Image diff"
  echo
  echo '```text'
  set +e
  "${podmans[@]}" image exists "$old" >/dev/null 2>&1
  exists=$?
  set -e
  case "$exists" in
    0) "${podmans[@]}" image diff "$old" "$new" ;;
    1) echo "(old image not available locally)" ;;
    *) echo "failed to check old image with podman" >&2; exit "$exists" ;;
  esac
  echo '```'
} > "$out"

echo "wrote $out"
