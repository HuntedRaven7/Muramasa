#!/usr/bin/env python3
"""Offline tests for the junction cache alignment report."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
ALIGNMENT = SCRIPTS / "alignment-check.py"
ESTIMATE = SCRIPTS / "estimate-build.py"


def run(script: Path, *args: str, cwd: Path | None = None, input_text: str | None = None):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd) if cwd else None,
        env=env,
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )


class AlignmentCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="alignment-check-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        elements = self.root / "elements"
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
        patches = self.root / "patches" / "upstream"
        patches.mkdir(parents=True)
        (patches / "0101-patched.patch").write_text("patch text\n", encoding="utf-8")

        names = [
            "cached",
            "remote",
            "overridden",
            "patched",
            "dependent",
            "other",
            "extra-1",
            "extra-2",
            "extra-3",
        ]
        show = ["core/local.bst::manual::waiting::[]"]
        artifact = ["[--:--:--] START Query cache", "  not cached core/local.bst"]
        for name in names:
            element = f"upstream.bst:components/{name}.bst"
            show.append(f"{element}::manual::waiting::- core/local.bst" if name == "dependent"
                        else f"{element}::manual::waiting::[]")
            state = "cached" if name == "cached" else "available" if name == "remote" else "not cached"
            artifact.append(f"{state:>12} {element}")
        self.show = self.root / "show.txt"
        self.artifact = self.root / "artifact.txt"
        self.show.write_text("\n".join(show) + "\n", encoding="utf-8")
        self.artifact.write_text("\n".join(artifact) + "\n", encoding="utf-8")

    def test_reasons_are_reported_and_cached_elements_are_not(self) -> None:
        result = run(
            ALIGNMENT,
            "--show", str(self.show),
            "--artifact", str(self.artifact),
            "--root", str(self.root),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- `upstream.bst:components/overridden.bst` (local override)\n", result.stdout)
        self.assertIn("- `upstream.bst:components/patched.bst` (patch)\n", result.stdout)
        self.assertIn("- `upstream.bst:components/dependent.bst` (local dependency)\n", result.stdout)
        self.assertNotIn("components/cached.bst`", result.stdout)
        self.assertNotIn("components/remote.bst`", result.stdout)
        self.assertIn("7 junction elements are not in a remote cache:", result.stdout)

    def test_summary_caps_the_element_list(self) -> None:
        result = run(
            ALIGNMENT,
            "--show", str(self.show),
            "--artifact", str(self.artifact),
            "--root", str(self.root),
            "--summary",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("\n- `"), 5)
        self.assertIn("- ... and 2 more\n", result.stdout)
        self.assertTrue(result.stdout.startswith("### Cache alignment\n\n"))

    def test_missing_artifact_rows_are_inconclusive(self) -> None:
        empty = self.root / "empty.txt"
        empty.write_text("[--:--:--] START Query cache\n", encoding="utf-8")
        result = run(
            ALIGNMENT,
            "--show", str(self.show),
            "--artifact", str(empty),
            "--root", str(self.root),
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("alignment-check: no artifact rows found", result.stderr)

    def test_builtin_self_test(self) -> None:
        result = run(ALIGNMENT, "--self-test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "alignment-check: self-test OK\n")

    def test_estimate_build_appends_alignment_summary(self) -> None:
        result = run(
            ESTIMATE,
            "--show-file", str(self.show),
            "--artifact-show", str(self.artifact),
            cwd=self.root,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("### Build estimate\n", result.stdout)
        alignment = result.stdout.split("### Cache alignment", 1)[1]
        self.assertNotIn("- `upstream.bst:components/cached.bst`", alignment)
        self.assertNotIn("- `upstream.bst:components/remote.bst`", alignment)

    def test_estimate_build_stdin_needs_no_alignment_inputs(self) -> None:
        result = run(ESTIMATE, input_text="alpha.bst::cached\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 of 1 elements are cached.", result.stdout)
        self.assertNotIn("Cache alignment", result.stdout)


if __name__ == "__main__":
    unittest.main()
