# Architecture

Muramasa is a BuildStream 2 project that exports a bootc OCI image. It follows
the Mjolnir pattern: build everything from a pinned freedesktop-sdk junction,
then compose the final rootfs with `build-oci` and rechunk it in CI.

## Build graph

```
dakota.bst (junction, green Dakota commit)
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

Cold slice builds start with an empty artifact cache. Every source build must
declare its full dev dependency closure, because a cached element can hide a
missing dependency until a cold build fails. The pinned GTK4, glycin and
gamescope elements list those dependencies explicitly. gamescope's Meson wraps
need subprojects. Their libliftoff, glm, stb and vkroots refs are pinned in
`include/versions.yml`.

`tooling/tailscale.bst` is the one prebuilt network daemon: FSDK has no
Tailscale package, so the CLI and daemon come from per-architecture release
tarballs pinned by SHA-256 in `include/versions.yml`. Its unit is patched to the
image's `/usr/bin` layout and installed under `%{indep-libdir}/systemd`, with
`80-tailscale.preset` enabling `tailscaled.service`. The element sits in the
shared `base/runtime.bst` closure, so both GPU flavors get it. The upstream
Go binaries keep their DWARF, so this element sets `strip-binaries: ""` like
the other prebuilt binary elements; FSDK's stripper cannot split their DWARF.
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

## Dakota junction and cache alignment

`elements/dakota.bst` pins Dakota commit
`96f2055dbfc6a1081aa35789291348755b2b84ce`, the newest `build.yml` push on
`testing` with a successful run. `include/versions.yml` holds the commit and
its SHA-256; `elements/dakota.bst` builds the tarball URL from them.
Move both pins together when updating the junction.
Dakota's elements keep the keys from that build and download from
`cache.projectbluefin.io` and `gbm.gnome.org`. Elements added in Muramasa build
locally.

The junction passes only `arch` and the same `x86_64_v3` conditional our other
junctions use. It has no overrides. `gaming` stays false, so Dakota's kernel
and gaming stacks stay out of the image. `secure_boot_signing` stays out so
the final signing step cannot re-key cached Dakota elements.

`gnome-build-meta.bst` sets `recc: passthrough`, as Dakota does. Our patch
queue keeps `0003-initramfs-boot-modules.patch` and
`0005-systemd-set-time-epoch.patch`. `0005` changes
`core-deps/systemd-base.bst`, so systemd and its dependents cannot come from
the GNOME cache. That cost is deliberate. Without the patch, systemd resets
the boot clock to 2011 once the pinned source date is more than 15 years old.
`0004-recc-bounded-parallelism.patch` is obsolete with `recc: passthrough`
and must be removed from the patch queue. Our `0003` lacks Dakota's Fusion
MPT modules, so the initramfs element also re-keys. Dakota's
`0006-drop-sushi.patch` is not applicable because Muramasa does not install
GNOME Shell.

### Mappings into `dakota.bst`

No GNOME nested junction is mapped to Dakota today. Both plugin junctions were
tried with matching pins, but BuildStream then loaded
`buildstream-plugins-community` in multiple contexts and rejected the graph.
Allowing that needs a `junctions.duplicates` declaration covering every
instance; the cache saving is not worth that coupling yet. The plugin junctions
stay overridden to our local copies, as they were before the Dakota mapping.

### Refusals

- `freedesktop-sdk.bst`: ours pins `freedesktop-sdk-26.08.4` and overrides
  components to GNOME SDK elements. Dakota pins `freedesktop-sdk-26.08.6` and
  overrides a different set, including the kernel and libical. Replacing ours
  with Dakota's would re-key the whole graph.
- `gnome-build-meta.bst`: ours is `51.1-36-g8a89846df11e86cee57c728a86a247e61d604b84`;
  Dakota's is `51.2-0-gfae3e8fcaa139b3aeea77a3a60a3d82258af041c`. Different
  source keys, so no swap.
- `gaming/steam-libs-i686-compose.bst`: the file matches Dakota, but only the
  local `gaming/steam-libs-i686.bst` depends on it. A junction override cannot
  redirect a local element.
- `gaming/gtk2-i686.bst` and `gaming/steam-libs-i686-compat.bst`: the pinned
  payloads match, but our install commands add `set -eu`, which changes the
  cache key.
- `gaming/steam-libs-i686.bst`: Dakota adds `runtime-depends` and an overlap
  whitelist.
- `gaming/gamescope.bst`: Dakota uses the OpenGamingCollective fork and a
  different ref; ours builds Valve's pinned source.
- `core/sandbox-tools.bst`: Dakota stages bash and gcc-libs; ours stages the
  stripper toolchain.
- Basename matches such as `tailscale.bst`, `brew.bst`, `zig.bst`,
  `os-release.bst` and `nvidia-drivers.bst` carry different sources or service
  assumptions. None is aliased.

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
