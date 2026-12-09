#!/usr/bin/env python3
"""Summarize BuildStream element states for a pull-request comment."""
from __future__ import annotations

import sys
from collections.abc import Iterable
from collections import Counter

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


def main() -> int:
    try:
        summary = summarize(sys.stdin)
    except ValueError as exc:
        print(f"estimate-build: {exc}", file=sys.stderr)
        return 2
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
