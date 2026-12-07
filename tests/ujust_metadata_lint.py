#!/usr/bin/env python3
"""Lint ujust recipe metadata and route collisions.

Usage: python3 tests/ujust_metadata_lint.py [justfile]
With no argument, lints the shipped justfile at files/agent/ujust.just.
Every recipe needs a human-readable summary as the comment directly above it
(so `just --list` stays readable), plus `# ujust:args=` and `# ujust:group=`
lines in the same comment block. Recipe and alias names are routes and must
not collide.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RECIPE = re.compile(r"^([A-Za-z0-9_-]+)(?:\s+[A-Za-z0-9_-]+(?:=[^\s]+)?)?\s*:(?:\s|$)")
ALIAS = re.compile(r"^alias\s+([A-Za-z0-9_-]+)\s*:=\s*([A-Za-z0-9_-]+)\s*$")
SUMMARY = re.compile(r"^#\s+(?!ujust:)\S")
ARGS = re.compile(r"^#\s*ujust:args=\S+\s*$")
GROUP = re.compile(r"^#\s*ujust:group=[A-Za-z0-9_-]+\s*$")


def lint(path: Path) -> list[str]:
    errors: list[str] = []
    routes: dict[str, int] = {}
    comments: list[str] = []

    for number, line in enumerate(path.read_text().splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#") and not line[:1].isspace():
            comments.append(stripped)
            continue
        recipe = RECIPE.match(line)
        alias = ALIAS.match(line)
        if not recipe and not alias:
            if stripped:
                comments.clear()
            continue

        name = alias.group(1) if alias else recipe.group(1)
        if name in routes:
            first = routes[name]
            kind = "alias" if alias else "route"
            errors.append(
                f"{path}:{number}: {kind} collision: '{name}' already defined at line {first}"
            )
        else:
            routes[name] = number

        if not alias:
            if not comments:
                errors.append(f"{path}:{number}: recipe '{name}' lacks a summary comment")
            else:
                if not SUMMARY.match(comments[-1]):
                    errors.append(
                        f"{path}:{number}: recipe '{name}' needs a plain summary "
                        "comment directly above it"
                    )
                if not any(ARGS.match(c) for c in comments):
                    errors.append(f"{path}:{number}: recipe '{name}' lacks '# ujust:args='")
                if not any(GROUP.match(c) for c in comments):
                    errors.append(f"{path}:{number}: recipe '{name}' lacks '# ujust:group='")
        comments.clear()

    return errors


def main() -> int:
    default = Path(__file__).resolve().parent.parent / "files/agent/ujust.just"
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else default
    errors = lint(path)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(f"ujust metadata: {len(errors)} error(s) in {path}", file=sys.stderr)
        return 1
    print(f"ujust metadata: OK ({path})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
