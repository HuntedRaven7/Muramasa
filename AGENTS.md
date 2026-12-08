# Muramasa — contributor guide

Muramasa is an FSDK-based bootc OCI image for Wayland-compositor desktops.
Umbriel is the compositor; Quickshell v0.3.2 is provided as a binary only. The
image owner supplies all shell configuration after installation — **never add
shell configuration files to this repository**.

## Ground rules

- Never add a Quickshell config, QML file, or shell autostart unit. Source build
  recipes named `elements/compositor/quickshell.bst` are the only exception.
- Every third-party artifact is pinned in `include/versions.yml`. Use
  `just track` to resolve the tracked git refs and rewrite their pins, review
  the diff, then open a PR. The weekly `auto-pins` workflow runs the same
  updater. No mutable refs in elements; see `docs/UPDATES.md`.
- **Every change that affects the image, CI, tests, or developer workflow must
  update the relevant documentation in the same PR.** No exceptions: if a
  component is added, removed, or reconfigured, update `docs/`, `README.md`,
  `AGENTS.md`, and `testsuite/README.md` as applicable. A PR that changes
  behaviour without changing docs is incomplete.
- Both GPU flavors are built from this one tree: `nvidia=false` (default) and
  `nvidia=true`. Never fork the element graph for a flavor.
- `testing` is the primary/default branch. `stable` is the promotion branch: a
  digest is promoted there, never rebuilt. Release and rollback promote the
  exact digests resolved from `:testing`; `promote_sha` is a diagnostic hint only
  and must never select an image.
- **Everything goes through a pull request.** Never push commits directly to
  `testing` or `stable`, and never force-push either branch. Open a PR from a
  topic branch, let CI pass, and squash-merge. Branch protection enforces this;
  see `docs/BRANCH_PROTECTION.md`. Approvals are currently optional so a solo
  maintainer is not blocked; add a second reviewer to require them.

## Layout

| Path | Purpose |
| --- | --- |
| `elements/` | BuildStream element graph (FSDK junction, base, compositor, tooling, gaming, OCI) |
| `files/` | Static configuration installed by `files/*.bst` elements |
| `include/` | Aliases, pins and flavor variables included by `project.conf` |
| `scripts/` | Cache transport, pin checks, workflow consistency, image diff helpers |
| `tests/` | Offline script unit tests and image content assertions |
| `testsuite/` | Shared E2E wrapper and Umbriel-specific smoke checks |
| `.agents/skills/` | Task-specific guidance for coding agents |
| `.github/workflows/` | Build, quality, cache cleanup, release automation |
| `.github/branch-protection/` | Branch protection API payloads for `testing` and `stable` |

## Build and test

```sh
just doctor            # host prerequisites (optional)
just validate          # structural lint, offline gates, pin check, BuildStream graph
just track-matrix      # read-only pin table after `just track`
just build             # build and export oci/muramasa.bst
just flavor-build nvidia
just lint              # bootc container lint
just unit-tests        # offline script unit tests (no image or network)
just check-workflows   # offline workflow and branch-protection consistency
just test              # host-side static checks, fixture shell tests and both offline gates
just test-image        # image content assertions
just boot-test         # optional ephemeral VM boot check (skips without bcvk/qemu)
just verify            # verify both flavors of a tag or digest (supply-chain proofs)
```

`tests/test_scripts.py` runs host scripts against injected fixtures in `/tmp` and
asserts their exit status and output. `scripts/check_workflows.py` checks that
required contexts match PR workflow jobs for both flavors, each flavor pushes to
its tag, release and rollback promote a resolved digest rather than a mutable
tag or `promote_sha`, and every workflow secret is documented. Both gates use
only the standard library and run before the multi-hour image builds in CI.

BuildStream runs inside the pinned FSDK `bst2` container. BST is not installed
on the host. Set `PODMAN=sudo podman` if your user needs elevated storage.

## Cache

The BuildStream cache is stored as an OCI artifact in
`ghcr.io/huntedraven7/muramasa-cache`. Upstream FSDK artifacts are pulled from
the GNOME (`gbm.gnome.org`) and Bluefin (`cache.projectbluefin.io`) caches
declared in `project.conf`. See `docs/CACHE.md`.

## Pull requests

All changes land via PR. Direct pushes to `testing` and `stable` are blocked by
branch protection, so work from a topic branch and open the PR against
`testing`. `stable` only changes through the release promotion workflow.

- Use Conventional Commits titles (`feat:`, `fix:`, `chore:`, `docs:`).
- Run `just validate` and `just test` before pushing.
- Required checks: `validate`, `image (base, false)`,
  `image (nvidia, true, -nvidia)`, `pre-commit`,
  `codeql`, `scorecard`.
- Squash merges only; linear history is required.
- Update `include/versions.yml` and `docs/` together when a pin changes.
- Do not commit generated artifacts (`.build-out/`, `sbom_out/`, raw images).

## Releases

`just release` dispatches `execute-release.yml` on `testing` in dry-run mode;
`just release --apply` promotes the reviewed digest to `:stable` and cuts a
GitHub Release. See `docs/RELEASING.md`. Rollbacks verify the signature, SBOM
referrer and SLSA attestation of both flavor digests before either tag moves;
the GitHub owner stays mixed-case for identity checks, while only registry
paths are lowercased. An SBOM over 16 MB skips the GitHub SBOM attestation but
is still attached and signed as an ORAS referrer.
