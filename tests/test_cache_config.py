#!/usr/bin/env python3
"""Documented caches must be declared for CI, with no junction cache-server patch."""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CONFIG = "buildstream-ci.conf"
CACHE_DOC = "docs/CACHE.md"
URL_RE = re.compile(r"^\s*- url:\s*(\S+)")
HOST_RE = re.compile(r"(?:https?://)?([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
OCI_RE = re.compile(r"\bghcr\.io\b")


def host(value: str) -> str:
    parsed = urlsplit(value if "://" in value else "//" + value)
    return (parsed.hostname or value.split("/")[0]).lower()


def documented_hosts(text: str) -> set[str]:
    hosts: set[str] = set()
    for line in text.splitlines():
        if line.startswith("|"):
            hosts.update(host(match.group(1)) for match in HOST_RE.finditer(line))
    return hosts


def section(text: str, name: str) -> list[str]:
    lines: list[str] = []
    collecting = False
    for line in text.splitlines():
        if line and not line[0].isspace():
            collecting = line.strip() == f"{name}:"
        elif collecting:
            lines.append(line)
    return lines


def server_blocks(text: str, name: str) -> list[list[str]]:
    blocks: list[list[str]] = []
    for line in section(text, name):
        if URL_RE.match(line):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
    return blocks


def declared_hosts(text: str) -> set[str]:
    hosts: set[str] = {
        host(match.group(1))
        for name in ("artifacts", "source-caches")
        for match in (URL_RE.match(line) for line in section(text, name))
        if match
    }
    # GHCR is an OCI transport implemented by scripts/bst-cache-oci.sh, not a
    # BuildStream cache server.
    script = (ROOT / "scripts/bst-cache-oci.sh").read_text(encoding="utf-8")
    if OCI_RE.search(script):
        hosts.add("ghcr.io")
    return hosts


def project_conf_cache_patches(root: Path) -> list[str]:
    found: list[str] = []
    for patch in sorted((root / "patches").glob("*/*")):
        lines = patch.read_text(encoding="utf-8").splitlines()
        targets = [
            match.group(1)
            for line in lines
            if (match := re.match(r"diff --git a/(\S+) b/\S+", line))
        ]
        adds_server = any(
            re.match(r"^\+\s*-?\s*url:\s*https?://", line) for line in lines
        )
        if adds_server and any("project.conf" in path for path in targets):
            found.append(patch.relative_to(root).as_posix())
    return found


class CacheConfigTest(unittest.TestCase):
    def test_documented_caches_are_declared(self) -> None:
        doc = (ROOT / CACHE_DOC).read_text(encoding="utf-8")
        config = (ROOT / CONFIG).read_text(encoding="utf-8")
        self.assertEqual(documented_hosts(doc) - declared_hosts(config), set())

    def test_public_caches_are_pull_only_everywhere(self) -> None:
        config = (ROOT / CONFIG).read_text(encoding="utf-8")
        expected = {
            "https://cache.projectbluefin.io:11001",
            "https://gbm.gnome.org:11003",
        }
        for name in ("artifacts", "source-caches"):
            blocks = server_blocks(config, name)
            self.assertEqual({block[0].split()[2] for block in blocks}, expected, name)
            self.assertTrue(
                all("push: false" in "\n".join(block) for block in blocks),
                f"{name} has a cache server without push: false",
            )

    def test_no_junction_project_conf_cache_patch(self) -> None:
        self.assertEqual(project_conf_cache_patches(ROOT), [])

    def test_detector_flags_missing_cache_and_reintroduced_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "patches" / "freedesktop-sdk").mkdir(parents=True)
            (root / CACHE_DOC).write_text(
                "| cache | url |\n"
                "| GNOME | https://gbm.gnome.org:11003 |\n"
                "| Own | ghcr.io/fixture/cache |\n",
                encoding="utf-8",
            )
            (root / CONFIG).write_text(
                "artifacts:\n  servers:\n  - url: https://cache.projectbluefin.io:11001\n"
                "    push: false\n",
                encoding="utf-8",
            )
            patch = root / "patches" / "freedesktop-sdk" / "0001-project.conf.patch"
            patch.write_text(
                "diff --git a/project.conf b/project.conf\n"
                "@@ -1,0 +1 @@\n"
                "+- url: https://gbm.gnome.org:11003\n",
                encoding="utf-8",
            )
            doc = (root / CACHE_DOC).read_text(encoding="utf-8")
            config = (root / CONFIG).read_text(encoding="utf-8")
            self.assertEqual(
                documented_hosts(doc) - declared_hosts(config),
                {"gbm.gnome.org"},
            )
            self.assertEqual(
                project_conf_cache_patches(root),
                ["patches/freedesktop-sdk/0001-project.conf.patch"],
            )


if __name__ == "__main__":
    unittest.main()
