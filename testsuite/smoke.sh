#!/usr/bin/env bash
# Runs read-only commands inside the image; no VM required. The shared
# projectbluefin/testsuite `common` suite covers SSH/portal/immutability E2E.
set -uo pipefail

IMAGE="${IMAGE:-localhost/muramasa:latest}"
PODMAN="${PODMAN:-podman}"
read -r -a podman_cmd <<< "$PODMAN"
failures=0

run() {
  "${podman_cmd[@]}" run --rm --entrypoint /bin/sh "$IMAGE" -c "$1" >/dev/null 2>&1
}

check() {
  local desc="$1" script="$2"
  if run "$script"; then
    printf 'PASS  %s\n' "$desc"
  else
    printf 'FAIL  %s\n' "$desc" >&2
    failures=$((failures + 1))
  fi
}

echo "== Muramasa image smoke: ${IMAGE}"

for bin in umbriel quickshell rofi wl-copy wtype mako swayosd playerctl \
           grim slurp kitty nautilus voxtype steam firewall-cmd tailscale \
           tailscaled ujust just; do
  check "binary ${bin}" "command -v ${bin} >/dev/null 2>&1"
done

check "Umbriel packaged config" 'test -f /usr/share/umbriel/config.toml'
check "Umbriel wayland session" 'test -f /usr/share/wayland-sessions/umbriel.desktop'
check "Tailscale daemon unit" 'test -f /usr/lib/systemd/system/tailscaled.service'
check "Tailscale preset enabled" 'grep -qx "enable tailscaled.service" /usr/lib/systemd/system-preset/80-tailscale.preset'
check "Ly display manager service" 'test -f /usr/lib/systemd/system/ly@.service'
check "Ly Tokyo Night config" 'test -f /etc/ly/config.lua && grep -q "0x001a1b26" /etc/ly/config.lua'
check "Ly enabled on tty1" 'test -L /etc/systemd/system/multi-user.target.wants/ly@tty1.service'
check "Secure Boot public cert" 'test -f /usr/share/muramasa/secure-boot/secure-boot.crt'
check "SELinux enforcing config" 'grep -q "^SELINUX=enforcing$" /etc/selinux/config'
check "SELinux targeted policy" 'test -d /etc/selinux/targeted && find /etc/selinux/targeted -name policy.* | grep -q .'
check "wlroots portal" 'test -x /usr/libexec/xdg-desktop-portal-wlr || command -v xdg-desktop-portal-wlr >/dev/null 2>&1'
check "Flatpark remote" 'test -f /usr/share/flatpak/remotes.d/flatpark.flatpakrepo && grep -q "Url=https://dl.flatpark.org/" /usr/share/flatpak/remotes.d/flatpark.flatpakrepo'
check "Flatpark filter" 'test -f /usr/share/flatpak/flatpark.filter'
check "Bazaar preinstall" 'test -f /usr/share/flatpak/preinstall.d/bazaar.preinstall'
check "Bazaar override" 'test -f /usr/share/ublue-os/flatpak-overrides/io.github.kolunmi.Bazaar'
check "Flatpak preinstall unit" 'test -f /usr/lib/systemd/system/flatpak-preinstall.service'
check "VS Code user override" 'test -f /etc/skel/.local/share/flatpak/overrides/com.visualstudio.code'
check "Chrome user override" 'test -f /etc/skel/.local/share/flatpak/overrides/com.google.Chrome'
check "Appstream refresh timer" 'test -f /usr/lib/systemd/system/flatpak-appstream-refresh.timer'
check "Brew preinstall service" 'test -f /usr/lib/systemd/user/brew-preinstall.service'
check "Brew CLI Brewfile" 'test -f /usr/share/muramasa/brew/preinstall.d/cli.Brewfile'
check "Hardware udev rules" 'test -d /usr/lib/udev/rules.d && find /usr/lib/udev/rules.d -name "*.rules" | grep -q .'
check "bootc sudoers" 'test -f /etc/sudoers.d/muramasa-bootc'
check "Bluetooth stack" 'command -v bluetoothctl >/dev/null 2>&1'
check "PipeWire daemon" 'command -v pipewire >/dev/null 2>&1 && command -v wireplumber >/dev/null 2>&1'
check "Core utilities" 'command -v ps >/dev/null 2>&1 && command -v ip >/dev/null 2>&1 && command -v rsync >/dev/null 2>&1'
check "XDG user dirs unit" 'test -f /usr/lib/systemd/user/xdg-user-dirs.service'
check "UKI present" 'test -f /boot/EFI/Linux/muramasa.efi'
check "OGC kernel version recorded" 'test -s /usr/share/muramasa/kernel-version'
check "Steam launcher payload" 'test -x /usr/lib/steam/steam.sh'
check "32-bit Steam runtime" 'test -d /usr/lib/i386-linux-gnu'
check "ujust recipes" 'test -f /usr/share/ujust/ujust.just'

session_script="$(dirname "$0")/session.sh"
if "${podman_cmd[@]}" run --rm -i --entrypoint /bin/bash "$IMAGE" -s <"$session_script"; then
  printf 'PASS  Umbriel session starts headlessly and publishes a Wayland socket\n'
else
  printf 'FAIL  Umbriel session starts headlessly and publishes a Wayland socket\n' >&2
  failures=$((failures + 1))
fi
check "agent guidance" 'test -f /usr/share/muramasa/agent/AGENTS.md'
check "firewalld enabled" 'test -f /usr/lib/systemd/system/firewalld.service'
check "muramasa identity" 'grep -qi muramasa /usr/lib/os-release'

# The shell layer owns wallpapers and shell config; neither belongs here.
for bin in swww swaybg hyprpaper nitrogen feh; do
  check "no wallpaper tool ${bin}" "! command -v ${bin} >/dev/null 2>&1"
done
for path in /etc/xdg/quickshell /usr/share/quickshell/shell.qml; do
  check "no shell config at ${path}" "test ! -e ${path}"
done

# Starting the compositor is the one check that needs a live process. The
# script is piped into the image so no extra file has to be mounted.
session_check="$(dirname "$0")/session.sh"
if "${podman_cmd[@]}" run --rm -i --entrypoint /bin/bash "$IMAGE" -s <"$session_check"; then
  printf 'PASS  Umbriel session starts headlessly and publishes a Wayland socket\n'
else
  printf 'FAIL  Umbriel session starts headlessly and publishes a Wayland socket\n' >&2
  failures=$((failures + 1))
fi

if [ "$failures" -ne 0 ]; then
  printf '%d smoke check(s) failed\n' "$failures" >&2
  exit 1
fi
echo "All Umbriel smoke checks passed"
