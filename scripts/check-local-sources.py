#!/usr/bin/env python3
"""Fail on stray files under BuildStream local source directories."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_DIRS = frozenset(("files", "patches", "include", "elements"))


def stray_files(root: Path) -> list[str]:
    # BuildStream hashes every file in a local source directory, including
    # untracked and ignored ones, so a stray file changes the element cache key.
    status = subprocess.run(
        ["git", "status", "--porcelain", "--ignored", "--untracked-files=all", "-z"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    fields = status.split("\0")
    stray = []
    index = 0
    while index < len(fields) and fields[index]:
        entry = fields[index]
        code, path = entry[:2], entry[3:]
        if code in ("??", "!!") and Path(path).parts[0] in LOCAL_DIRS:
            stray.append(path.rstrip("/"))
        index += 2 if code[0] in "RC" else 1
    return sorted(stray)


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    if os.environ.get("ALLOW_STRAY_LOCAL_SOURCES") == "1":
        print("local sources check skipped: ALLOW_STRAY_LOCAL_SOURCES=1")
        return 0

    stray = stray_files(root)
    if stray:
        for path in stray:
            print(f"FAIL: stray file in a local source: {path}", file=sys.stderr)
        print(
            "Fix: commit or delete these files, or set ALLOW_STRAY_LOCAL_SOURCES=1 "
            "to override the check.",
            file=sys.stderr,
        )
        return 1
    print("local sources OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
