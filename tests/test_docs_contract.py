#!/usr/bin/env python3
"""Every tracked page under docs/ must be reachable by a relative link.

Link syntax inside fenced code blocks and code spans is not a link. The one
exception is the index table in docs/README.md: a relative path written there
in inline code is a navigation link. Code spans in every other page stay
ignored, and links naming a directory cover the pages below it.
"""
from __future__ import annotations

import posixpath
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
INDEX = "docs/README.md"
ARCHIVE = frozenset({
    "docs/PERFORMANCE.md",
    "docs/PREBUILT_INVENTORY.md",
    "docs/UPDATES.md",
})

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
CODE_RE = re.compile(r"`+([^`\n]+)`+")
LINK_RE = re.compile(r"(?<!!)\[[^\]\n]*\]\(\s*(?:<([^>]*)>|([^)\s]+))")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


def tracked(root: Path) -> tuple[str, ...]:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=True,
        capture_output=True,
    )
    return tuple(sorted(p for p in result.stdout.decode("utf-8").split("\0") if p))


def visible_lines(text: str):
    fence = ""
    for line in text.splitlines():
        marker = FENCE_RE.match(line)
        if marker:
            token = marker.group(1)[0]
            if not fence:
                fence = token
            elif token == fence:
                fence = ""
            continue
        if not fence:
            yield line


def references(source: str, text: str) -> list[str]:
    found: list[str] = []
    for line in visible_lines(text):
        spans = [match.group(1) for match in CODE_RE.finditer(line)]
        for match in LINK_RE.finditer(CODE_RE.sub("", line)):
            found.append(match.group(1) or match.group(2) or "")
        if source == INDEX:
            found.extend(spans)
    return found


def resolve(source: str, target: str) -> str:
    target = target.strip()
    if not target or target.startswith("#") or SCHEME_RE.match(target):
        return ""
    target = unquote(target.split("#", 1)[0].split("?", 1)[0])
    if not target or target.startswith("/"):
        return ""
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
    if path == "." or path == ".." or path.startswith("../"):
        return ""
    return path


def covered(path: str, pages: set[str], root: Path) -> tuple[str, ...]:
    if path in pages:
        return (path,)
    if (root / path).is_dir():
        prefix = path.rstrip("/") + "/"
        return tuple(page for page in pages if page.startswith(prefix))
    return ()


def unpublished(root: Path, files: tuple[str, ...]) -> list[str]:
    pages = {p for p in files if p.startswith("docs/") and p.endswith(".md")}
    linked: set[str] = set()
    for source in files:
        path = root / source
        if not source.endswith(".md") or not path.is_file():
            continue
        for target in references(source, path.read_text(encoding="utf-8")):
            resolved = resolve(source, target)
            if resolved:
                linked.update(covered(resolved, pages, root))
    return sorted(pages - linked - ARCHIVE)


def make_repo(root: Path, files: dict[str, str]) -> tuple[str, ...]:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True)
    return tracked(root)


class DocsContractTest(unittest.TestCase):
    def test_tracked_docs_pages_are_linked(self) -> None:
        self.assertEqual(unpublished(ROOT, tracked(ROOT)), [])

    def test_detector_flags_unpublished_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = make_repo(root, {
                "README.md": "[index](docs/index.md)\n",
                "docs/index.md": "# Index\n",
                "docs/orphan.md": "# Orphan\n",
            })
            self.assertEqual(unpublished(root, files), ["docs/orphan.md"])

    def test_code_only_reference_does_not_publish_a_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = make_repo(root, {
                "README.md": (
                    "[index](docs/index.md)\n"
                    "```md\n[orphan](docs/orphan.md)\n```\n"
                    "`[orphan](docs/orphan.md)`\n"
                ),
                "docs/index.md": "# Index\n",
                "docs/orphan.md": "# Orphan\n",
            })
            self.assertEqual(unpublished(root, files), ["docs/orphan.md"])

    def test_directory_link_covers_descendants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = make_repo(root, {
                "README.md": "[docs](docs/)\n",
                "docs/index.md": "# Index\n",
                "docs/orphan.md": "# Orphan\n",
            })
            self.assertEqual(unpublished(root, files), [])

    def test_index_paths_cover_docs_pages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = make_repo(root, {
                "README.md": "[index](docs/README.md)\n",
                INDEX: "| `index.md` | Index |\n",
                "docs/index.md": "# Index\n",
            })
            self.assertEqual(unpublished(root, files), [])


if __name__ == "__main__":
    unittest.main()
