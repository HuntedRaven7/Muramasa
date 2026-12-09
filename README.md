# Muramasa

A Bootc Image Of Myth — an FSDK-based, Wayland-compositor desktop built around
[Umbriel](https://github.com/noctalia-dev/umbriel).

Muramasa takes the BuildStream approach of Bluefin Dakota and replaces the GNOME
desktop with a compositor-first stack. It is assembled from pinned source builds
with [freedesktop-sdk](https://freedesktop-sdk.freedesktop.org/), except for a
few deliberate prebuilt inputs: Voxtype's signed binary, Valve's pinned Steam
launcher `.deb`, the pinned Zig toolchain, Homebrew tarballs, and Tailscale's
pinned CLI/daemon tarballs. It reuses the
GNOME and Bluefin artifact caches because they are FSDK-based too.

> The shell layer is intentionally not configured in this repository.
> Quickshell v0.3.2 is built from the signed upstream tag and installed as a
> binary only; its configuration is supplied by the image owner after
> installation. There is deliberately no wallpaper manager in the base image.

## What ships

- **Compositor:** Umbriel, pinned to a reviewed upstream commit (no release yet)
- **Login:** Ly display manager with a Tokyo Night (night) themed login screen
- **Shell runtime:** Quickshell v0.3.2, built from the signed upstream tag as a
  binary with no shell configuration
- **WC tooling:** rofi, wl-clipboard, wtype, mako, swayosd, playerctl, grim +
  slurp, PipeWire/WirePlumber, portals, polkit, GNOME Keyring
- **Applications:** kitty, Nautilus, Voxtype (signed prebuilt AVX2/CPU binary)
- **System:** OGC kernel, systemd-boot + signed-ready UKI, firewalld, Tailscale
  CLI/daemon (pinned prebuilt tarballs), x86-64-v3 builds on x86_64
- **Container tooling:** Homebrew (Dakota-style) with Docker available through
  `ujust install-docker`; podman remains available for daemonless workflows
- **Application store:** Flatpark remote plus Bazaar preinstalled on first boot
- **Gaming:** gamescope and native Steam from Valve's pinned launcher `.deb`
  (with Dakota's full 32-bit compatibility stack), plus NVIDIA and non-NVIDIA
  image flavors from a single source tree
- **Agent-focused defaults:** `AGENTS.md`, task skills and `ujust` automation
- **PR-only workflow:** protected `testing` (primary) and `stable` (promotion)
  branches, required CI checks, squash merges and linear history
- **Docs are part of every change:** see [AGENTS.md](AGENTS.md) and the
  [documentation index](docs/README.md)
- **Approved vision:** [STRATEGY.md](STRATEGY.md) defines what this image accepts
  and resists

## Image streams

| Tag | Stream | What it is |
| --- | --- | --- |
| `:testing` | Dev | Daily builds from the `testing` branch |
| `:testing-nvidia` | Dev | Same stream with the NVIDIA flavor |
| `:stable` | Stable | Promoted from a tested `:testing` digest |
| `:stable-nvidia` | Stable | NVIDIA flavor of the stable stream |

Images are published to `ghcr.io/huntedraven7/muramasa`. The BuildStream cache
lives at `ghcr.io/huntedraven7/muramasa-cache`.

## Build locally

BuildStream runs inside a pinned FSDK `bst2` container through `just`; it is not
installed on the host.

```sh
just validate                 # structural lint + pins + element graph
just build                    # default flavor
just flavor-build nvidia      # NVIDIA flavor
just lint                     # bootc container lint
just test                     # offline host-side checks
just test-image               # image content assertions
```

See [docs/BUILD.md](docs/BUILD.md) for prerequisites and the full pipeline, and
[docs/TESTING.md#what-ci-proves](docs/TESTING.md#what-ci-proves) for what CI does
and does not prove.

## Repository layout

```
elements/     BuildStream elements
files/        Static configuration installed by file elements
include/      Source aliases, pins, flavor variables
scripts/      Cache transport and helper scripts
tests/        Image content assertions
.github/      CI workflows
docs/         Architecture, build, cache and release guides
```

## License

Apache-2.0. See [LICENSE](LICENSE).
