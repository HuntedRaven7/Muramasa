#!/usr/bin/env python3
"""Offline checks for the pin updater's failure behavior.

The updater must exit nonzero when a ref cannot be resolved or a pin would
change in --check mode. A silent success would let scheduled updates pass
without rewriting include/versions.yml.
"""
from __future__ import annotations

import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "update-pins.py"
ZERO = "0" * 40


def load_updater(root: Path):
    script = root / "scripts" / "update-pins.py"
    spec = importlib.util.spec_from_file_location("muramasa_update_pins", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UpdatePinsTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        (self.root / "include").mkdir()
        shutil.copy(SCRIPT, self.root / "scripts" / "update-pins.py")
        self.versions = self.root / "include" / "versions.yml"
        self.versions.write_text(f'variables:\n  test-ref: "{ZERO}"\n', encoding="utf-8")
        self.updater = load_updater(self.root)

        repo = self.root / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "branch", "-M", "main"], check=True
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "--allow-empty",
                "-qm",
                "init",
            ],
            check=True,
        )
        subprocess.run(["git", "-C", str(repo), "tag", "v1.0.0"], check=True)
        subprocess.run(["git", "-C", str(repo), "tag", "v1.0.0.dev0"], check=True)
        self.sha = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        self.source = (str(repo), "tag", "v1.0.0", "commit")

    def run_updater(self, *args: str) -> int:
        argv = ["update-pins.py", *args]
        with mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return self.updater.main()

    def pinned(self) -> str:
        text = self.versions.read_text(encoding="utf-8")
        return re.search(r'test-ref: "([^"]+)"', text).group(1)

    def test_unresolvable_ref_is_nonzero_and_does_not_write(self) -> None:
        self.updater.SOURCES = {
            "test-ref": (str(self.root / "missing.git"), "branch", "main", "commit")
        }
        self.assertNotEqual(self.run_updater(), 0)
        self.assertEqual(self.pinned(), ZERO)

    def test_stale_pin_check_is_nonzero_and_does_not_write(self) -> None:
        self.updater.SOURCES = {"test-ref": self.source}
        self.assertNotEqual(self.run_updater("--check"), 0)
        self.assertEqual(self.pinned(), ZERO)

    def test_updater_rewrites_stale_pin(self) -> None:
        self.updater.SOURCES = {"test-ref": self.source}
        self.assertEqual(self.run_updater(), 0)
        self.assertEqual(self.pinned(), self.sha)

    def test_fresh_pin_check_is_zero(self) -> None:
        self.updater.SOURCES = {"test-ref": self.source}
        self.assertEqual(self.run_updater(), 0)
        self.assertEqual(self.run_updater("--check"), 0)

    def test_stable_tag_wins_over_prerelease(self) -> None:
        described = self.updater.resolve_ref(
            str(self.root / "repo"), "tag", "v*", "describe"
        )
        self.assertEqual(described, f"v1.0.0-0-g{self.sha}")

    def test_missing_pin_is_nonzero(self) -> None:
        self.updater.SOURCES = {"absent-ref": self.source}
        self.assertNotEqual(self.run_updater(), 0)
        self.assertEqual(self.pinned(), ZERO)


if __name__ == "__main__":
    unittest.main()
