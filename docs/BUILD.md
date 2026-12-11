# Building

## Prerequisites

- `podman` (rootful storage recommended in CI; `PODMAN="sudo podman"` locally)
- `just`
- `python3` with `pyyaml` for pin checks and element lint
- `cosign`, `oras`, `skopeo` for publishing (CI installs these via
  `projectbluefin/actions/bootc-build/setup-runner`)

BuildStream itself runs in the pinned FSDK `bst2` image, so no host install is
needed. The image digest is set by `BST2_IMAGE` in the `Justfile`. CI pins its
`bst2` image by digest in `.github/workflows/build.yml`
(`sha256:ca6001c4fb10ddab1a6d48d50f781e09bcf9525321338ab2935962dd4f5196cc`).
The `bst` recipe marks restored git source directories as safe, since a seeded
cache can contain files owned by another uid.

`elements/core/sandbox-tools.bst` stages FSDK's `components/stripper.bst` for
every `manual` element. Without it, FSDK's `strip-binaries` install command
calls `freedesktop-sdk-stripper`, which is not in the sandbox, and the build
fails with exit code 127. Elements that use a prebuilt SDK instead keep
`strip-binaries: ""` because the stripper does not apply to them.

## Local build

```sh
just validate
just build                    # rootfs -> OCI layout -> podman image
just lint
just test
just test-image
```

For the NVIDIA flavor use `just flavor-build nvidia`. Build outputs go to
`.build-out/` and are gitignored.

`just validate` runs `scripts/bst-lint.py` first. It parses every `.bst` file
and fails on invalid YAML, a missing `kind`, unresolved local source paths and
dangling element references. Junction-qualified dependencies are checked for a
local junction element; their targets live in another repository and are not
fetched by the lint. Scope the cross-reference hint to files you changed with:

```sh
python3 scripts/bst-lint.py --check-new elements/core/new-thing.bst
```

`just test` runs the same lint. Structural checks live only in `bst-lint.py`;
`check-pins.py` covers pins, release metadata, the Quickshell guard and stray
files in local-source directories.

To avoid a cold local build, seed the BuildStream cache from CI first:

```sh
just cache-list                    # published archives, sizes and digests
just bootstrap-cache               # verify, resume and extract the newest partial
just cache-status                  # how many elements of the final target are cached
```

`bootstrap-cache` uses an anonymous GHCR pull token, verifies the archive
SHA-256 against the registry manifest, resumes interrupted downloads and never
pushes. Set `BST_CACHE_DIR` to seed a non-default cache directory. Stray
untracked files inside `files/`, `include/`, `elements/` or `patches/` change
BuildStream local-source keys, so `just test` fails on them; set
`ALLOW_STRAY_LOCAL_SOURCES=1` only when you know what you are doing.

## CI pipeline

CI jobs run on `ubuntu-26.04` hosted runners.

`.github/workflows/build.yml` runs on pushes and PRs to `testing`:

1. `validate` — structural element lint (changed-file cross-reference hints on
   PRs), pin checks and the BuildStream graph
2. For each flavor (`base`, `nvidia`):
   - restore the GHCR cache (`just cache-pull`)
   - append a cached-vs-needed build estimate to the job summary
     (`bst-local-cache.py states --summary`)
   - build and export the image
   - content assertions and `bootc container lint`
   - Trivy scan (`projectbluefin/actions/bootc-build/scan-image`)
   - rechunk with `chunka`
   - push `:testing` / `:testing-nvidia` and capture the digest
   - keyless cosign signing with SBOM + SLSA provenance
   - prune old GHCR tags
   - save the cache (`just cache-push`)

PRs run everything up to and including the scan, but do not push or sign.

### PR build estimate

On pull requests, `validate` runs `bst show --deps all --format '%{name}::%{kind}::%{state}::%{deps}'` for `oci/muramasa.bst`. It also runs `bst artifact show --deps all` for the same target. Both outputs are passed to `scripts/estimate-build.py --show-file ... --artifact-show ...`. The script counts element states, lists elements that are not `cached` or `available`, and appends a cache alignment summary. `gh pr comment` posts the Markdown summary on the PR. The step uses `continue-on-error`, so an estimate failure does not block the job or add a required check.

The estimate builds nothing. It reads the state BuildStream reports after cache restore. It does not build elements, fetch sources, or predict build time.

#### Cache alignment

`scripts/alignment-check.py` lists junction elements whose `bst artifact show` state is `not cached` or `failed`. Elements marked `cached` or `available` are absent. The analyzer reads junction overrides and patch queues from the local `.bst` files and gives each finding one cause:

- `local override`: the element path is a key in its junction's `config.overrides`, or the element name is an override target.
- `patch`: a patch file in one of the junction's `patch_queue` directories names the element.
- `local dependency`: the element reaches a local element that is not cached.
- `other`: none of the above.

Run the analyzer on its own with `--show FILE --artifact FILE --root DIR`. Use `--summary` for the short PR form and `--self-test` for offline parsing checks.

The estimate has these limits:

- It covers the default flavor. The `image` job summaries carry separate estimates for both flavors.
- The comment lists at most 25 unsatisfied elements and at most five alignment findings. It gives the count of any remainder.
- Only elements present in the `bst artifact show` output are classified. Empty artifact output is an error, not a clean result.
- Patch attribution matches words in patch filenames. A renamed patch may be reported as `other`.
- Fork PRs get a read-only `GITHUB_TOKEN`, so the comment cannot be posted there.

## Updating sources

`just track` runs `scripts/update-pins.py`, which resolves the tracked git refs
and rewrites their values in `include/versions.yml`. Use
`python3 scripts/update-pins.py --check` to see whether pins are stale without
writing them. The script fails if a ref cannot be resolved, so a broken update
cannot pass silently. The weekly `auto-pins` workflow runs the same updater and
opens a PR when the pins change. Review and commit the diff; never hand-edit a
hash without verifying its origin. HTTP-delivered checksums are updated by
hand. See `docs/UPDATES.md` for the full mechanism.

For a reviewable summary, run `just track-matrix` after `just track`. It prints
a Markdown table with the element (and pin key), the committed pin, the tracked
value from the working tree, and a review note; changed rows are prefixed with
`CHANGED:`. The underlying `scripts/source-matrix.py` only reads files — it
never commits, pushes or opens a PR. Use `--tracked FILE` on the script, or
`just track-matrix FILE`, to compare against pins tracked in another copy.
`--root ROOT` and `--base FILE` select a different checkout or committed
baseline; a real `HEAD` (or `--base`) is required, so an inconclusive input is
an error rather than a false "no changes".

## Optional boot check

`just boot-test` boots the locally built `muramasa:latest` image in an ephemeral
VM, waits for SSH, and checks `bootc status` and the kernel. It needs `bcvk` and
`qemu-system-x86_64` on the host and a local image from `just build`; no GHCR
write is involved. If either tool is missing it prints `SKIP boot-test: ...`
and exits 0. The recipe is a local convenience and is deliberately **not** a
required CI check. `BOOT_TEST_TIMEOUT` (default 120s), `BOOT_TEST_RAM` and
`BOOT_TEST_CPUS` tune the run; the VM is removed on exit. The boot path could
not be exercised in an environment without bcvk/qemu; verify it locally before
relying on it.

## Known prerequisites for a first green build

The element graph is structured after Dakota and Mjolnir. On a fresh checkout,
some FSDK component paths may need to be adjusted to the exact set exported by
the pinned FSDK revision. Run `just bst show oci/muramasa.bst` first: it
validates every dependency name before any source is downloaded.
