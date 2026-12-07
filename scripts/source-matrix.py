#!/usr/bin/env python3
"""Print a reviewable pin-change matrix for `just track`.

Compares the committed pins (HEAD) with the working-tree pins and prints a
Markdown table. This script only reads files: it never commits, pushes or opens
a pull request.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

PIN_SUFFIXES = ("-ref", "-sha256")

# Review notes travel with the pin they concern, following Dakota's tracking
# matrix convention. Unlisted pins get a generic note.
NOTES = {
    "fsdk-ref": "junction; validate the whole element graph",
    "bst-sbom-ref": "SBOM generator; check output schema",
    "buildstream-plugins-ref": "plugin API; rebuild both flavors",
    "umbriel-ref": "compositor; run the smoke suite",
    "quickshell-ref": "binary only; verify against vendor",
    "wlroots-ref": "compositor dependency; run the smoke suite",
    "selinux-ref": "policy change; check boot labels",
    "nvidia-ref": "proprietary driver; build both flavors",
    "steam-ref": "gaming stack; check the 32-bit slice",
}

DEFAULT_NOTE = "verify upstream ref before merging"


def load_pins(text, source):
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"{source}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("variables"), dict):
        raise ValueError(f"{source}: expected a mapping with a 'variables' key")
    variables = data["variables"]
    return {
        str(key): str(value)
        for key, value in variables.items()
        if str(key).endswith(PIN_SUFFIXES) and value is not None
    }


def read_base(root, base_path):
    if base_path is not None:
        return load_pins(base_path.read_text(), str(base_path))
    try:
        text = subprocess.check_output(
            ["git", "-C", str(root), "show", "HEAD:include/versions.yml"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(
            f"cannot read committed pins from {root}; use --base FILE"
        ) from exc
    return load_pins(text, "HEAD:include/versions.yml")


def elements_for(keys, root):
    found = {key: [] for key in keys}
    for element in sorted(root.glob("elements/**/*.bst")):
        text = element.read_text()
        for key in keys:
            if "%{" + key + "}" in text:
                found[key].append(element.relative_to(root).as_posix())
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="repository root (default: parent of scripts/)",
    )
    parser.add_argument(
        "--base",
        type=Path,
        help="committed versions.yml (default: HEAD in --root)",
    )
    parser.add_argument(
        "--tracked",
        type=Path,
        help="tracked versions.yml (default: working tree in --root)",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    tracked_path = args.tracked or root / "include" / "versions.yml"
    try:
        base = read_base(root, args.base)
        tracked = load_pins(tracked_path.read_text(), str(tracked_path))
    except (OSError, ValueError) as exc:
        print(f"source-matrix: {exc}", file=sys.stderr)
        return 2

    keys = set(base) | set(tracked)
    elements = elements_for(keys, root)
    rows = []
    for key in sorted(keys):
        old = base.get(key, "(absent)")
        new = tracked.get(key, "(absent)")
        changed = old != new
        where = ", ".join(elements[key]) or "(no element reference)"
        note = NOTES.get(key, DEFAULT_NOTE)
        rows.append((where, key, old, new, changed, note))
    rows.sort(key=lambda row: (row[0], row[1]))

    print("# Source tracking matrix\n")
    print(
        "Read-only comparison of `include/versions.yml` "
        "(committed pins -> tracked working tree). "
        "No commit, push or PR is made.\n"
    )
    print("| Element | Current pin | New upstream ref | Notes |")
    print("| --- | --- | --- | --- |")
    for where, key, old, new, changed, note in rows:
        prefix = "CHANGED: " if changed else ""
        print(
            f"| `{where}` (`{key}`) | `{old}` | `{new}` | {prefix}{note} |"
        )
    changed_count = sum(row[4] for row in rows)
    if changed_count == 0:
        print("\nNo pin changes.")
    else:
        print(f"\n{changed_count} pin change(s) to review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
