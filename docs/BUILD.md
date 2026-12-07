# Building

## Prerequisites

- `podman` (rootful storage recommended in CI; `PODMAN="sudo podman"` locally)
- `just`
- `python3` with `pyyaml` for pin checks and element lint
- `cosign`, `oras`, `skopeo` for publishing (CI installs these via
  `projectbluefin/actions/bootc-build/setup-runner`)

BuildStream itself runs in the pinned FSDK `bst2` image, so no host install is
needed. The image digest is set by `BST2_IMAGE` in the `Justfile`. The `bst`
recipe marks restored git source directories as safe, since a seeded cache can
contain files owned by another uid.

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

### Build parallelism

Both build invocations pass `--builders 8 --max-jobs 8`: BuildStream may run up
to eight elements concurrently and give each element eight job slots. The image
job also sets `BST_BUILD_THREADS: "4"`. Most heavy compiles already scale with
`%{max-jobs}` (the kernel sets `MAXJOBS: '%{max-jobs}'` and the Qt elements use
`cmake --build --parallel "%{max-jobs}"`), but the NVIDIA kernel-module build
runs `make -j${BST_BUILD_THREADS:-1}` and was single-threaded until this env var
was set. Setting it at the job level covers both flavors; the base flavor simply
has no element that reads it.

Hosted `ubuntu-26.04` runners expose 4 vCPU, so these values deliberately
oversubscribe CPU to keep more work in flight while elements wait on I/O. That
is a tradeoff, not a proven win: the speedup is unverified until one measured CI
run completes. The 270-minute soft budget, the timeout checkpoint, the cache
tags and every required check are unchanged. Only the `bst build` concurrency
flags and the job-level `BST_BUILD_THREADS` value were added.

## Updating sources

`just track` re-tracks every `.bst` element with a `track:` source across the
whole element tree — junctions and every subdirectory included — and prints the
changes to `include/versions.yml`. The recipe uses a recursive glob rather than
a hand-written path list, so newly added tracked elements are covered without
editing it. Review and commit the diff; the weekly `auto-pins` workflow uses the
same whole-tree coverage and opens a PR automatically. Never hand-edit a hash
without verifying its origin.

## Known prerequisites for a first green build

The element graph is structured after Dakota and Mjolnir. On a fresh checkout,
some FSDK component paths may need to be adjusted to the exact set exported by
the pinned FSDK revision. Run `just bst show oci/muramasa.bst` first: it
validates every dependency name before any source is downloaded.
