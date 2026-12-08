# Architecture

Muramasa is a BuildStream 2 project that exports a bootc OCI image. It follows
the Mjolnir pattern: build everything from a pinned freedesktop-sdk junction,
then compose the final rootfs with `build-oci` and rechunk it in CI.

## Build graph

```
freedesktop-sdk.bst (junction, x86-64-v3)
├── base/runtime.bst        systemd, dbus, CLI tools, firewalld
├── base/kernel-ogc.bst     OGC kernel + local config fragments
├── base/boot.bst           initramfs + systemd-boot + UKI
├── nvidia/                 NVIDIA driver stack, kargs, modprobe and device nodes
├── compositor/umbriel.bst    Umbriel, pinned source build
├── compositor/nlohmann-json.bst  Pinned JSON headers required by Umbriel
├── compositor/quickshell.bst  Quickshell v0.3.2 source build (binary only)
├── tooling/                WC tooling, brew, Docker, Voxtype, agent defaults
├── gaming/                 gamescope + native Steam + i686 compat stack
└── oci/rootfs.bst -> oci/muramasa.bst (bootc OCI layout)
```

`compositor/session.bst` is the dependency closure; CI builds
`oci/muramasa.bst` directly and BuildStream pulls everything else.

`tooling/tailscale.bst` is the one prebuilt network daemon: FSDK has no
Tailscale package, so the CLI and daemon come from per-architecture release
tarballs pinned by SHA-256 in `include/versions.yml`. Its unit is patched to the
image's `/usr/bin` layout and installed under `%{indep-libdir}/systemd`, with
`80-tailscale.preset` enabling `tailscaled.service`. The element sits in the
shared `base/runtime.bst` closure, so both GPU flavors get it. The upstream
Go binaries keep their DWARF: FSDK's `install-extra` stripper fails on them,
so this element skips it as the other prebuilt binary elements do.
`compositor/qt6-*.bst` install pinned Qt 6.11.3 prebuilt archives from Qt's
online repository instead of compiling Qt. Each archive is pinned by SHA-256 in
`include/versions.yml`, and Qt's ICU 73 libraries ship beside the modules.
`bsdtar` from FSDK's pinned libarchive unpacks the archives. The same elements
serve both GPU flavors.

## GPU flavors

Flavors are BuildStream options, not separate branches:

| Flavor | Option | Tags |
| --- | --- | --- |
| Default | `-o nvidia false` | `:testing`, `:stable` |
| NVIDIA | `-o nvidia true` | `:testing-nvidia`, `:stable-nvidia` |

Both share the OGC kernel. `base/nvidia.bst` enables `elements/nvidia/` when the
option is set: the driver userspace and open kernel modules are built from
NVIDIA's pinned `.run` payload against that tree, with kargs, modprobe glue and
device-node creation. `depmod` runs during OCI assembly. The CI build matrix
builds both flavors from the same commit.

## Kernel configuration

`base/kernel-ogc.bst` applies `ogc.config.set` and `ogc.config.unset` to the
OGC defconfig, then runs `make olddefconfig` and checks that SCHED_CLASS_EXT,
NTSYNC and CRYPTO_ZSTD survived. Options whose Kconfig dependencies are
missing are silently dropped by `olddefconfig`, so the fragment also enables
the dependencies: `CONFIG_BPF_JIT` and a non-NONE DWARF choice
(`CONFIG_DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT`) are required for
`CONFIG_SCHED_CLASS_EXT` via `CONFIG_DEBUG_INFO_BTF`. Disabling
`CONFIG_DEBUG_INFO` alone leaves BTF unset and fails the build.

The element also stages a build tree at `/usr/src/linux-$release` and points
`/usr/lib/modules/$release/build` at it for NVIDIA's out-of-tree modules.
`modules_install` leaves a `build` symlink into the build sandbox, so it is
removed first; the replacement tree keeps generated headers plus `arch/`,
`include/` and `scripts/`, which the kernel Makefile needs to build modules.
NVIDIA's build also needs `pahole.bst` staged because the kernel enables BTF.

## Boot model

- systemd-boot with a Unified Kernel Image at `/boot/EFI/Linux/muramasa.efi`
- The kernel command line is embedded in the UKI
- `containers.bootc=1` label on the OCI image
- `bootc container lint` gates every build

## GNOME Build Meta junction

The GNOME and Bluefin artifact caches are pull-only inputs in `project.conf`.
The FSDK junction mirrors Dakota's `x86_64_v3` boolean conditional and
component overrides, and a pinned `gnome-build-meta.bst` junction provides the
SDK elements those overrides reference. This makes artifact keys match the
published GNOME cache without installing GNOME Shell or GNOME OS in the image.
The junction carries only GNOME Build Meta's SDK elements, not a desktop
session.

## Runtime users and units

`files/runtime/etc/sysusers.d/muramasa.conf` creates the `muramasa` account,
its home directories and the `nintendo_switch` group; the account is a member
so the Switch udev rule grants access. Static systemd units and presets are
installed under `%{indep-libdir}/systemd`, which is where FSDK's systemd
artifact is composed from — not under the architecture-specific `%{libdir}`.
Bazaar's user unit is staged from `files/flatpak/bazaar.service`, and Ly's
`clap` dependency is vendored under `files/ly`.

## What is deliberately absent

- No Quickshell configuration, QML or autostart unit. Image owner supplies it.
- No wallpaper manager. The shell layer owns wallpapers.
- No preinstalled coding agent CLI. We ship guidance and automation only.
