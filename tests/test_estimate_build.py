#!/usr/bin/env python3
"""Offline tests for the pull-request build estimate."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "estimate-build.py"


def estimate(text: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=text,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


class EstimateBuildTests(unittest.TestCase):
    def test_counts_states_and_lists_unsatisfied(self) -> None:
        result = estimate(
            "alpha.bst::cached\n"
            "beta.bst::available\n"
            "gamma.bst::waiting\n"
            "delta.bst::buildable\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            result.stdout,
            "### Build estimate\n"
            "\n"
            "Nothing was built. States come from `bst show --deps all`.\n"
            "\n"
            "| State | Count |\n"
            "| --- | ---: |\n"
            "| available | 1 |\n"
            "| buildable | 1 |\n"
            "| cached | 1 |\n"
            "| waiting | 1 |\n"
            "\n"
            "2 of 4 elements are cached.\n"
            "\n"
            "Elements to build (2):\n"
            "\n"
            "- `delta.bst` (buildable)\n"
            "- `gamma.bst` (waiting)\n",
        )

    def test_summary_does_not_depend_on_show_order(self) -> None:
        first = estimate("z.bst::waiting\n\na.bst::cached\n")
        second = estimate("a.bst::cached\nz.bst::waiting\n")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertIn("Elements to build (1):\n\n- `z.bst` (waiting)\n", first.stdout)

    def test_all_cached_has_no_element_list(self) -> None:
        result = estimate("alpha.bst::cached\nbeta.bst::available\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 of 2 elements are cached.\n\nAll elements are cached.\n", result.stdout)

    def test_long_element_list_is_capped(self) -> None:
        result = estimate("".join(f"element-{n:02d}.bst::waiting\n" for n in range(26)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Elements to build (26):\n", result.stdout)
        self.assertIn("- `element-24.bst` (waiting)\n", result.stdout)
        self.assertNotIn("element-25.bst", result.stdout)
        self.assertIn("- ... and 1 more\n", result.stdout)
        self.assertEqual(result.stdout.count("\n- `element-"), 25)

    def test_malformed_input_is_rejected(self) -> None:
        cases = (
            ("alpha.bst cached\n", 1),
            ("alpha.bst::cached::extra\n", 1),
            ("::cached\n", 1),
            ("alpha.bst::\n", 1),
            ("alpha.bst::cached\nbad line\n", 2),
        )
        for text, line in cases:
            with self.subTest(text=text):
                result = estimate(text)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"estimate-build: line {line}:", result.stderr)

    def test_empty_input_is_rejected(self) -> None:
        result = estimate("\n  \n")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("estimate-build: no element states found", result.stderr)


if __name__ == "__main__":
    unittest.main()
