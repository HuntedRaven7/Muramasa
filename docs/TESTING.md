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

## Running and gating

```sh
just doctor                    # host prerequisites; fails if any are missing
just e2e                       # local Umbriel smoke against a local image
IMAGE=... ./testsuite/smoke.sh # point at a published image
```

`PODMAN` overrides the Podman command in the smoke, image-diff and image-content
checks (default `podman`, e.g. `PODMAN="sudo podman"`).

`testsuite.yml` runs after successful `build` runs on `testing`, and on manual
dispatch. It is a post-merge gate rather than a PR check: a PR build takes hours,
so waiting for its image inside a PR check is impractical. A protected branch
requires only the fast checks (`validate`, both image jobs, pre-commit, CodeQL
and Scorecard); the testsuite guards promotion instead.
