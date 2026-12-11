#!/usr/bin/env python3
"""Offline checks that external tools are pinned immutably."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEX40 = re.compile(r"[0-9a-fA-F]{40}\Z")
HEX64 = re.compile(r"[0-9a-fA-F]{64}\Z")


def bst2_refs(text: str) -> list[str]:
    """Return bst2 image references without a backtracking regex."""
    return [
        token
        for token in re.split(r"[\s\"'\\]+", text)
        if "/bst2:" in token or "/bst2@" in token
    ]


def is_digest_pin(ref: str) -> bool:
    name, sep, digest = ref.rpartition("@sha256:")
    return bool(sep) and bool(name) and HEX64.fullmatch(digest) is not None


def bad_bst2_refs(text: str) -> list[str]:
    """Return bst2 image references that are not digest-pinned."""
    return [ref for ref in bst2_refs(text) if not is_digest_pin(ref)]


def action_refs(text: str) -> list[str]:
    """Return remote action references from `uses:` lines."""
    refs: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- uses:"):
            stripped = stripped[2:].lstrip()
        if stripped.startswith("uses:"):
            parts = stripped.split(None, 1)
            if len(parts) == 2:
                refs.append(parts[1].split()[0])
    return refs


def is_commit_sha(ref: str) -> bool:
    if ref.startswith("./"):
        return True
    name, sep, sha = ref.rpartition("@")
    if not sep or not HEX40.fullmatch(sha):
        return False
    segments = name.split("/")
    return len(segments) >= 2 and all(segments)


def bad_action_refs(text: str) -> list[str]:
    """Return remote action references that are not pinned to a commit SHA."""
    return [ref for ref in action_refs(text) if not is_commit_sha(ref)]


class DetectorTests(unittest.TestCase):
    def test_rejects_mutable_tag_and_branch(self) -> None:
        text = "\n".join(
            (
                "      - uses: actions/checkout@v4",
                "      - uses: actions/checkout@main",
                "      - uses: actions/checkout@" + "a" * 40,
                "      - uses: ./local/action",
            )
        )
        self.assertEqual(
            bad_action_refs(text),
            ["actions/checkout@v4", "actions/checkout@main"],
        )

    def test_rejects_bst2_tag(self) -> None:
        text = 'bst2_image := "registry.gitlab.com/sdk/bst2:' + "a" * 40 + '"'
        bad = bad_bst2_refs(text)
        self.assertEqual(bad, ["registry.gitlab.com/sdk/bst2:" + "a" * 40])

    def test_pathological_input_terminates(self) -> None:
        text = "-/-/" + "!/" * 2000
        self.assertEqual(bst2_refs(text), [])
        self.assertEqual(bad_action_refs(text), [])


class ToolPinTests(unittest.TestCase):
    def test_bst2_refs_are_digests(self) -> None:
        justfile = (ROOT / "Justfile").read_text(encoding="utf-8")
        self.assertTrue(bst2_refs(justfile), "Justfile has no bst2 image pin")
        bad = bad_bst2_refs(justfile)
        self.assertEqual(bad, [], f"Justfile bst2 pin is not a digest: {bad}")

        workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertTrue(workflows, "no workflows found")
        for path in workflows:
            text = path.read_text(encoding="utf-8")
            if not bst2_refs(text):
                continue
            bad = bad_bst2_refs(text)
            with self.subTest(workflow=path.name):
                self.assertEqual(bad, [], f"bst2 refs are not digests: {bad}")

    def test_action_refs_are_commit_shas(self) -> None:
        workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertTrue(workflows, "no workflows found")
        found = 0
        for path in workflows:
            text = path.read_text(encoding="utf-8")
            found += len(action_refs(text))
            bad = bad_action_refs(text)
            with self.subTest(workflow=path.name):
                self.assertEqual(bad, [], f"mutable action refs: {bad}")
        self.assertGreater(found, 0, "no action references found")


if __name__ == "__main__":
    unittest.main()
