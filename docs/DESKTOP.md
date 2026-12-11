# Desktop components

## Session

Umbriel is the only compositor in the default session. Its packaged
`/usr/share/umbriel/config.toml` provides image-level defaults; users override
it in `~/.config/umbriel/config.toml`. Umbriel installs a
`wayland-sessions/umbriel.desktop` entry for display managers. No shell
configuration is shipped by the image.

The display manager is [Ly](https://github.com/fairyglade/ly), enabled on
`tty1` as `ly@tty1.service`. Its login screen is themed with Tokyo Night
(night variant) from `/etc/ly/config.lua`; see `DESKTOP.md` below. No shell
configuration is shipped.

No wallpaper tool is present: `swww`, `swaybg`, `hyprpaper`, `nitrogen` and
`feh` are intentionally excluded. Wallpaper handling belongs to the shell
layer added by the image owner.

## Shell layer

Quickshell v0.3.2 is built from the signed upstream tag and installed as a
binary with its QML module paths. **No configuration is shipped.** After the
first boot, place your shell configuration in your own config directory and
start it from your Umbriel config if desired.

## Tooling

| Area | Components |
| --- | --- |
| Launcher | rofi |
| Clipboard | wl-clipboard |
| Typing | wtype |
| Notifications | mako |
| OSD | swayosd |
| Media keys | playerctl |
| Screenshots | grim + slurp |
| Audio | PipeWire + WirePlumber |
| Portals | xdg-desktop-portal + xdg-desktop-portal-wlr (pinned source build) |
| Credentials | polkit |
| Terminal | kitty |
| Files | Nautilus |
| Voice | Voxtype (signed AVX2 prebuilt) |

Voxtype's checksum guard matches the exact upstream asset name (`-avx2` on
x86-64, `-cpu` on aarch64); several similarly named binaries share the signed
manifest, so a prefix match can select the wrong checksum.

## Gaming

The OGC kernel is shared by both flavors. gamescope and native Steam are
installed in the image: `/usr/bin/steam` comes from Valve's pinned launcher
`.deb`, backed by the full 32-bit i686 compatibility slice ported from Dakota
(X11, GLVND/Mesa, Vulkan ICDs, GLib, GTK2). The Steam client self-updates into
the user's home directory on first launch. The `Steam (Gamescope)` desktop
entry runs Steam inside a nested gamescope session.

Native Steam is x86_64 only; aarch64 builds omit it because Valve does not
publish a native launcher for that architecture.

## Login theme

Ly is configured with Tokyo Night **night** palette: background `#1a1b26`,
foreground `#c0caf5`, accents `#7aa2f7` and `#f7768e`. Animations are disabled
for a calm, fast login. The theme applies to Ly only; application themes are
left to the user or a future image-level default.

## Portals and file manager

`xdg-desktop-portal-wlr` is built from pinned source alongside FSDK's
`xdg-desktop-portal`. Umbriel upstream also publishes a dedicated
`xdg-desktop-portal-umbriel`, which this image does not ship; screen sharing
that needs the Umbriel-specific portal must be supplied by the image owner.
GTK4 and libadwaita are also built from pinned sources for Nautilus.

## Audio and baseline utilities

The PipeWire **daemon** is installed alongside WirePlumber, so PulseAudio
clients and Voxtype have a running audio service rather than only client
libraries. `elements/tooling/core-utils.bst` guarantees the usual shell and
system tools (`ps`, `ip`, `ping`, `nano`, `vim`, `rsync`, `tar`, `grep`, `sed`,
`find`), plus fonts, icons, `libnotify`, `zenity` and `flatpak-xdg-utils`.

## Application store

The Flatpark remote is installed system-wide from the signed
`/usr/share/flatpak/remotes.d/flatpark.flatpakrepo`, with the shared
`flatpark.filter` copied into the Flatpak repo for sandboxed store frontends.
[Bazaar](https://gitlab.gnome.org/World/bazaar) is preinstalled on first boot
via `/usr/share/flatpak/preinstall.d/bazaar.preinstall`, and its
`host-etc` override is linked into `/var/lib/flatpak/overrides` by tmpfiles.
`ujust install-system-flatpaks` installs the same set through Homebrew for
users who want it immediately.

New accounts also get user-level Flatpak overrides for VS Code (Wayland socket
and Podman socket) and Chrome (local applications and icons directories).
A timer refreshes Flatpak appstream metadata shortly after boot so Bazaar has
a current catalog.

## Hardware enablement

Firewalld is built from pinned upstream source with the nftables backend and
enabled by preset. Bluetooth support (BlueZ) is installed from FSDK.

The hardware udev rules and the AMD legacy modprobe quirk from
`projectbluefin/common` are installed system-wide. The NVIDIA flavor also gets
the suspend quirk (`NVreg_UseKernelSuspendNotifiers` and a disk-backed VRAM
save path) with its tmpfiles directory. These are inert when the NVIDIA module
is absent.
Because FSDK 26.08 carries neither a compositor stack nor Qt6, Umbriel's
dependencies (`wlroots` 0.20, `nlohmann_json` 3.11.3 and the rest declared in
`elements/compositor/umbriel.bst`) are built from pinned release tags, while
Quickshell's Qt6 modules (qtbase, qtdeclarative, qtsvg and qtwayland) are
installed from pinned upstream prebuilt archives. The archives include Qt's
ICU 73 libraries; FSDK's pinned libarchive supplies `bsdtar` to unpack them.
QtWayland is included because Quickshell enables Wayland by default and, on
Qt 6.9+, requires the explicit `WaylandClientPrivate` component; `QuickPrivate`
comes from qtdeclarative. Umbriel's X11, GL and Pango pkg-config providers are
declared explicitly in its build dependencies, and its `wlroots` element adds
the libseat, libudev, Xwayland and EGL dependencies that Umbriel checks at
configure time. Ly vendors its pinned `zig-clap` dependency because the build
sandbox has no network. Nautilus carries a source-built dependency closure for
the GNOME libraries FSDK does not ship (glycin, gnome-autoar, gnome-desktop,
libgxdp, libportal, tinysparql and blueprint-compiler).
