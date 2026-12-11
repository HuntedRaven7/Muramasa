#!/usr/bin/env python3
"""Cache hosts must be documented, and cache pushes must not use :latest.

Text-only check over project.conf, the workflows, bst-cache-oci.sh and
docs/CACHE.md. Hosts used for caches or the image registry come from the first
three; docs/CACHE.md is the single place they must be documented.
"""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE_DOC = "docs/CACHE.md"
HOST_RE = re.compile(
    r"(?:https?://|docker://)([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)"
    r"|(?<![A-Za-z0-9_.$])([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)(?=/|:\d)"
    r"|(?:podman|docker|oras)\s+login\s+([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)"
)
LATEST_RE = re.compile(r":latest\b", re.IGNORECASE)
PUSH_RE = re.compile(r"oras\s+push|cache-push|bst-cache-oci\.sh\s+push", re.IGNORECASE)


def hosts_in(text: str) -> set[str]:
    return {
        next(group for group in match.groups() if group).lower()
        for match in HOST_RE.finditer(text)
    }


def source_files(root: Path) -> tuple[str, ...]:
    workflows = root / ".github" / "workflows"
    names = sorted(
        (Path(".github") / "workflows" / p.name).as_posix()
        for p in workflows.glob("*.yml")
    ) if workflows.is_dir() else []
    return tuple(names + ["project.conf", "scripts/bst-cache-oci.sh", CACHE_DOC])


def lines(root: Path, name: str) -> list[str]:
    path = root / name
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def used_host_line(name: str, line: str) -> bool:
    stripped = line.strip()
    if name == "project.conf":
        return stripped.startswith(("url:", "- url:", "image-registry:"))
    return any(hint in line.lower() for hint in ("cache", "ghcr.io", "oras"))


def used_hosts(root: Path) -> set[str]:
    hosts: set[str] = set()
    for name in source_files(root):
        if name == CACHE_DOC:
            continue
        for line in lines(root, name):
            if used_host_line(name, line):
                hosts.update(hosts_in(line))
    return hosts


def documented_hosts(root: Path) -> set[str]:
    return hosts_in("\n".join(lines(root, CACHE_DOC)))


def undocumented_hosts(root: Path) -> list[str]:
    return sorted(used_hosts(root) - documented_hosts(root))


def latest_cache_pushes(root: Path) -> list[str]:
    hits: list[str] = []
    for name in source_files(root):
        if any(PUSH_RE.search(line) and LATEST_RE.search(line) for line in lines(root, name)):
            hits.append(name)
    return hits


def make_repo(
    root: Path,
    *,
    project: str,
    script: str,
    doc: str,
) -> None:
    for folder in (".github/workflows", "scripts", "docs"):
        (root / folder).mkdir(parents=True)
    (root / "project.conf").write_text(project, encoding="utf-8")
    (root / ".github/workflows/build.yml").write_text(
        "BST_CACHE_REF=ghcr.io/fixture/muramasa-cache\n", encoding="utf-8"
    )
    (root / "scripts/bst-cache-oci.sh").write_text(script, encoding="utf-8")
    (root / CACHE_DOC).write_text(doc, encoding="utf-8")


BASE_PROJECT = (
    "artifacts:\n  - url: https://cache.fixture.example:11001\n"
    "variables:\n  image-registry: ghcr.io/fixture\n"
)
BASE_SCRIPT = 'oras push "${BST_CACHE_REF}:${key}"\n'
BASE_DOC = "https://cache.fixture.example:11001 ghcr.io/fixture\n"


class CacheTrustTest(unittest.TestCase):
    def test_used_hosts_are_documented(self) -> None:
        self.assertEqual(undocumented_hosts(ROOT), [])

    def test_no_cache_push_uses_latest(self) -> None:
        self.assertEqual(latest_cache_pushes(ROOT), [])

    def test_detector_flags_undocumented_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(
                root,
                project=BASE_PROJECT.replace("cache.fixture.example", "undocumented.example.net"),
                script=BASE_SCRIPT,
                doc=BASE_DOC,
            )
            self.assertEqual(undocumented_hosts(root), ["undocumented.example.net"])

    def test_detector_flags_latest_cache_push(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(
                root,
                project=BASE_PROJECT,
                script='oras push "${BST_CACHE_REF}:latest"\n',
                doc=BASE_DOC,
            )
            self.assertEqual(latest_cache_pushes(root), ["scripts/bst-cache-oci.sh"])


if __name__ == "__main__":
    unittest.main()
