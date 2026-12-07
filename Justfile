# Muramasa build tasks. BuildStream runs inside the pinned FSDK bst2 container;
# BST is not installed on the host.

podman := env("PODMAN", "podman")
image_name := env("BUILD_IMAGE_NAME", "muramasa")
image_tag := env("BUILD_IMAGE_TAG", "latest")
bst2_image := env("BST2_IMAGE", "registry.gitlab.com/freedesktop-sdk/infrastructure/freedesktop-sdk-docker-images/bst2:64eb0b4930d57a92710822898fb73af6cc1ae35d")
registry := env("IMAGE_REGISTRY", "ghcr.io/huntedraven7")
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
      bash -c 'git config --global --add safe.directory "*" && bst --colors "$@"' -- --no-interactive {{ARGS}}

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
    just bst show --deps all --format '%{name}||%{state}' "{{target}}" \
      | python3 scripts/bst-local-cache.py states

cache-push:
    scripts/bst-cache-oci.sh push

# Structural element checks (no BuildStream or network needed).
bst-lint *ARGS:
    PYTHONDONTWRITEBYTECODE=1 python3 scripts/bst-lint.py {{ARGS}}

# Offline unit tests for host-side scripts; no image, network or BuildStream.
unit-tests:
    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_scripts.py' -v

# Offline consistency checks for workflows and branch protection.
check-workflows:
    PYTHONDONTWRITEBYTECODE=1 python3 scripts/check_workflows.py

# Validate the element graph without building.
validate: bst-lint check-workflows unit-tests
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

build: bst-build export

lint:
    {{podman}} run --rm --privileged "{{image_name}}:{{image_tag}}" bootc container lint

# Static checks that do not require the built image.
test: check-pins bst-lint check-workflows unit-tests
    PYTHONDONTWRITEBYTECODE=1 python3 -m compileall -q scripts tests
    PYTHONDONTWRITEBYTECODE=1 python3 tests/test_release_workflows.py

# Full image content assertions (requires a built image).
test-image image="{{image_name}}:{{image_tag}}":
    python3 tests/test_image_contents.py "{{image}}"

image-diff old="{{registry}}/muramasa:testing" new="localhost/muramasa:latest" out="image-diff.md":
    ./scripts/image-diff.sh "{{old}}" "{{new}}" "{{out}}"

# Re-track every mutable source. Review the resulting diff before merging.
track:
    #!/usr/bin/env bash
    set -euo pipefail
    shopt -s globstar nullglob
    echo "Re-tracking sources. Review include/versions.yml afterwards."
    for e in elements/**/*.bst; do
      echo "== $e"
      just bst -o arch x86_64 source track "$e" || true
    done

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
