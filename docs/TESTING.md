# Testing

Muramasa combines the shared Bluefin E2E suite with Umbriel-specific checks.

## Shared suite

`.github/workflows/testsuite.yml` calls the reusable
`projectbluefin/testsuite/.github/workflows/e2e.yml@v1` workflow with the
portable `common` suite. It boots the published `:testing` image in QEMU and
checks SSH health, portals, polkit, immutability and Flatpak support.

The upstream `smoke`/`developer`/`dx` suites are not enabled: they drive GNOME
Shell through dogtail/qecore, and Muramasa ships no GNOME Shell.

## Umbriel smoke checks

`testsuite/smoke.sh` runs inside the exported OCI image via `podman run` and
asserts:

- Umbriel binary, packaged config and Wayland session entry
- WC tooling (rofi, wl-clipboard, wtype, mako, swayosd, playerctl, grim, slurp,
  kitty, Nautilus, Voxtype)
- native Steam launcher and its 32-bit runtime slice
- firewalld, `ujust`, agent guidance
- UKI boot asset and recorded OGC kernel version
- no wallpaper manager and no shell configuration
- Ly service, Tokyo Night config, tty1 enablement and the Secure Boot certificate
- the wlroots portal backend
- a live Umbriel session: `testsuite/session.sh` starts the compositor with
  `WLR_BACKENDS=headless` and `WLR_RENDERER=pixman` in a private runtime
  directory, waits for a `wayland-*` socket, and checks that the running
  process has `XDG_SESSION_TYPE=wayland`

The session script is piped into the container over stdin, so no extra mount or
dependency is needed. On timeout it prints a `FAIL` line plus the compositor log
and exits nonzero, which fails the smoke job. `COMPOSITOR`, `SESSION_ENV` and
`WAIT_SECONDS` override its defaults so the same check can be exercised on the
host against another wlroots compositor.

The intent is also documented as behave scenarios in
`testsuite/features/umbriel-smoke.feature`. The live headless check lives in
`testsuite/session.sh` and is driven from `testsuite/smoke.sh`.

## Static ujust checks

`just test` (and the `validate` job in `build.yml`) runs
`tests/ujust_metadata_lint.py` against `files/agent/ujust.just`. It requires a
summary comment, `# ujust:args=` and `# ujust:group=` on every recipe, and
rejects duplicate recipe or alias routes. See `JUST.md` for the header format.

The hook runner and done helper are verified without an image: point `HOME` at
a temporary directory, place stub executables in
`~/.config/muramasa/hooks/<event>.d/`, and call
`files/agent/ujust-hook` / `files/agent/ujust-done` directly. This keeps the
checks offline and never writes to the real home. See `JUST.md` for the
owner-owned paths those helpers use.

## Fixture-based shell tests

`tests/shell/run` discovers and runs every executable `tests/shell/test-*`
file. Each test sources `base-test.sh`, which sets `ROOT` to the repository
root, gives the test a private fake `HOME` with an exit-time cleanup, and puts
`tests/shell/fixtures/bin` first on `PATH`. Stubs for `podman`, `oras`, `tar`
and a compositor stand in for the real tools; fixture session environments live
in `tests/shell/fixtures/`.

The tests exercise `scripts/image-diff.sh`, `scripts/bst-cache-oci.sh` and
`testsuite/session.sh` through their observable results: diff file contents,
cache restore and marker handling, and PASS/FAIL lines for good and bad inputs.
They need no built image, network or registry writes. `just test` runs them,
and the `validate` job in `.github/workflows/build.yml` runs the same command
as a separate "Shell fixture tests" step.
## Offline gates

Two fast checks run before the image build in the `validate` PR check, and in
both `just validate` and `just test`:

- `tests/test_scripts.py` (`just unit-tests`) drives `bst-lint.py`,
  `check-pins.py` and the cache helper through injected fixtures and stubbed
  registry calls. It asserts observable exit status and output; it needs no
  BuildStream, container, network or built image.
- `scripts/check_workflows.py` (`just check-workflows`) compares the required
  contexts in `.github/branch-protection/testing.json` with the jobs published by
  pull-request workflows, expanding both build matrix flavors. It also checks
  that each flavor pushes to its own tag, that release and rollback promote a
  resolved digest rather than a mutable `:testing` tag or `promote_sha`, and that
  every `secrets.<NAME>` used in a workflow is documented in `docs/`,
  `README.md` or `AGENTS.md`.

Both gates use only the Python standard library. They need `python3` and `git`;
`bst-lint.py` keeps its existing PyYAML prerequisite (`docs/BUILD.md`). To run
them without the BuildStream graph step:

```sh
just unit-tests
just check-workflows
just test
```

## Running and gating

```sh
just doctor                    # host prerequisites; fails if any are missing
just track-matrix              # read-only pin table after `just track`
just e2e                       # local Umbriel smoke against a local image
IMAGE=... ./testsuite/smoke.sh # point at a published image
just boot-test                 # optional ephemeral VM boot; skips without bcvk/qemu
```

`just boot-test` is not a required CI check; `bcvk` and `qemu-system-x86_64`
are host-only capabilities and the local boot path is unverified where those
tools are absent. `just test` also runs the fixture-based shell tests above.

`PODMAN` overrides the Podman command in the smoke, image-diff and image-content
checks (default `podman`, e.g. `PODMAN="sudo podman"`).

`testsuite.yml` runs after successful `build` runs on `testing`, and on manual
dispatch. It is a post-merge gate rather than a PR check: a PR build takes hours,
so waiting for its image inside a PR check is impractical. A protected branch
requires only the fast checks (`validate`, both image jobs, pre-commit, CodeQL
and Scorecard); the testsuite guards promotion instead.

## What CI proves

`just test` is the offline host path. It runs pin, lint, workflow, unit, ujust
metadata, Python syntax, release-workflow and fixture shell checks. None of
those steps needs a built image, network or registry write.

On a pull request, `.github/workflows/build.yml` builds both `base` and `nvidia`
flavors in a matrix. When a build exports an image, both flavors get
`bootc container lint` and `tests/test_image_contents.py`. The image job can
reach its 270-minute soft budget, publish only a partial cache and skip export
and content checks, so a green build does not always prove an image was tested.
`.github/workflows/quality.yml` adds pre-commit, CodeQL and Scorecard.

PR CI does not boot a VM, run an installer E2E test, sign or promote an image.
The `Push image` and `Sign and attest` steps skip on `pull_request`, and
`execute-release.yml` and `rollback-stable.yml` run only on `workflow_dispatch`.
`tests/test_release_workflows.py` and `scripts/check_workflows.py` check those
workflows offline; they do not execute a promotion or a signature.

`testsuite.yml` is a post-merge promotion gate, not a PR check. It calls the
pinned upstream `e2e.yml` with `suites: common` after a successful push build or
on manual dispatch. That suite boots the published `:testing` image in QEMU.
The upstream `installer` suite is not selected, and this repository owns no boot
or install E2E scenarios. `just boot-test` is an optional host-only check that
skips without `bcvk` and `qemu-system-x86_64`.

Cache writes are owned by the slice build jobs. Each slice publishes only its
own tag; every other job reads with `just cache-pull`. No reader writes a cache
archive.
