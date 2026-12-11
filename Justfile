# Muramasa build tasks. BuildStream runs inside the pinned FSDK bst2 container;
# BST is not installed on the host.

podman := env("PODMAN", "podman")
image_name := env("BUILD_IMAGE_NAME", "muramasa")
image_tag := env("BUILD_IMAGE_TAG", "latest")
# Digest of the bst2 image with BuildStream 2.8, used by Dakota's GNOME 51.2 junction.
bst2_image := env("BST2_IMAGE", "registry.gitlab.com/freedesktop-sdk/infrastructure/freedesktop-sdk-docker-images/bst2@sha256:ca6001c4fb10ddab1a6d48d50f781e09bcf9525321338ab2935962dd4f5196cc")
registry := env("IMAGE_REGISTRY", "ghcr.io/huntedraven7")
repo_owner := env("REPO_OWNER", "HuntedRaven7")
nvidia := env("BUILD_NVIDIA", "false")

# Run any bst command inside the bst2 container.
bst *ARGS:
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p "${HOME}/.cache/buildstream" .build-out
    {{podman}} run --rm --privileged --device /dev/fuse --network=host \
      -v "{{justfile_directory()}}:/src:rw" \
      -v "${HOME}/.cache/buildstream:/root/.cache/buildstream:rw" \
      -w /src "{{bst2_image}}" \
      bash -c 'git config --global --add safe.directory "*" && bst --config /src/buildstream-ci.conf --colors "$@"' -- --no-interactive {{ARGS}}

# Flavor-aware shortcut: `just flavor-build nvidia` builds -o nvidia true.
flavor-build flavor="base":
    #!/usr/bin/env bash
    set -euo pipefail
    case "{{flavor}}" in
      base)   just bst build oci/muramasa.bst ;;
      nvidia) just bst -o nvidia true build oci/muramasa.bst ;;
      *) echo "usage: just flavor-build {base|nvidia}" >&2; exit 2 ;;
    esac

cache-pull:
    scripts/bst-cache-oci.sh pull

# List published cache archives in GHCR.
cache-list:
    python3 scripts/bst-local-cache.py list

# Seed the local cache from a published archive (default: newest partial).
bootstrap-cache tag="bst-Linux-base-partial":
    python3 scripts/bst-local-cache.py bootstrap "{{tag}}"

# Show how many elements of a target are already in the local cache.
cache-status target="oci/muramasa.bst":
    just bst show --deps all --format '%{name}::%{state}' "{{target}}" \
      | python3 scripts/bst-local-cache.py states

cache-push:
    scripts/bst-cache-oci.sh push

# Structural element checks (no BuildStream or network needed).
bst-lint *ARGS:
    PYTHONDONTWRITEBYTECODE=1 python3 scripts/bst-lint.py {{ARGS}}

unit-tests:
    #!/usr/bin/env bash
    set -euo pipefail
    modules=()
    for name in test_scripts test_docs_contract test_cache_trust test_local_sources test_tool_pins test_estimate_build test_alignment_check test_cache_config test_update_dakota; do
      if [[ -f "tests/${name}.py" ]]; then
        modules+=("tests.${name}")
      fi
    done
    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest "${modules[@]}" -v

check-workflows:
    PYTHONDONTWRITEBYTECODE=1 python3 scripts/check_workflows.py

# Refuse stray files under BuildStream local source directories.
check-local-sources:
    PYTHONDONTWRITEBYTECODE=1 python3 scripts/check-local-sources.py

# Validate the element graph without building.
validate: bst-lint check-workflows unit-tests check-local-sources
    just check-pins
    just bst show oci/muramasa.bst

check-pins:
    PYTHONDONTWRITEBYTECODE=1 python3 scripts/check-pins.py

bst-build:
    just bst build oci/muramasa.bst

# Checkout the OCI layout and load it into podman.
export:
    #!/usr/bin/env bash
    set -euo pipefail
    rm -rf .build-out
    just bst artifact checkout oci/muramasa.bst --directory /src/.build-out
    IMAGE_ID=$({{podman}} pull -q oci:.build-out)
    {{podman}} tag "$IMAGE_ID" "{{image_name}}:{{image_tag}}"
    {{podman}} images | grep -E '{{image_name}}|REPOSITORY' || true

# Generate an SPDX 2.3 SBOM from the BuildStream source graph.
sbom:
    #!/usr/bin/env bash
    set -euo pipefail
    REF=$(grep 'bst-sbom-ref:' include/versions.yml | sed -E 's/.*"(.*)"/\1/')
    python3 -m pip install --quiet --user "git+https://gitlab.com/BuildStream/buildstream-sbom.git@${REF}"
    mkdir -p sbom_out
    just bst show oci/muramasa.bst --deps all >/dev/null
    ~/.local/bin/buildstream-sbom oci/muramasa.bst \
      --spdx-name muramasa \
      --spdx-namespace "https://github.com/HuntedRaven7/Muramasa/sbom/$(git rev-parse HEAD)" \
      --spdx-creator "Tool: buildstream-sbom" \
      --spdx-creator "Organization: Muramasa" \
      --deps all \
      --output /src/sbom_out/muramasa.spdx.json

# Verify signature, SBOM referrer and SLSA attestation for both flavors.
verify ref="testing":
    IMAGE="{{registry}}/{{image_name}}" REPO_OWNER="{{repo_owner}}" \
      bash scripts/verify-supply-chain.sh --both "{{ref}}"

build: bst-build export

lint:
    {{podman}} run --rm --privileged "{{image_name}}:{{image_tag}}" bootc container lint

# Static checks that do not require the built image.
test: check-pins bst-lint check-workflows unit-tests check-local-sources
    PYTHONDONTWRITEBYTECODE=1 python3 tests/ujust_metadata_lint.py files/agent/ujust.just
    PYTHONDONTWRITEBYTECODE=1 python3 -m compileall -q scripts tests
    PYTHONDONTWRITEBYTECODE=1 python3 tests/test_release_workflows.py
    PYTHONDONTWRITEBYTECODE=1 python3 tests/test_update_pins.py
    bash tests/shell/run

# Full image content assertions (requires a built image).
test-image image="{{image_name}}:{{image_tag}}":
    python3 tests/test_image_contents.py "{{image}}"

# Optional ephemeral VM boot check; skips cleanly without bcvk/qemu.
boot-test:
    #!/usr/bin/env bash
    set -euo pipefail
    missing=()
    for tool in bcvk qemu-system-x86_64; do
      command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
    done
    if [ "${#missing[@]}" -gt 0 ]; then
      echo "SKIP boot-test: missing ${missing[*]}; install bcvk and qemu-system-x86_64 to run an ephemeral boot check" >&2
      exit 0
    fi

    image="{{image_name}}:{{image_tag}}"
    if ! {{podman}} image exists "$image"; then
      echo "ERROR: $image is not available locally; run 'just build' first" >&2
      exit 1
    fi

    vm="muramasa-boot-test-$$"
    timeout="${BOOT_TEST_TIMEOUT:-120}"
    cleanup() {
      echo "==> Removing ephemeral VM $vm"
      bcvk ephemeral rm -f "$vm" >/dev/null 2>&1 || true
    }
    trap cleanup EXIT

    echo "==> Booting $image in ephemeral VM $vm (timeout ${timeout}s)"
    bcvk ephemeral run -d --rm -K \
      --memory "${BOOT_TEST_RAM:-4096}" \
      --vcpus "${BOOT_TEST_CPUS:-2}" \
      --name "$vm" "$image"

    elapsed=0
    while [ "$elapsed" -lt "$timeout" ]; do
      if bcvk ephemeral ssh "$vm" -- true >/dev/null 2>&1; then
        break
      fi
      sleep 5
      elapsed=$((elapsed + 5))
    done
    if [ "$elapsed" -ge "$timeout" ]; then
      echo "ERROR: VM $vm did not become reachable within ${timeout}s" >&2
      exit 1
    fi

    failed=0
    for entry in "bootc status|bootc status" "kernel|uname -r"; do
      name="${entry%%|*}"
      read -r -a cmd <<<"${entry#*|}"
      if bcvk ephemeral ssh "$vm" -- "${cmd[@]}" >/dev/null 2>&1; then
        echo "PASS  $name"
      else
        echo "FAIL  $name" >&2
        failed=$((failed + 1))
      fi
    done
    if [ "$failed" -ne 0 ]; then
      echo "FAIL: $failed boot check(s) failed" >&2
      exit 1
    fi
    echo "PASS  ephemeral boot check"

image-diff old="{{registry}}/muramasa:testing" new="localhost/muramasa:latest" out="image-diff.md":
    ./scripts/image-diff.sh "{{old}}" "{{new}}" "{{out}}"

track:
    python3 scripts/update-pins.py

# Print a reviewable matrix of pin changes after `just track` (read-only).
track-matrix tracked="":
    #!/usr/bin/env bash
    set -euo pipefail
    if [ -n "{{tracked}}" ]; then
      python3 scripts/source-matrix.py --tracked "{{tracked}}"
    else
      python3 scripts/source-matrix.py
    fi

# Cut a stable release by promoting reviewed digests for both flavors.
release *ARGS:
    #!/usr/bin/env bash
    set -euo pipefail
    apply=false
    base_digest=""
    nvidia_digest=""
    valid_digest() {
      [[ "$1" =~ ^sha256:[0-9a-f]{64}$ ]]
    }
    for arg in {{ARGS}}; do
      case "$arg" in
        --apply) apply=true ;;
        base_digest=*) base_digest="${arg#base_digest=}" ;;
        nvidia_digest=*) nvidia_digest="${arg#nvidia_digest=}" ;;
        *) echo "usage: just release [--apply] [base_digest=sha256:...] [nvidia_digest=sha256:...]" >&2; exit 2 ;;
      esac
    done
    if ! valid_digest "$base_digest" && [[ -n "$base_digest" ]]; then
      echo "base_digest must be a full sha256 digest" >&2
      exit 2
    fi
    if ! valid_digest "$nvidia_digest" && [[ -n "$nvidia_digest" ]]; then
      echo "nvidia_digest must be a full sha256 digest" >&2
      exit 2
    fi
    if [ "$apply" = true ] && { [[ -z "$base_digest" ]] || [[ -z "$nvidia_digest" ]]; }; then
      echo "apply requires base_digest=sha256:... and nvidia_digest=sha256:..." >&2
      exit 2
    fi
    echo "repo:      HuntedRaven7/Muramasa"
    echo "workflow:  execute-release.yml @ testing"
    echo "mode:      $([ "$apply" = true ] && echo APPLY || echo 'preflight (dry run)')"
    args=(-f "dry_run=$([ "$apply" = true ] && echo false || echo true)")
    [[ -z "$base_digest" ]] || args+=(-f "base_digest=$base_digest")
    [[ -z "$nvidia_digest" ]] || args+=(-f "nvidia_digest=$nvidia_digest")
    gh workflow run execute-release.yml --ref testing "${args[@]}"
    echo "Dispatched. Watch with: gh run watch"

clean:
    rm -rf .build-out sbom_out
    {{podman}} rmi "{{image_name}}:{{image_tag}}" || true

# Run Umbriel smoke checks against an exported image.
e2e image="{{registry}}/muramasa:testing":
    IMAGE="{{image}}" PODMAN="{{podman}}" ./testsuite/smoke.sh

# Generate the development Secure Boot keypair (private key is gitignored).
keys:
    ./scripts/gen-dev-keys.sh

# Apply branch protection rules (needs ADMIN_TOKEN or GH_TOKEN with admin rights).
protect:
    ./scripts/apply-branch-protection.sh

# Check host prerequisites without building anything.
doctor:
    #!/usr/bin/env bash
    set -euo pipefail
    missing=0
    for tool in just podman python3 git gh oras skopeo; do
      if command -v "$tool" >/dev/null 2>&1; then
        echo "ok: $tool"
      else
        echo "missing: $tool" >&2
        missing=$((missing + 1))
      fi
    done
    [ "$missing" -eq 0 ]
