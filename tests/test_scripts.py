#!/usr/bin/env python3
"""Offline unit tests for the host-side scripts.

No image, network, BuildStream or container is needed. Each test injects a bad
fixture into a temporary tree and asserts the script's observable exit status
and output, never its internals.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
VERSIONS = REPO / "include" / "versions.yml"
PY = sys.executable


def run(script: Path, *args: str, cwd: Path | None = None, env: dict[str, str] | None = None):
    child_env = os.environ.copy()
    child_env["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        child_env.update(env)
    return subprocess.run(
        [PY, str(script), *args],
        cwd=str(cwd) if cwd else None,
        env=child_env,
        capture_output=True,
        text=True,
        check=False,
    )


def git(root: Path, *args: str):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    )


class BstLintTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="bst-lint-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "elements"
        self.root.mkdir()
        self.script = SCRIPTS / "bst-lint.py"

    def write(self, name: str, text: str) -> None:
        (self.root / name).write_text(text, encoding="utf-8")

    def lint(self, *args: str):
        return run(self.script, "--root", str(self.root), *args)

    def assert_one_error(self, result, message: str) -> None:
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr, f"ERROR: {message}\nbst-lint: 1 error(s)\n"
        )

    def test_clean_tree_passes(self) -> None:
        self.write("clean.bst", "kind: local\n")
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "bst-lint: 1 element(s) OK\n")

    def test_invalid_yaml_fails(self) -> None:
        self.write("bad.bst", "kind: [\n")
        result = self.lint()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(
            result.stderr.startswith("ERROR: elements/bad.bst: invalid YAML:"),
            result.stderr,
        )
        self.assertTrue(result.stderr.endswith("bst-lint: 1 error(s)\n"))
        self.assertEqual(result.stderr.count("ERROR:"), 1)

    def test_missing_kind_fails(self) -> None:
        self.write("bad.bst", "sources: []\n")
        self.assert_one_error(self.lint(), "elements/bad.bst: missing kind")

    def test_missing_local_source_path_fails(self) -> None:
        self.write(
            "bad.bst",
            "kind: local\nsources:\n  - kind: local\n    path: missing.tar\n",
        )
        self.assert_one_error(
            self.lint(), "elements/bad.bst: missing local source path missing.tar"
        )

    def test_dangling_element_reference_fails(self) -> None:
        self.write("bad.bst", "kind: stack\ndepends:\n  - absent.bst\n")
        self.assert_one_error(
            self.lint(), "elements/bad.bst: missing element reference absent.bst"
        )

    def test_junction_outside_root_fails(self) -> None:
        (self.root / "myjunction").write_text("", encoding="utf-8")
        self.write("bad.bst", "kind: stack\ndepends:\n  - myjunction:../evil.bst\n")
        self.assert_one_error(
            self.lint(),
            "elements/bad.bst: invalid junction target myjunction:../evil.bst",
        )

    def test_missing_junction_fails(self) -> None:
        self.write("bad.bst", "kind: stack\ndepends:\n  - nojunction:other.bst\n")
        self.assert_one_error(
            self.lint(), "elements/bad.bst: missing junction element nojunction"
        )

    def test_multiple_errors_are_counted(self) -> None:
        self.write("one.bst", "sources: []\n")
        self.write("two.bst", "kind: stack\ndepends:\n  - absent.bst\n")
        result = self.lint()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(
            sorted(line for line in result.stderr.splitlines() if line.startswith("ERROR:")),
            sorted([
                "ERROR: elements/one.bst: missing kind",
                "ERROR: elements/two.bst: missing element reference absent.bst",
            ]),
        )
        self.assertTrue(result.stderr.endswith("bst-lint: 2 error(s)\n"))


class CheckPinsTests(unittest.TestCase):
    """Run check-pins.py from a disposable git tree with a copied pin file."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="check-pins-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ("scripts", "include", "files", "elements", "patches"):
            (self.root / name).mkdir()
        shutil.copy(SCRIPTS / "check-pins.py", self.root / "scripts" / "check-pins.py")
        shutil.copy(VERSIONS, self.root / "include" / "versions.yml")
        self.script = self.root / "scripts" / "check-pins.py"
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "test@example.invalid")
        git(self.root, "config", "user.name", "test")
        self.commit("init")

    def commit(self, message: str) -> None:
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", message)

    def reset_versions(self) -> None:
        shutil.copy(VERSIONS, self.root / "include" / "versions.yml")

    def check(self, env: dict[str, str] | None = None):
        return run(self.script, cwd=self.root, env=env)

    def assert_fails(self, result, *messages: str) -> None:
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        expected = "".join(f"FAIL: {message}\n" for message in messages)
        expected += f"{len(messages)} pin/metadata error(s)\n"
        self.assertEqual(result.stderr, expected)

    def replace_versions(self, pattern: str, replacement: str) -> None:
        path = self.root / "include" / "versions.yml"
        path.write_text(
            re.sub(pattern, replacement, path.read_text(encoding="utf-8"), flags=re.M),
            encoding="utf-8",
        )

    def test_clean_pins_pass(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "pins OK\n")

    def test_placeholder_pin_fails(self) -> None:
        self.replace_versions(r'wl-clipboard-ref: "[^"]*"', 'wl-clipboard-ref: "TODO"')
        self.assert_fails(
            self.check(),
            "include/versions.yml contains a placeholder pin",
            "wl-clipboard-ref is not a pinned commit: 'TODO'",
        )

    def test_descriptive_ref_without_a_commit_fails(self) -> None:
        self.replace_versions(r'^  kitty-ref:.*$', '  kitty-ref: "main"')
        self.assert_fails(self.check(), "kitty-ref is not a pinned commit: 'main'")

    def test_malformed_checksum_fails(self) -> None:
        self.replace_versions(r'^  intltool-sha256:.*$', '  intltool-sha256: "abc"')
        self.assert_fails(self.check(), "intltool-sha256 is not a 64-character sha256: 'abc'")

    def test_identical_quickshell_tag_and_commit_fails(self) -> None:
        sha = "1" * 40
        self.replace_versions(r'quickshell-tag-ref: "[0-9a-f]+"', f'quickshell-tag-ref: "{sha}"')
        self.replace_versions(r'quickshell-ref: "[0-9a-f]+"', f'quickshell-ref: "{sha}"')
        self.assert_fails(self.check(), "Quickshell tag object sha and commit sha must differ")

    def test_tracked_quickshell_configuration_fails(self) -> None:
        (self.root / "files" / "quickshell.conf").write_text("", encoding="utf-8")
        self.commit("add shell config")
        self.assert_fails(
            self.check(), "unexpected Quickshell configuration file: files/quickshell.conf"
        )

    def test_bst_element_named_quickshell_is_allowed(self) -> None:
        (self.root / "elements" / "quickshell.bst").write_text("kind: import\n", encoding="utf-8")
        self.commit("add source recipe")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "pins OK\n")

    def test_stray_untracked_file_fails_and_opt_out_works(self) -> None:
        (self.root / "files" / "stray.txt").write_text("", encoding="utf-8")
        self.assert_fails(self.check(), "stray untracked file in a local source: files/stray.txt")
        result = self.check({"ALLOW_STRAY_LOCAL_SOURCES": "1"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "pins OK\n")


class FakeResponse:
    def __init__(self, status: int, payload: bytes) -> None:
        self.status = status
        self.payload = payload
        self.pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size: int) -> bytes:
        chunk = self.payload[self.pos : self.pos + size]
        self.pos += len(chunk)
        return chunk


class CacheHelperTests(unittest.TestCase):
    """Stub the registry and tar calls; assert digest and Range behavior."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="bst-cache-test-")
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name)
        self.payload = b"complete archive bytes"
        self.digest = hashlib.sha256(self.payload).hexdigest()
        self.tag = "testing"
        spec = importlib.util.spec_from_file_location(
            "bst_local_cache", SCRIPTS / "bst-local-cache.py"
        )
        assert spec and spec.loader
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.env = mock.patch.dict(os.environ, {"BST_CACHE_DIR": str(self.cache)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.token = mock.patch.object(self.module, "pull_token", return_value="tok")
        self.token.start()
        self.addCleanup(self.token.stop)
        manifest = {"layers": [{"digest": f"sha256:{self.digest}", "size": len(self.payload)}]}
        self.manifest = mock.patch.object(self.module, "manifest_for", return_value=manifest)
        self.manifest.start()
        self.addCleanup(self.manifest.stop)
        runner_patch = mock.patch.object(self.module.subprocess, "run")
        self.runner = runner_patch.start()
        self.addCleanup(runner_patch.stop)

    def archive_path(self) -> Path:
        return self.cache / ".cas-bootstrap" / f"{self.digest}.tar.zst"

    def marker_path(self) -> Path:
        return self.cache / ".cas-bootstrap" / self.tag

    def bootstrap(self, status: int, payload: bytes):
        response = FakeResponse(status, payload)
        with mock.patch.object(self.module.urllib.request, "urlopen", return_value=response) as urlopen:
            with mock.patch("sys.stdout.write") as out, mock.patch("sys.stderr.write") as err:
                rc = self.module.cmd_bootstrap(self.tag)
        stdout = "".join(call.args[0] for call in out.call_args_list)
        stderr = "".join(call.args[0] for call in err.call_args_list)
        return rc, stdout, stderr, urlopen

    def test_resume_appends_when_registry_honors_range(self) -> None:
        self.archive_path().parent.mkdir(parents=True)
        self.archive_path().write_bytes(self.payload[:8])
        rc, stdout, stderr, urlopen = self.bootstrap(206, self.payload[8:])
        self.assertEqual(rc, 0, stderr)
        self.assertIn("Resuming download", stdout)
        self.assertNotIn("Server ignored Range", stderr)
        self.assertEqual(self.archive_path().read_bytes(), self.payload)
        self.assertEqual(self.marker_path().read_text(), f"sha256:{self.digest}\n")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.headers["Range"], "bytes=8-")
        self.runner.assert_called_once()

    def test_ignored_range_restarts_from_scratch(self) -> None:
        self.archive_path().parent.mkdir(parents=True)
        self.archive_path().write_bytes(b"partial junk")
        rc, stdout, stderr, _urlopen = self.bootstrap(200, self.payload)
        self.assertEqual(rc, 0, stderr)
        self.assertIn("Server ignored Range; restarting download", stderr)
        self.assertEqual(self.archive_path().read_bytes(), self.payload)
        self.runner.assert_called_once()

    def test_digest_mismatch_deletes_archive_and_skips_extract(self) -> None:
        rc, _stdout, stderr, _urlopen = self.bootstrap(200, b"corrupt")
        self.assertEqual(rc, 1)
        self.assertEqual(stderr, "Archive digest does not match the registry manifest\n")
        self.assertFalse(self.archive_path().exists())
        self.assertFalse(self.marker_path().exists())
        self.runner.assert_not_called()

    def test_unsupported_digest_is_rejected(self) -> None:
        self.manifest.stop()
        bad = mock.patch.object(
            self.module,
            "manifest_for",
            return_value={"layers": [{"digest": "md5:abc", "size": 1}]},
        )
        bad.start()
        self.addCleanup(bad.stop)
        rc, _stdout, stderr, urlopen = self.bootstrap(200, b"x")
        self.assertEqual(rc, 1)
        self.assertEqual(stderr, "Unsupported digest md5:abc\n")
        urlopen.assert_not_called()

    def test_seeded_marker_is_idempotent(self) -> None:
        self.marker_path().parent.mkdir(parents=True)
        self.marker_path().write_text(f"sha256:{self.digest}\n", encoding="utf-8")
        rc, stdout, stderr, urlopen = self.bootstrap(200, self.payload)
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(stdout, f"Already seeded from {self.tag}\n")
        urlopen.assert_not_called()
        self.runner.assert_not_called()


class WorkflowCheckerTests(unittest.TestCase):
    """Copy the workflow tree to /tmp and inject metadata drift."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="check-workflows-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copytree(REPO / ".github", self.root / ".github")
        shutil.copytree(REPO / "docs", self.root / "docs")
        for name in ("README.md", "AGENTS.md"):
            shutil.copy(REPO / name, self.root / name)
        self.script = SCRIPTS / "check_workflows.py"

    def check(self):
        return run(self.script, "--root", str(self.root))

    def edit(self, relative: str, old: str, new: str) -> None:
        path = self.root / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def assert_errors(self, result, *messages: str) -> None:
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        expected = "".join(f"ERROR: {message}\n" for message in messages)
        expected += f"check-workflows: {len(messages)} error(s)\n"
        self.assertEqual(result.stderr, expected)

    def test_pristine_tree_passes(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "check-workflows: OK\n")
        self.assertEqual(result.stderr, "")

    def test_stale_required_context_is_rejected(self) -> None:
        self.edit(
            ".github/branch-protection/testing.json",
            "image (base, false)",
            "image (base, true)",
        )
        self.assert_errors(
            self.check(),
            "required context 'image (base, true)' has no matching pull-request workflow job",
            "pull-request workflow job 'image (base, false)' is not required by testing.json",
            "base flavor context 'image (base, false)' is not required by testing.json",
        )

    def test_missing_flavor_is_rejected(self) -> None:
        self.edit(
            ".github/workflows/build.yml",
            '          - name: nvidia\n            nvidia: true\n            suffix: "-nvidia"\n',
            "",
        )
        self.assert_errors(
            self.check(),
            "required context 'image (nvidia, true, -nvidia)' has no matching pull-request workflow job",
            "build matrix must define exactly one 'nvidia' flavor",
            "flavors do not resolve to distinct tags: ['testing']",
        )

    def test_flavor_tag_output_is_required(self) -> None:
        self.edit(
            ".github/workflows/build.yml",
            'echo "tag=testing${{ matrix.flavor.suffix }}" >> "$GITHUB_OUTPUT"',
            'echo "tag=testing" >> "$GITHUB_OUTPUT"',
        )
        self.assert_errors(
            self.check(),
            "image job must publish exactly one tag expression based on matrix.flavor.suffix",
        )

    def test_promotion_from_mutable_tag_is_rejected(self) -> None:
        self.edit(
            ".github/workflows/execute-release.yml",
            'src="docker://ghcr.io/${IMAGE_OWNER}/muramasa@${DIGEST}"',
            'src="docker://ghcr.io/${IMAGE_OWNER}/muramasa:testing"',
        )
        self.assert_errors(
            self.check(), "promote job must copy an immutable digest reference"
        )

    def test_promote_sha_cannot_drive_promotion(self) -> None:
        self.edit(
            ".github/workflows/execute-release.yml",
            "          set -euo pipefail\n          test -n \"$DIGEST\"\n",
            "          set -euo pipefail\n          sha=\"${{ inputs.promote_sha }}\"\n          test -n \"$DIGEST\"\n",
        )
        self.assert_errors(
            self.check(),
            "execute-release.yml: promote_sha may only be a preflight recovery hint, used in 'promote'",
        )

    def test_undocumented_secret_is_rejected(self) -> None:
        path = self.root / ".github/workflows/build.yml"
        path.write_text(
            path.read_text(encoding="utf-8")
            + '      BRAND_NEW_SECRET: ${{ secrets.BRAND_NEW_SECRET }}\n',
            encoding="utf-8",
        )
        self.assert_errors(
            self.check(),
            "secret 'BRAND_NEW_SECRET' is used by a workflow but not declared in the repository docs",
        )


if __name__ == "__main__":
    unittest.main()
