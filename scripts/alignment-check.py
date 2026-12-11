#!/usr/bin/env python3
"""Report junction elements that no configured remote artifact cache has.

Read ``bst show --deps all --format '%{name}::%{kind}::%{state}::%{deps}'``
and ``bst artifact show --deps all`` output. The show format with two or three
fields is accepted too. Junction overrides and patch queues are read from the
``.bst`` files under the project root.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

ANSI = re.compile(r"\x1b\[[0-9;]*m")
ARTIFACT = re.compile(r"^(cached|failed|available|not cached)\s+(\S+)\s*$")
OVERRIDES = re.compile(r"^(\s*)overrides:\s*(?:#.*)?$")
OVERRIDE_ITEM = re.compile(r"^(\s+)([^\s:#]+):\s*(\S+)")
PATCH_QUEUE = re.compile(r"^\s*-\s*kind:\s*patch_queue\s*\n\s*path:\s*(\S+)", re.M)
CACHED_STATES = {"cached", "available"}
REASONS = ("local override", "patch", "local dependency", "other")
SUMMARY_LIMIT = 5


@dataclass
class Row:
    state: str
    deps: set[str] = field(default_factory=set)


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


def parse_show(lines: Iterable[str]) -> dict[str, Row]:
    rows: dict[str, Row] = {}
    current: str | None = None
    for number, raw in enumerate(lines, 1):
        line = ANSI.sub("", raw).strip()
        if not line:
            continue
        if line.startswith("- ") and current is not None:
            rows[current].deps.add(line[2:].strip())
            continue
        parts = line.split("::")
        if len(parts) == 2:
            name, state, deps_raw = parts[0], parts[1], ""
        elif len(parts) == 3:
            name, state, deps_raw = parts
        elif len(parts) == 4:
            name, _, state, deps_raw = parts
        else:
            raise ValueError(f"show line {number}: expected name[::kind]::state[::deps]")
        name, state = name.strip(), state.strip()
        if not name or not state:
            raise ValueError(f"show line {number}: expected name[::kind]::state[::deps]")
        rows[name] = Row(state, parse_deps(deps_raw))
        current = name
    if not rows:
        raise ValueError("no show rows found; check the bst --format output")
    return rows


def parse_artifact(lines: Iterable[str]) -> dict[str, str]:
    states: dict[str, str] = {}
    for raw in lines:
        # Progress lines share stdout with the report, so ignore other lines.
        match = ARTIFACT.match(ANSI.sub("", raw).strip())
        if match:
            states[match.group(2)] = match.group(1)
    if not states:
        raise ValueError("no artifact rows found; check the bst artifact show output")
    return states


def parse_overrides(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    indent: int | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if indent is None:
            match = OVERRIDES.match(line)
            if match:
                indent = len(match.group(1))
            continue
        match = OVERRIDE_ITEM.match(line)
        if not match or len(match.group(1)) <= indent:
            break
        result[match.group(2)] = match.group(3).strip("'\"")
    return result


def patch_tokens(filenames: set[str]) -> set[str]:
    tokens: set[str] = set()
    for filename in filenames:
        stem = re.sub(r"^\d+-", "", Path(filename).stem)
        tokens.update(word for word in re.split(r"[^a-z0-9]+", stem.lower()) if len(word) > 2)
    return tokens


def junction_meta(root: Path) -> tuple[dict[str, set[str]], dict[str, set[str]], set[str]]:
    overrides: dict[str, set[str]] = defaultdict(set)
    patches: dict[str, set[str]] = defaultdict(set)
    targets: set[str] = set()
    elements = root / "elements"
    if not elements.is_dir():
        return overrides, patches, targets
    for path in elements.rglob("*.bst"):
        junction = path.relative_to(elements).as_posix()
        text = path.read_text(encoding="utf-8")
        for source, target in parse_overrides(text).items():
            overrides[junction].add(source)
            targets.add(target)
        for match in PATCH_QUEUE.finditer(text):
            directory = root / match.group(1).strip("'\"")
            if directory.is_dir():
                patches[junction].update(p.name for p in directory.glob("*.patch"))
    return overrides, patches, targets


def has_local_dep(name: str, rows: dict[str, Row], artifact: dict[str, str]) -> bool:
    pending = list(rows[name].deps) if name in rows else []
    seen: set[str] = set()
    while pending:
        dep = pending.pop()
        if dep in seen:
            continue
        seen.add(dep)
        if ".bst:" not in dep:
            row = rows.get(dep)
            state = artifact.get(dep, row.state if row else "")
            if state not in CACHED_STATES:
                return True
        elif dep in rows:
            pending.extend(rows[dep].deps)
    return False


def analyze(
    rows: dict[str, Row], artifact: dict[str, str], root: Path
) -> list[tuple[str, str]]:
    overrides, patches, targets = junction_meta(root)
    findings: list[tuple[str, str]] = []
    for name, row in rows.items():
        if ".bst:" not in name:
            continue
        state = artifact.get(name)
        if state is None or state in CACHED_STATES:
            continue
        junction, _, relative = name.partition(".bst:")
        junction += ".bst"
        reason = "other"
        if relative in overrides.get(junction, set()) or name in targets:
            reason = "local override"
        elif patch_tokens(patches.get(junction, set())) & {
            word for word in re.split(r"[^a-z0-9]+", Path(relative).stem.lower()) if word
        }:
            reason = "patch"
        elif has_local_dep(name, rows, artifact):
            reason = "local dependency"
        findings.append((name, reason))
    return sorted(findings)


def summarize(findings: list[tuple[str, str]], limit: int | None = SUMMARY_LIMIT) -> str:
    lines = ["### Cache alignment", ""]
    if not findings:
        lines.append("All junction elements are available from a remote cache.")
        return "\n".join(lines)
    counts = Counter(reason for _, reason in findings)
    detail = ", ".join(f"{counts[reason]} {reason}" for reason in REASONS if counts[reason])
    lines.append(f"{len(findings)} junction elements are not in a remote cache: {detail}.")
    lines.append("")
    shown = findings if limit is None else findings[:limit]
    lines += [f"- `{name}` ({reason})" for name, reason in shown]
    if limit is not None and len(findings) > limit:
        lines.append(f"- ... and {len(findings) - limit} more")
    return "\n".join(lines)


def self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="alignment-check-") as tmp:
        root = Path(tmp)
        elements = root / "elements"
        elements.mkdir()
        (elements / "upstream.bst").write_text(
            "kind: junction\n"
            "config:\n"
            "  overrides:\n"
            "    components/overridden.bst: local/thing.bst\n"
            "sources:\n"
            "- kind: patch_queue\n"
            "  path: patches/upstream\n",
            encoding="utf-8",
        )
        patch_dir = root / "patches" / "upstream"
        patch_dir.mkdir(parents=True)
        (patch_dir / "0101-patched.patch").write_text("patch\n", encoding="utf-8")
        show = "\n".join(
            [
                "upstream.bst:components/cached.bst::manual::cached::[]",
                "upstream.bst:components/overridden.bst::manual::waiting::[]",
                "upstream.bst:components/patched.bst::manual::waiting::[]",
                "upstream.bst:components/dependent.bst::manual::waiting::- core/local.bst",
                "upstream.bst:components/other.bst::manual::waiting::[]",
                "core/local.bst::manual::waiting::[]",
            ]
        )
        artifact = "\n".join(
            [
                "     cached upstream.bst:components/cached.bst",
                "  not cached upstream.bst:components/overridden.bst",
                "  not cached upstream.bst:components/patched.bst",
                "  not cached upstream.bst:components/dependent.bst",
                "  not cached upstream.bst:components/other.bst",
                "  not cached core/local.bst",
            ]
        )
        findings = dict(
            analyze(parse_show(show.splitlines()), parse_artifact(artifact.splitlines()), root)
        )
        expected = {
            "upstream.bst:components/overridden.bst": "local override",
            "upstream.bst:components/patched.bst": "patch",
            "upstream.bst:components/dependent.bst": "local dependency",
            "upstream.bst:components/other.bst": "other",
        }
        assert "upstream.bst:components/cached.bst" not in findings, findings
        assert findings == expected, findings
    print("alignment-check: self-test OK")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", help="bst show output file (default: stdin)")
    parser.add_argument("--artifact", help="bst artifact show output file")
    parser.add_argument("--root", default=".", help="project root holding elements/ and patches/")
    parser.add_argument("--summary", action="store_true", help="emit a short Markdown summary")
    parser.add_argument("--self-test", action="store_true", help="run built-in fixtures and exit")
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            self_test()
            return 0
        if args.artifact is None:
            parser.error("--artifact is required unless --self-test is given")
        show_text = (
            Path(args.show).read_text(encoding="utf-8") if args.show else sys.stdin.read()
        )
        artifact_text = Path(args.artifact).read_text(encoding="utf-8")
        rows = parse_show(show_text.splitlines())
        artifact = parse_artifact(artifact_text.splitlines())
        findings = analyze(rows, artifact, Path(args.root))
        limit = SUMMARY_LIMIT if args.summary else None
        print(summarize(findings, limit))
    except (ValueError, OSError) as exc:
        print(f"alignment-check: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
