#!/usr/bin/env python3
"""Split an unsatisfied BuildStream graph into stable core and chunk slices.

Read rows from ``bst show --deps all --format '%{name}::%{state}::%{deps}'`` on
stdin. The output is a small JSON manifest that names one owner per element.
Recorded build times spread measured work across chunks; unrecorded elements
weigh one second.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterable

CHUNKS = tuple(f"chunk-{index}" for index in range(8))
CORE = "core"
SLICES = (CORE,) + CHUNKS
CACHED_STATES = {"cached", "available"}
ANSI = re.compile(r"\x1b\[[0-9;]*m")
TIME_FILE = Path(__file__).resolve().parents[1] / "data" / "build-times.json"
WORKFLOWS = (
    Path(__file__).resolve().parents[1] / ".github" / "workflows" / "build.yml",
    Path(__file__).resolve().parents[1] / ".github" / "workflows" / "build-chunk.yml",
)
TIMEOUT_MARGIN_MINUTES = 60


def parse_deps(raw: str) -> set[str]:
    raw = raw.strip()
    if not raw or raw == "[]":
        return set()
    if raw.startswith("["):
        try:
            deps = ast.literal_eval(raw)
        except (SyntaxError, ValueError) as exc:
            raise ValueError(f"invalid dependency list: {raw}") from exc
        if not isinstance(deps, (list, tuple)):
            raise ValueError(f"invalid dependency list: {raw}")
        return {str(dep) for dep in deps}
    return {dep for dep in re.split(r"[,\s]+", raw) if dep}


def parse_row(line: str) -> tuple[str, str, set[str]]:
    parts = ANSI.sub("", line).strip().split("::")
    if len(parts) != 3 or not parts[0]:
        raise ValueError(f"invalid show row: {line.strip()!r}")
    return parts[0], parts[1], parse_deps(parts[2])


def load_times(path: str) -> dict[str, float]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    seconds = data.get("seconds") if isinstance(data, dict) else None
    if not isinstance(seconds, dict) or any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0
        for value in seconds.values()
    ):
        raise ValueError(f"{path}: expected a 'seconds' map of non-negative numbers")
    return {str(name): float(value) for name, value in seconds.items()}


def build_plan(rows: Iterable[str], target: str, times: dict[str, float] | None = None) -> dict:
    raw: dict[str, set[str]] = {}
    rows_seen = 0
    for line in rows:
        if "::" not in line:
            # BuildStream progress lines share stdout with the formatted rows.
            continue
        name, state, deps = parse_row(line)
        rows_seen += 1
        if state in CACHED_STATES:
            continue
        if name in raw:
            raise ValueError(f"duplicate element: {name}")
        raw[name] = deps
    if not rows_seen:
        raise ValueError("no show rows found; check the bst --format output")

    names = sorted(raw)
    known = set(names)
    deps = {name: raw[name] & known for name in names}
    weights = times or {}

    def weight(name: str) -> float:
        return max(weights.get(name, 0.0), 1.0)

    loads = {slice_id: 0.0 for slice_id in CHUNKS}
    owners = {}
    for name in sorted(names, key=lambda name: (-weight(name), name)):
        slice_id = min(CHUNKS, key=lambda candidate: (loads[candidate], CHUNKS.index(candidate)))
        owners[name] = slice_id
        loads[slice_id] += weight(name)

    needed_by: dict[str, set[str]] = defaultdict(set)
    for name in names:
        for dep in deps[name]:
            needed_by[dep].add(owners[name])
            # Chunks run in parallel, so a dep owned by another chunk must be core.
            if owners[dep] != owners[name]:
                needed_by[dep].add(owners[dep])
    core = {dep for dep, users in needed_by.items() if len(users) > 1}

    # Core builds before chunks, so every dependency of a core element belongs
    # to core even when only one chunk would otherwise have owned it.
    pending = list(core)
    while pending:
        for dep in deps[pending.pop()]:
            if dep not in core:
                core.add(dep)
                pending.append(dep)

    slices = {slice_id: [] for slice_id in SLICES}
    for name in names:
        slices[CORE if name in core else owners[name]].append(name)
    return {"target": target, "slices": slices}


def check_timeouts(paths: Iterable[str]) -> None:
    for raw_path in paths:
        path = Path(raw_path)
        jobs: dict[str, list[str]] = {}
        current = None
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
            if match:
                current = match.group(1)
                jobs[current] = []
            elif current:
                jobs[current].append(line)
        for job, body in jobs.items():
            hard = next(
                (int(match.group(1)) for line in body
                 if (match := re.search(r"^\s+timeout-minutes:\s*(\d+)\s*$", line))),
                None,
            )
            softs = [int(match.group(1)) for line in body
                     if (match := re.search(r"\btimeout\b[^\n]*?\b(\d+)m\b", line))]
            if hard is None or not softs:
                continue
            soft = max(softs)
            if hard < soft + TIMEOUT_MARGIN_MINUTES:
                raise ValueError(
                    f"{path}:{job} hard timeout {hard}m is below soft {soft}m "
                    f"plus {TIMEOUT_MARGIN_MINUTES}m margin"
                )


def load_plan(path: str) -> dict:
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    slices = plan.get("slices")
    if not isinstance(slices, dict) or set(slices) != set(SLICES):
        raise ValueError(f"{path} does not contain all slice names")
    return plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    make = actions.add_parser("plan", help="read show output and write a manifest")
    make.add_argument("--target", default="oci/muramasa.bst")
    make.add_argument("--output", help="write the manifest here instead of stdout")
    make.add_argument("--times", default=str(TIME_FILE), help="recorded build times JSON")
    show_slices = actions.add_parser("slices", help="list stable slice names")
    show_slices.add_argument("plan")
    show_elements = actions.add_parser("elements", help="list the elements owned by a slice")
    show_elements.add_argument("plan")
    show_elements.add_argument("slice")
    check = actions.add_parser("check-timeouts", help="validate soft and hard job budgets")
    check.add_argument("workflows", nargs="*", default=[str(path) for path in WORKFLOWS])
    args = parser.parse_args(argv)

    try:
        if args.action == "plan":
            times = load_times(args.times)
            text = json.dumps(build_plan(sys.stdin, args.target, times), indent=2) + "\n"
            if args.output:
                Path(args.output).write_text(text, encoding="utf-8")
            else:
                sys.stdout.write(text)
        elif args.action == "check-timeouts":
            check_timeouts(args.workflows)
        else:
            plan = load_plan(args.plan)
            if args.action == "slices":
                print("\n".join(SLICES))
            else:
                if args.slice not in SLICES:
                    raise ValueError(f"unknown slice: {args.slice}")
                print("\n".join(plan["slices"][args.slice]))
    except (OSError, ValueError) as exc:
        print(f"chunk-plan: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
