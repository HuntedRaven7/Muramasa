#!/usr/bin/env bash
# Shared harness for tests/shell/test-*. Source it, never run it directly.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
HERE="$ROOT/tests/shell"
FIXTURES="$HERE/fixtures"

TEST_TMP="$(mktemp -d "${TMPDIR:-/tmp}/muramasa-shell-test.XXXXXX")"
export HOME="$TEST_TMP/home"
mkdir -p "$HOME"
# Stub CLIs shadow real podman/oras/compositor for the lifetime of one test.
export PATH="$FIXTURES/bin:$PATH"
export STUB_LOG="$TEST_TMP/stub.log"
: >"$STUB_LOG"
trap 'rm -rf "$TEST_TMP"' EXIT

ok() {
  printf 'ok    %s\n' "$1"
}

fail() {
  printf 'FAIL  %s\n' "$1" >&2
  exit 1
}

assert_eq() {
  local label="$1" expected="$2" actual="$3"
  [ "$actual" = "$expected" ] ||
    fail "$label: expected <$expected>, got <$actual>"
  ok "$label"
}

assert_contains() {
  local label="$1" needle="$2" haystack="$3"
  [[ "$haystack" == *"$needle"* ]] ||
    fail "$label: expected <$needle> in <$haystack>"
  ok "$label"
}

assert_not_contains() {
  local label="$1" needle="$2" haystack="$3"
  [[ "$haystack" != *"$needle"* ]] ||
    fail "$label: did not expect <$needle> in <$haystack>"
  ok "$label"
}
