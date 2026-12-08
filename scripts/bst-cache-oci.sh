#!/usr/bin/env bash
# Move the local BuildStream CAS to/from a GHCR OCI artifact.
#
# Keys:
#   BST_CACHE_KEY          complete, graph-keyed cache from a successful build
#   BST_CACHE_FALLBACK_KEY immutable snapshot for this run/attempt (partial)
#   BST_CACHE_LATEST_KEY   rolling pointer to the newest partial snapshot
#
# Only a complete publish writes .bst-cache-complete into the cache directory.
# Restore refuses a complete-key archive without that marker, so a timed-out
# checkpoint can never be mistaken for a complete cache even if a workflow bug
# publishes it under the complete tag.
#
# Slice actions also use:
#   BST_CACHE_SLICE        core or chunk-N; set for pull-slice and push-slice
#   BST_CACHE_DELTA_FROM   file listing CAS paths restored from the core slice
#   BST_SLICE_COMPLETE     true only when a slice finished inside its soft budget
#
# A slice writer excludes the paths recorded by pull-slice, so chunk archives
# carry only their own CAS objects. Assembly jobs pull slices and publish none.
#
# Sources live in GitHub Actions cache, not in the CAS archive. A failed build
# never publishes a complete key; it publishes an immutable snapshot plus the
# rolling pointer. Pull tries exact, newest partial, then this run's snapshot.
set -euo pipefail

CACHE_DIR="${HOME}/.cache/buildstream"
# oras rejects absolute file paths, so keep the archive relative to the workspace.
CACHE_ARCHIVE="buildstream-cache.tar.zst"
# Present only in archives published with BST_CACHE_KEY set, i.e. by a build
# that finished inside the soft budget. A partial snapshot must not carry it.
COMPLETE_MARKER=".bst-cache-complete"
ACTION="${1:-}"
DELTA_ARGS=()

: "${BST_CACHE_REF:?BST_CACHE_REF must be set}"

restore_cache() {
  local key="$1"
  local archive_path="${CACHE_DIR}/${CACHE_ARCHIVE}"
  local attempt downloaded

  # A ~28 GB download occasionally stalls and is cut off after ~10 minutes.
  # Retry a few times before giving up on the key; keep stderr visible so the
  # failure is diagnosable in CI logs instead of looking like a missing tag.
  downloaded=0
  for attempt in 1 2 3; do
    # The marker must come from the archive, not from an earlier restore.
    rm -f "$archive_path" "${CACHE_DIR}/${COMPLETE_MARKER}"
    echo "Pulling ${BST_CACHE_REF}:${key} (attempt ${attempt})"
    if oras pull "${BST_CACHE_REF}:${key}" --output "$CACHE_DIR"; then
      downloaded=1
      break
    fi
    echo "Pull of ${key} failed on attempt ${attempt}" >&2
  done
  if [ "$downloaded" -eq 0 ]; then
    echo "No cache for key ${key}; trying next" >&2
    return 1
  fi

  # oras writes named artifact files; it never unpacks tar layers. The archive
  # was created with a top-level buildstream/ directory, so unpack it one level
  # above CACHE_DIR to recreate the original layout. Without this step every
  # build starts with an empty CAS and takes hours instead of minutes.
  if [ ! -f "$archive_path" ]; then
    echo "Cache artifact ${key} is missing ${CACHE_ARCHIVE}; trying next" >&2
    return 1
  fi
  if ! tar --use-compress-program=zstd -xf "$archive_path" -C "$(dirname "$CACHE_DIR")"; then
    echo "Failed to unpack cache artifact ${key}; trying next" >&2
    return 1
  fi
  rm -f "$archive_path"
  if [ "$key" = "${BST_CACHE_KEY:-}" ]; then
    if [ ! -f "${CACHE_DIR}/${COMPLETE_MARKER}" ]; then
      echo "Cache artifact ${key} has no ${COMPLETE_MARKER}; not trusting it as complete" >&2
      # Do not leave an untrusted CAS behind for the next key to build on.
      rm -rf "$CACHE_DIR"
      mkdir -p "$CACHE_DIR"
      return 1
    fi
  else
    # A partial snapshot must never inherit a marker from an earlier restore.
    rm -f "${CACHE_DIR}/${COMPLETE_MARKER}"
  fi
  echo "Restored cache from ${key}"
}

pull_keys() {
  keys=()
  [ -n "${BST_CACHE_KEY:-}" ] && keys+=("$BST_CACHE_KEY")
  [ -n "${BST_CACHE_LATEST_KEY:-}" ] && keys+=("$BST_CACHE_LATEST_KEY")
  [ -n "${BST_CACHE_FALLBACK_KEY:-}" ] && keys+=("$BST_CACHE_FALLBACK_KEY")
  return 0
}

record_restored_objects() {
  local before="$1" after="$2"
  find "$CACHE_DIR" -mindepth 1 -type f -printf 'buildstream/%P\n' | sort >"$after"
  if [ -n "${BST_CACHE_DELTA_FROM:-}" ]; then
    comm -13 "$before" "$after" >>"$BST_CACHE_DELTA_FROM"
  fi
}

push_cache() {
  local complete="$1"
  if [ ! -d "$CACHE_DIR" ]; then
    echo "No local cache to push" >&2
    exit 0
  fi
  available_kb=$(df -Pk . | awk 'NR==2 {print $4}')
  if [ "${available_kb:-0}" -lt 1048576 ]; then
    echo "Less than 1 GiB free; skipping cache push" >&2
    exit 0
  fi

  local keys=()
  if [ "$complete" -eq 1 ]; then
    keys=("${BST_CACHE_KEY}")
  else
    [ -n "${BST_CACHE_FALLBACK_KEY:-}" ] && keys+=("$BST_CACHE_FALLBACK_KEY")
    [ -n "${BST_CACHE_LATEST_KEY:-}" ] && keys+=("$BST_CACHE_LATEST_KEY")
  fi
  if [ "${#keys[@]}" -eq 0 ]; then
    echo "No cache key configured; skipping cache push"
    exit 0
  fi

  if [ "$complete" -eq 1 ]; then
    : > "${CACHE_DIR}/${COMPLETE_MARKER}"
  else
    rm -f "${CACHE_DIR}/${COMPLETE_MARKER}"
  fi
  # Clean up the marker and the local archive even if a push fails.
  trap 'rm -f "${CACHE_DIR}/${COMPLETE_MARKER}" "${CACHE_ARCHIVE}"' EXIT

  echo "${GH_TOKEN}" | oras login ghcr.io -u "${GITHUB_ACTOR}" --password-stdin
  echo "Cache source: ${CACHE_DIR} ($(du -sh "${CACHE_DIR}" | cut -f1))"
  echo "Creating ${CACHE_ARCHIVE} ..."
  # Exclude sources (cached separately), daemon sockets, volatile scratch and
  # any CAS paths already published by the core slice.
  tar --use-compress-program=zstd \
    --exclude='sources/*' \
    --exclude='.cas-bootstrap/*' \
    --exclude='casserver-*.sock' \
    --exclude='cas/tmp/*' \
    --exclude='cas/staging/*' \
    --exclude='tmp/*' \
    "${DELTA_ARGS[@]}" \
    --ignore-failed-read \
    --warning=no-file-changed \
    -cf "$CACHE_ARCHIVE" \
    -C "$(dirname "$CACHE_DIR")" "$(basename "$CACHE_DIR")"
  echo "Archive size: $(du -h "${CACHE_ARCHIVE}" | cut -f1)"
  for key in "${keys[@]}"; do
    echo "Pushing ${CACHE_ARCHIVE} to ${BST_CACHE_REF}:${key} ..."
    oras push "${BST_CACHE_REF}:${key}" \
      "${CACHE_ARCHIVE}:application/vnd.muramasa.bst-cache.v1.tar.zst"
    echo "Pushed cache as ${key}"
  done
  rm -f "$CACHE_ARCHIVE"
}

case "$ACTION" in
  pull)
    pull_keys
    if [ "${#keys[@]}" -eq 0 ]; then
      echo "No cache keys configured; starting cold"
      exit 0
    fi
    mkdir -p "$CACHE_DIR"
    restored=0
    for key in "${keys[@]}"; do
      if restore_cache "$key"; then
        restored=1
        break
      fi
    done
    if [ "$restored" -eq 0 ]; then
      echo "No usable cache found; starting cold" >&2
    fi
    ;;

  pull-slice)
    : "${BST_CACHE_SLICE:?BST_CACHE_SLICE must be set}"
    pull_keys
    if [ "${#keys[@]}" -eq 0 ]; then
      echo "No cache keys configured; starting cold"
      exit 0
    fi
    mkdir -p "$CACHE_DIR"
    before="$(mktemp)"
    after="$(mktemp)"
    trap 'rm -f "$before" "$after"' EXIT
    find "$CACHE_DIR" -mindepth 1 -type f -printf 'buildstream/%P\n' | sort >"$before"
    restored=0
    for key in "${keys[@]}"; do
      if restore_cache "$key"; then
        restored=1
        record_restored_objects "$before" "$after"
        break
      fi
    done
    if [ "$restored" -eq 0 ]; then
      echo "No usable cache found; starting cold" >&2
    fi
    ;;

  push)
    push_cache "$([ -n "${BST_CACHE_KEY:-}" ] && echo 1 || echo 0)"
    ;;

  push-slice)
    : "${BST_CACHE_SLICE:?BST_CACHE_SLICE must be set}"
    if [ -n "${BST_CACHE_DELTA_FROM:-}" ] && [ -s "$BST_CACHE_DELTA_FROM" ]; then
      DELTA_ARGS=(--exclude-from="$BST_CACHE_DELTA_FROM")
    fi
    if [ "${BST_SLICE_COMPLETE:-false}" = "true" ]; then
      push_cache 1
    else
      push_cache 0
    fi
    ;;

  *)
    echo "usage: $0 {pull|pull-slice|push|push-slice}" >&2
    exit 2
    ;;
esac
