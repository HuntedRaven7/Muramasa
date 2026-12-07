#!/usr/bin/env bash
# Verify the supply-chain proofs on a promoted image pair.
# Shared by `just verify` and rollback-stable.yml. Read-only: never moves tags.
set -euo pipefail

usage() {
  echo "usage: ${0##*/} [--both] <tag|sha256:digest>" >&2
}

both=0
if [[ "${1:-}" == "--both" ]]; then
  both=1
  shift
fi
if [[ $# -ne 1 || "$1" == "-h" || "$1" == "--help" ]]; then
  usage
  exit 2
fi

reference=$1
image=${IMAGE:-ghcr.io/huntedraven7/muramasa}
repo_owner=${REPO_OWNER:-HuntedRaven7}
repo=${repo_owner}/Muramasa
issuer=https://token.actions.githubusercontent.com
sbom_type=application/vnd.spdx+json
identity_regexp='^https://github\.com/'"${repo_owner}"'/Muramasa/\.github/workflows/build\.yml@refs/heads/(testing|gh-readonly-queue/testing/.+)$'

for tool in cosign oras gh python3; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "FAIL: required tool '$tool' is not installed" >&2
    exit 1
  fi
done

if [[ "$reference" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  selector="@${reference}"
elif [[ "$reference" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]]; then
  selector=":${reference}"
else
  echo "ERROR: reference must be a tag or sha256:<64 hex digits>, got '$reference'" >&2
  usage
  exit 2
fi

fail=0

verify_image() {
  local name=$1 target=$2 sbom_json sbom_digests
  echo "==> ${name}: ${target}"

  if cosign verify \
      --certificate-identity-regexp "$identity_regexp" \
      --certificate-oidc-issuer "$issuer" \
      "$target" >/dev/null 2>&1; then
    echo "PASS: ${name}: keyless cosign signature"
  else
    echo "FAIL: ${name}: missing or invalid keyless signature (${identity_regexp})" >&2
    fail=1
  fi

  if ! sbom_json=$(oras discover --artifact-type "$sbom_type" --format json "$target" 2>/dev/null); then
    echo "FAIL: ${name}: SBOM referrer discovery failed (oras discover)" >&2
    fail=1
  else
    sbom_digests=$(printf '%s\n' "$sbom_json" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
for r in data.get("referrers", []):
    if r.get("artifactType") == sys.argv[1] and r.get("digest"):
        print(r["digest"])
' "$sbom_type" 2>/dev/null) || sbom_digests=""
    if [[ -z "$sbom_digests" ]]; then
      echo "FAIL: ${name}: no SBOM referrer (${sbom_type})" >&2
      fail=1
    else
      echo "PASS: ${name}: SBOM referrer $(printf '%s\n' "$sbom_digests" | head -n1)"
    fi
  fi

  # gh enforces the SLSA v1 provenance predicate and checks the signing repo.
  if gh attestation verify "oci://${target}" --repo "$repo" >/dev/null 2>&1; then
    echo "PASS: ${name}: SLSA provenance attestation (${repo})"
  else
    echo "FAIL: ${name}: missing or invalid SLSA provenance attestation (${repo})" >&2
    fail=1
  fi
}

verify_image "base" "${image}${selector}"
if [[ "$both" -eq 1 ]]; then
  verify_image "nvidia" "${image}-nvidia${selector}"
fi

if [[ "$fail" -ne 0 ]]; then
  echo "FAIL: supply-chain verification incomplete for '${reference}'" >&2
else
  echo "PASS: supply-chain verification complete for '${reference}'"
fi
exit "$fail"
