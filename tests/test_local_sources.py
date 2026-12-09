#!/usr/bin/env python3
"""Offline tests for the local source stray-file checker."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-local-sources.py"
LOCAL_DIRS = ("files", "patches", "include", "elements")


class LocalSourcesTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="local-sources-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "README.md").write_text("fixture\n", encoding="utf-8")
        for name in LOCAL_DIRS + ("scripts",):
            (self.root / name).mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "test")
        self.git("config", "user.email", "test@example.invalid")
        self.commit("init")

    def git(self, *args: str) -> None:
        subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            text=True,
            check=True,
        )

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def check(self, env: dict[str, str] | None = None):
        child_env = os.environ.copy()
        child_env["PYTHONDONTWRITEBYTECODE"] = "1"
        child_env.pop("ALLOW_STRAY_LOCAL_SOURCES", None)
        if env:
            child_env.update(env)
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.root)],
            env=child_env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_clean_tree_passes(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout, "local sources OK\n")

    def test_stray_untracked_file_fails_with_remediation(self) -> None:
        (self.root / "files" / "stray.txt").write_text("x", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("files/stray.txt", result.stderr)
        self.assertIn("ALLOW_STRAY_LOCAL_SOURCES=1", result.stderr)

    def test_ignored_file_fails(self) -> None:
        (self.root / ".gitignore").write_text("*.log\n", encoding="utf-8")
        self.commit("ignore logs")
        (self.root / "elements" / "debug.log").write_text("x", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("elements/debug.log", result.stderr)

    def test_override_accepts_stray_file(self) -> None:
        (self.root / "patches" / "stray.patch").write_text("x", encoding="utf-8")
        result = self.check({"ALLOW_STRAY_LOCAL_SOURCES": "1"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("ALLOW_STRAY_LOCAL_SOURCES=1", result.stdout)

    def test_file_outside_local_dirs_is_ignored(self) -> None:
        (self.root / "scripts" / "stray.txt").write_text("x", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
