#!/usr/bin/env python3
"""Structural checks for BuildStream element files.

No BuildStream, container or network is needed. Every YAML file under the
elements root is checked for a valid mapping, a ``kind``, resolvable local
source paths and resolvable dependency references. Junction-qualified
dependencies are checked for a local junction element; their targets live in
another repository and cannot be verified offline.

``--check-new`` keeps the whole-tree checks and additionally reports
junction-qualified dependencies that are only referenced by the changed
files. This is the cross-reference hint from upstream's lint idea, not a
replacement for pin checks or ``bst show``.

Usage:
    bst-lint.py [--root DIR] [--check-new FILE ...]
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterator

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Core BuildStream kinds plus the source/plugin kinds used by this tree.
# Anything else is a warning: plugins can come from junctions.
KNOWN_KINDS = {
    "autotools", "cmake", "compose", "docker", "filter", "git_repo",
    "junction", "local", "make", "manual", "meson", "patch_queue",
    "remote", "script", "stack", "tar",
}

ERRORS = 0


def error(message: str) -> None:
    global ERRORS
    ERRORS += 1
    print(f"ERROR: {message}", file=sys.stderr)


def warn(message: str) -> None:
    print(f"WARNING: {message}", file=sys.stderr)


def display(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base.resolve()))
    except ValueError:
        return str(path)


def load(path: Path, base: Path) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        error(f"{display(path, base)}: invalid YAML: {exc}")
        return None
    if not isinstance(data, dict):
        error(f"{display(path, base)}: top level must be a YAML mapping")
        return None
    return data


def dependencies(data: dict[str, Any]) -> Iterator[str]:
    for key in ("depends", "build-depends"):
        entries = data.get(key) or []
        if not isinstance(entries, list):
            error(f"{key}: expected a list")
            continue
        for entry in entries:
            if isinstance(entry, str):
                yield entry
            elif isinstance(entry, dict) and isinstance(entry.get("filename"), str):
                yield entry["filename"]
            else:
                error(f"{key}: expected an element name or a filename mapping, got {entry!r}")


def check_sources(data: dict[str, Any], path: Path, base: Path) -> None:
    sources = data.get("sources") or []
    if not isinstance(sources, list):
        error(f"{display(path, base)}: sources: expected a list")
        return
    for source in sources:
        if not isinstance(source, dict):
            continue
        kind = source.get("kind")
        if isinstance(kind, str) and kind not in KNOWN_KINDS:
            warn(f"{display(path, base)}: unknown source kind {kind!r}")
        value = source.get("path")
        if value is None:
            continue
        if not isinstance(value, str):
            error(f"{display(path, base)}: source path is not a string: {value!r}")
            continue
        if "%{" in value:
            # Substituted at build time; cannot be resolved statically.
            continue
        target = (base / value).resolve()
        if not target.exists():
            error(f"{display(path, base)}: missing local source path {value}")


def check_dependencies(
    data: dict[str, Any], path: Path, root: Path, base: Path
) -> list[str]:
    external: list[str] = []
    for name in dependencies(data):
        if ":" in name:
            junction, target = name.split(":", 1)
            junction_path = (root / junction).resolve()
            if not junction_path.is_relative_to(root.resolve()):
                error(f"{display(path, base)}: junction path escapes the elements root: {junction}")
            elif not junction_path.is_file():
                error(f"{display(path, base)}: missing junction element {junction}")
            elif not target.endswith(".bst") or target.startswith("/") or ".." in target.split("/"):
                error(f"{display(path, base)}: invalid junction target {name}")
            else:
                external.append(name)
            continue
        if not name.endswith(".bst"):
            error(f"{display(path, base)}: invalid element reference {name!r}")
            continue
        element = (root / name).resolve()
        if not element.is_relative_to(root.resolve()):
            error(f"{display(path, base)}: element reference escapes the elements root: {name}")
        elif not element.is_file():
            error(f"{display(path, base)}: missing element reference {name}")
    return external


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", default=str(PROJECT_ROOT / "elements"),
        help="elements root (default: <repo>/elements)",
    )
    parser.add_argument(
        "--check-new", nargs="*", default=[], metavar="FILE",
        help="changed .bst files to report unconfirmed external dependencies for",
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    base = root.parent
    if not root.is_dir():
        error(f"elements root not found: {root}")
        return 1

    changed = set()
    for name in args.check_new:
        path = Path(name)
        if not path.is_absolute():
            path = base / path
        path = path.resolve()
        if not path.is_file():
            error(f"changed file not found: {name}")
            continue
        changed.add(path)

    external_refs: dict[str, set[Path]] = defaultdict(set)
    parsed: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(root.rglob("*.bst")):
        data = load(path, base)
        if data is None:
            continue
        parsed.append((path, data))
        kind = data.get("kind")
        if not isinstance(kind, str) or not kind.strip():
            error(f"{display(path, base)}: missing kind")
        elif kind not in KNOWN_KINDS:
            warn(f"{display(path, base)}: unknown element kind {kind!r}")
        check_sources(data, path, base)
        for name in check_dependencies(data, path, root, base):
            external_refs[name].add(path)

    for path, data in parsed:
        if path not in changed:
            continue
        for name in dependencies(data):
            if ":" not in name:
                continue
            if external_refs[name] <= changed:
                warn(
                    f"{display(path, base)}: unconfirmed external dependency "
                    f"{name} (only referenced by changed files)"
                )

    if ERRORS:
        print(f"bst-lint: {ERRORS} error(s)", file=sys.stderr)
        return 1
    print(f"bst-lint: {len(parsed)} element(s) OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
