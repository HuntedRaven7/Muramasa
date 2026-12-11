#!/usr/bin/env python3
"""Summarize BuildStream element states for a pull-request comment."""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

CACHED_STATES = {"cached", "available"}
LIST_LIMIT = 25


def summarize(lines: Iterable[str]) -> str:
    counts: Counter[str] = Counter()
    unsatisfied: list[tuple[str, str]] = []
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split("::")
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            raise ValueError(f"line {number}: expected 'name::state'")
        name, state = parts[0].strip(), parts[1].strip()
        counts[state] += 1
        if state not in CACHED_STATES:
            unsatisfied.append((name, state))

    total = sum(counts.values())
    if total == 0:
        raise ValueError("no element states found")

    cached = sum(count for state, count in counts.items() if state in CACHED_STATES)
    summary = [
        "### Build estimate",
        "",
        "Nothing was built. States come from `bst show --deps all`.",
        "",
        "| State | Count |",
        "| --- | ---: |",
    ]
    summary += [f"| {state} | {count} |" for state, count in sorted(counts.items())]
    summary += ["", f"{cached} of {total} elements are cached."]
    if unsatisfied:
        summary += ["", f"Elements to build ({len(unsatisfied)}):", ""]
        for name, state in sorted(unsatisfied)[:LIST_LIMIT]:
            summary.append(f"- `{name}` ({state})")
        if len(unsatisfied) > LIST_LIMIT:
            summary.append(f"- ... and {len(unsatisfied) - LIST_LIMIT} more")
    else:
        summary += ["", "All elements are cached."]
    return "\n".join(summary)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show-file", help="bst show output with any number of fields")
    parser.add_argument("--artifact-show", help="bst artifact show output file")
    args = parser.parse_args(argv)
    try:
        text = Path(args.show_file).read_text(encoding="utf-8") if args.show_file else sys.stdin.read()
        lines = text.splitlines()
        if args.show_file:
            converted = []
            for line in lines:
                if "::" not in line:
                    continue
                parts = line.split("::")
                if not 2 <= len(parts) <= 4 or not parts[0].strip():
                    raise ValueError(f"invalid show row: {line}")
                state = parts[2] if len(parts) == 4 else parts[1]
                converted.append(f"{parts[0].strip()}::{state.strip()}")
            lines = converted
        summary = summarize(lines)
        if args.artifact_show:
            with tempfile.TemporaryDirectory(prefix="estimate-alignment-") as tmp:
                show_path = Path(tmp) / "show.txt"
                show_path.write_text(text, encoding="utf-8")
                result = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).with_name("alignment-check.py")),
                        "--show", str(show_path),
                        "--artifact", args.artifact_show,
                        "--root", str(Path.cwd()),
                        "--summary",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            if result.returncode:
                print(result.stderr.strip() or "alignment-check failed", file=sys.stderr)
                return result.returncode
            summary += "\n\n" + result.stdout.rstrip("\n")
    except (ValueError, OSError) as exc:
        print(f"estimate-build: {exc}", file=sys.stderr)
        return 2
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
