#!/usr/bin/env python3
"""Offline checks that external tools are pinned immutably."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BST2_REF = re.compile(r"[^\s\"'\\]+/bst2(?::|@)[^\s\"'\\]+")
DIGEST_PIN = re.compile(r"^[^\s@]+@sha256:[0-9a-fA-F]{64}$")
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)", re.MULTILINE)
ACTION_SHA = re.compile(
    r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[^\s@]+)*@[0-9a-fA-F]{40}$"
)


def bad_bst2_refs(text: str) -> list[str]:
    """Return bst2 image references that are not digest-pinned."""
    return [ref for ref in BST2_REF.findall(text) if not DIGEST_PIN.fullmatch(ref)]


def bad_action_refs(text: str) -> list[str]:
    """Return remote action references that are not pinned to a commit SHA."""
    return [
        ref
        for ref in USES.findall(text)
        if not ref.startswith("./") and not ACTION_SHA.fullmatch(ref)
    ]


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


class ToolPinTests(unittest.TestCase):
    def test_bst2_refs_are_digests(self) -> None:
        justfile = (ROOT / "Justfile").read_text(encoding="utf-8")
        self.assertTrue(BST2_REF.search(justfile), "Justfile has no bst2 image pin")
        bad = bad_bst2_refs(justfile)
        self.assertEqual(bad, [], f"Justfile bst2 pin is not a digest: {bad}")

        workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertTrue(workflows, "no workflows found")
        for path in workflows:
            text = path.read_text(encoding="utf-8")
            if not BST2_REF.search(text):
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
            found += len(USES.findall(text))
            bad = bad_action_refs(text)
            with self.subTest(workflow=path.name):
                self.assertEqual(bad, [], f"mutable action refs: {bad}")
        self.assertGreater(found, 0, "no action references found")


if __name__ == "__main__":
    unittest.main()
