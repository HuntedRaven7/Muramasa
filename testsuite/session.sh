#!/usr/bin/env bash
# Start the compositor with headless wlroots backends and verify that it
# publishes a Wayland socket. smoke.sh feeds this script into the image over
# stdin; the overrides make the same code runnable against another wlroots
# compositor on the host for local proofs.
set -uo pipefail

COMPOSITOR="${COMPOSITOR:-umbriel}"
SESSION_ENV="${SESSION_ENV:-/usr/share/muramasa/session.env}"
WAIT_SECONDS="${WAIT_SECONDS:-15}"

runtime="$(mktemp -d)"
log="$runtime/compositor.log"
pid=""

cleanup() {
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
  rm -rf "$runtime"
}
trap cleanup EXIT

fail() {
  printf 'FAIL  %s\n' "$1" >&2
  if [ -s "$log" ]; then
    printf '%s\n' '--- compositor log ---' >&2
    cat "$log" >&2
    printf '%s\n' '--- end compositor log ---' >&2
  fi
  exit 1
}

if [ ! -r "$SESSION_ENV" ]; then
  fail "session environment $SESSION_ENV is missing or unreadable"
fi
set -a
# shellcheck disable=SC1090
. "$SESSION_ENV"
set +a
[ "${XDG_SESSION_TYPE:-}" = wayland ] ||
  fail "$SESSION_ENV declares XDG_SESSION_TYPE='${XDG_SESSION_TYPE:-<unset>}', expected wayland"

read -r -a cmd <<<"$COMPOSITOR"
[ "${#cmd[@]}" -gt 0 ] || fail 'COMPOSITOR is empty'

export XDG_RUNTIME_DIR="$runtime"
export WLR_BACKENDS=headless
export WLR_RENDERER=pixman
unset WAYLAND_DISPLAY

"${cmd[@]}" </dev/null >"$log" 2>&1 &
pid=$!

deadline=$((SECONDS + WAIT_SECONDS))
socket=''
while [ "$SECONDS" -lt "$deadline" ]; do
  socket="$(find "$runtime" -maxdepth 1 -type s -name 'wayland-*' -print -quit 2>/dev/null)"
  [ -n "$socket" ] && break
  sleep 0.2
done
[ -n "$socket" ] || fail "no Wayland socket appeared in $runtime within ${WAIT_SECONDS}s"

if [ -r "/proc/$pid/environ" ]; then
  running_type="$(tr '\0' '\n' <"/proc/$pid/environ" | sed -n 's/^XDG_SESSION_TYPE=//p' | head -n 1)"
  [ "$running_type" = wayland ] ||
    fail "running compositor has XDG_SESSION_TYPE='${running_type:-<unset>}', expected wayland"
fi

printf 'PASS  compositor started headless; socket %s; XDG_SESSION_TYPE=wayland\n' "${socket##*/}"
