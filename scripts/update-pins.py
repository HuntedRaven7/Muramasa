#!/usr/bin/env python3
"""Resolve tracked git refs and rewrite include/versions.yml.

Each pin is a fixed commit, tag object, or described tag recorded in
include/versions.yml. Elements consume those values as %{variable}; this script
resolves the upstream track and writes the new value without touching source
definitions. Any resolution error or --check mismatch is a failure.
"""
from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = ROOT / "include" / "versions.yml"
TIMEOUT = 120

# key: (url, kind, track, mode)
#   kind:  tag or branch
#   mode:  describe -> "<tag>-0-g<sha>"; commit -> "<sha>";
#          tag-object -> annotated tag sha (not dereferenced)
SOURCES: dict[str, tuple[str, str, str, str]] = {
    "fsdk-ref": ("https://gitlab.com/freedesktop-sdk/freedesktop-sdk.git", "tag", "freedesktop-sdk-26.08*", "describe"),
    "bst-sbom-ref": ("https://gitlab.com/BuildStream/buildstream-sbom.git", "branch", "main", "commit"),
    "buildstream-plugins-ref": ("https://github.com/apache/buildstream-plugins.git", "tag", "*.*.*", "describe"),
    "quickshell-tag-ref": ("https://github.com/quickshell-mirror/quickshell.git", "tag", "v0.3.*", "tag-object"),
    "quickshell-ref": ("https://github.com/quickshell-mirror/quickshell.git", "tag", "v0.3.*", "commit"),
    "umbriel-ref": ("https://github.com/noctalia-dev/umbriel.git", "branch", "main", "commit"),
    "nlohmann-json-ref": ("https://github.com/nlohmann/json.git", "tag", "v3.11.*", "commit"),
    "ogc-kernel-ref": ("https://github.com/OpenGamingCollective/linux.git", "tag", "v7.3.*-ogc*", "describe"),
    "gamescope-ref": ("https://github.com/ValveSoftware/gamescope.git", "branch", "master", "commit"),
    "kitty-ref": ("https://github.com/kovidgoyal/kitty.git", "branch", "master", "commit"),
    "nautilus-ref": ("https://github.com/GNOME/nautilus.git", "branch", "main", "commit"),
    "rofi-ref": ("https://github.com/lbonn/rofi.git", "branch", "wayland", "commit"),
    "wl-clipboard-ref": ("https://github.com/bugaevc/wl-clipboard.git", "branch", "master", "commit"),
    "wtype-ref": ("https://github.com/atx/wtype.git", "branch", "master", "commit"),
    "mako-ref": ("https://github.com/emersion/mako.git", "branch", "master", "commit"),
    "swayosd-ref": ("https://github.com/ErikReider/SwayOSD.git", "branch", "main", "commit"),
    "playerctl-ref": ("https://github.com/altdesktop/playerctl.git", "branch", "master", "commit"),
    "grim-ref": ("https://github.com/emersion/grim.git", "branch", "master", "commit"),
    "slurp-ref": ("https://github.com/emersion/slurp.git", "branch", "master", "commit"),
    "xdg-desktop-portal-wlr-ref": ("https://github.com/emersion/xdg-desktop-portal-wlr.git", "branch", "master", "commit"),
    "qt6-base-ref": ("https://github.com/qt/qtbase.git", "tag", "v6.11.*", "commit"),
    "qt6-declarative-ref": ("https://github.com/qt/qtdeclarative.git", "tag", "v6.11.*", "commit"),
    "qt6-svg-ref": ("https://github.com/qt/qtsvg.git", "tag", "v6.11.*", "commit"),
    "qt6-wayland-ref": ("https://github.com/qt/qtwayland.git", "tag", "v6.11.*", "commit"),
    "ly-ref": ("https://github.com/fairyglade/ly.git", "branch", "master", "commit"),
    "firewalld-ref": ("https://github.com/firewalld/firewalld.git", "tag", "v2.5.*", "commit"),
    "zig-clap-ref": ("https://github.com/Hejsil/zig-clap.git", "branch", "master", "commit"),
    "gtk4-ref": ("https://github.com/GNOME/gtk.git", "tag", "4.20.*", "commit"),
    "libadwaita-ref": ("https://github.com/GNOME/libadwaita.git", "tag", "1.8.*", "commit"),
    "glycin-ref": ("https://github.com/GNOME/glycin.git", "tag", "2.1.*", "commit"),
    "gnome-autoar-ref": ("https://github.com/GNOME/gnome-autoar.git", "tag", "0.5.*", "commit"),
    "gnome-desktop-ref": ("https://github.com/GNOME/gnome-desktop.git", "branch", "master", "commit"),
    "libgxdp-ref": ("https://github.com/GNOME/libgxdp.git", "branch", "main", "commit"),
    "libportal-ref": ("https://github.com/flatpak/libportal.git", "branch", "main", "commit"),
    "tinysparql-ref": ("https://github.com/GNOME/tinysparql.git", "branch", "main", "commit"),
    "blueprint-compiler-ref": ("https://github.com/GNOME/blueprint-compiler.git", "branch", "main", "commit"),
    "wlroots-ref": ("https://gitlab.freedesktop.org/wlroots/wlroots.git", "tag", "0.20.*", "commit"),
    "brew-ref": ("https://github.com/ublue-os/brew.git", "branch", "main", "commit"),
    "refpolicy-ref": ("https://github.com/SELinuxProject/refpolicy.git", "branch", "main", "commit"),
    "selinux-tools-ref": ("https://github.com/SELinuxProject/selinux.git", "branch", "main", "commit"),
}


def sh(args: list[str]) -> str:
    result = subprocess.run(
        args,
        check=True,
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
    )
    return result.stdout


def version_key(tag: str) -> tuple[tuple[int, ...], bool, tuple[int, ...], str]:
    prerelease = re.search(r"(?:alpha|beta|dev|pre|rc)[0-9]*", tag, re.IGNORECASE)
    release_tag = tag[: prerelease.start()] if prerelease else tag
    release = tuple(int(part) for part in re.findall(r"[0-9]+", release_tag))
    numbers = tuple(int(part) for part in re.findall(r"[0-9]+", tag))
    return release, prerelease is None, numbers, tag


def resolve_ref(url: str, kind: str, track: str, mode: str) -> str:
    if kind == "branch":
        output = sh(["git", "ls-remote", "--refs", url, f"refs/heads/{track}"])
        refs = [line.split("\t", 1) for line in output.splitlines() if "\t" in line]
        if not refs:
            raise RuntimeError(f"no branch matching {track} in {url}")
        return refs[0][0]

    if kind != "tag":
        raise RuntimeError(f"unknown source kind {kind!r} in {url}")

    output = sh(["git", "ls-remote", "--tags", url])
    peeled: dict[str, str] = {}
    tags: list[str] = []
    for line in output.splitlines():
        sha, ref = line.split("\t", 1)
        if ref.endswith("^{}"):
            peeled[ref[:-3]] = sha
        elif ref.startswith("refs/tags/"):
            tags.append(ref[len("refs/tags/") :])

    matches = [t for t in tags if fnmatch.fnmatchcase(t, track) and "*" not in t]
    if not matches:
        raise RuntimeError(f"no tag matching {track} in {url}")
    tag = sorted(matches, key=version_key)[-1]
    ref = f"refs/tags/{tag}"
    if mode == "tag-object":
        for line in output.splitlines():
            sha, name = line.split("\t", 1)
            if name == ref:
                return sha
        raise RuntimeError(f"could not resolve tag object for {tag} in {url}")

    sha = peeled.get(ref)
    if sha is None:
        for line in output.splitlines():
            value, name = line.split("\t", 1)
            if name == ref:
                sha = value
                break
    if not sha:
        raise RuntimeError(f"could not resolve commit for tag {tag} in {url}")
    if mode == "describe":
        return f"{tag}-0-g{sha}"
    return sha


def pin_pattern(key: str) -> re.Pattern[str]:
    return re.compile(
        rf'^(?P<prefix>[ \t]*{re.escape(key)}:[ \t]*)"(?P<value>[^"]*)"',
        re.MULTILINE,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if any pin would change")
    args = parser.parse_args()

    text = VERSIONS.read_text(encoding="utf-8")
    changes: list[tuple[str, str, str]] = []
    errors: list[str] = []

    for key, (url, kind, track, mode) in SOURCES.items():
        match = pin_pattern(key).search(text)
        if not match:
            errors.append(f"{key}: missing from {VERSIONS}")
            continue
        current = match.group("value")
        try:
            expected = resolve_ref(url, kind, track, mode)
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            errors.append(f"{key}: {exc}")
            continue
        if current != expected:
            changes.append((key, current, expected))

    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        print(f"{len(errors)} source(s) could not be tracked; no pins were written", file=sys.stderr)
        return 1

    if not changes:
        print("all pins up to date")
        return 0

    for key, old, new in changes:
        print(f"{key}: {old} -> {new}")
    if args.check:
        print(f"{len(changes)} pin(s) are out of date", file=sys.stderr)
        return 1

    for key, old, new in changes:
        text = pin_pattern(key).sub(lambda m: f'{m.group("prefix")}"{new}"', text, count=1)
    VERSIONS.write_text(text, encoding="utf-8")
    print(f"updated {len(changes)} pin(s) in {VERSIONS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
