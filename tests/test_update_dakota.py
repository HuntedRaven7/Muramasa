#!/usr/bin/env python3
"""Offline tests for scripts/update-dakota.sh with stubbed gh and curl."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "update-dakota.sh"
OLD = "1" * 40
NEW = "2" * 40
PAYLOAD = b"a Dakota source tarball"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()

GH_STUB = '''#!/usr/bin/env python3
import json
import os
import sys

with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
    log.write("\\n".join(sys.argv[1:]) + "\\n")
with open(os.environ["STUB_RESPONSE"], encoding="utf-8") as response:
    runs = json.load(response).get("workflow_runs") or []
print(runs[0].get("head_sha", "") if runs else "")
'''

CURL_STUB = '''#!/usr/bin/env python3
import os
import sys

with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
    log.write("\\n".join(sys.argv[1:]) + "\\n")
if os.environ.get("STUB_CURL_FAIL"):
    raise SystemExit(7)
with open(os.environ["STUB_PAYLOAD"], "rb") as payload:
    sys.stdout.buffer.write(payload.read())
'''


class UpdateDakotaTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="update-dakota-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        shutil.copy(SCRIPT, self.root / "scripts" / "update-dakota.sh")
        (self.root / "include").mkdir()
        (self.root / "elements").mkdir()
        self.versions = self.root / "include" / "versions.yml"
        self.element = self.root / "elements" / "dakota.bst"
        self.element.write_text(
            "kind: junction\n"
            "sources:\n"
            "  - kind: tar\n"
            "    url: https://github.com/projectbluefin/dakota/archive/%{dakota-ref}.tar.gz\n"
            '    ref: "%{dakota-tarball-sha256}"\n',
            encoding="utf-8",
        )
        self.set_pins(OLD)
        self.element_before = self.element.read_text(encoding="utf-8")

        self.bin = self.root / "bin"
        self.bin.mkdir()
        for name, source in (("gh", GH_STUB), ("curl", CURL_STUB)):
            path = self.bin / name
            path.write_text(source, encoding="utf-8")
            path.chmod(0o755)

        self.response = self.root / "response.json"
        self.payload = self.root / "dakota.tar.gz"
        self.payload.write_bytes(PAYLOAD)
        self.log = self.root / "calls.log"
        self.env = dict(os.environ)
        self.env.update(
            PATH=f"{self.bin}{os.pathsep}{self.env['PATH']}",
            STUB_LOG=str(self.log),
            STUB_RESPONSE=str(self.response),
            STUB_PAYLOAD=str(self.payload),
        )
        self.set_green_run(NEW)

    def set_pins(self, ref: str) -> None:
        self.versions.write_text(
            'variables:\n'
            f'  dakota-ref: "{ref}"\n'
            f'  dakota-tarball-sha256: "{"0" * 64}"\n',
            encoding="utf-8",
        )

    def set_green_run(self, sha: str) -> None:
        self.response.write_text(
            json.dumps({"workflow_runs": [{"head_sha": sha}]}), encoding="utf-8"
        )

    def calls(self) -> str:
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ""

    def run_updater(self):
        return subprocess.run(
            ["bash", str(self.root / "scripts" / "update-dakota.sh")],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def test_green_run_rewrites_both_pins_and_leaves_element_alone(self) -> None:
        result = self.run_updater()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"{OLD} -> {NEW}", result.stdout)
        pins = self.versions.read_text(encoding="utf-8")
        self.assertIn(f'dakota-ref: "{NEW}"', pins)
        self.assertIn(f'dakota-tarball-sha256: "{DIGEST}"', pins)
        self.assertEqual(self.element.read_text(encoding="utf-8"), self.element_before)

    def test_green_run_query_targets_push_builds_on_testing(self) -> None:
        result = self.run_updater()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "repos/projectbluefin/dakota/actions/workflows/build.yml/runs"
            "?branch=testing&event=push&status=success&per_page=1",
            self.calls(),
        )
        self.assertIn(f"https://github.com/projectbluefin/dakota/archive/{NEW}.tar.gz", self.calls())

    def test_current_pin_skips_the_download_and_writes_nothing(self) -> None:
        self.set_green_run(OLD)
        before = self.versions.read_text(encoding="utf-8")
        self.env["STUB_CURL_FAIL"] = "1"
        result = self.run_updater()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"already at projectbluefin/dakota@{OLD}", result.stdout)
        self.assertEqual(self.versions.read_text(encoding="utf-8"), before)
        self.assertNotIn(".tar.gz", self.calls())

    def test_no_successful_run_fails_without_writing(self) -> None:
        self.response.write_text('{"workflow_runs": []}', encoding="utf-8")
        before = self.versions.read_text(encoding="utf-8")
        result = self.run_updater()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no successful build.yml push run", result.stderr)
        self.assertEqual(self.versions.read_text(encoding="utf-8"), before)
        self.assertNotIn(".tar.gz", self.calls())

    def test_malformed_commit_fails_without_writing(self) -> None:
        self.set_green_run("not-a-sha")
        before = self.versions.read_text(encoding="utf-8")
        result = self.run_updater()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.versions.read_text(encoding="utf-8"), before)
        self.assertNotIn(".tar.gz", self.calls())

    def test_failed_download_fails_without_writing(self) -> None:
        self.env["STUB_CURL_FAIL"] = "1"
        before = self.versions.read_text(encoding="utf-8")
        result = self.run_updater()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.versions.read_text(encoding="utf-8"), before)

    def test_missing_pin_fails_without_writing(self) -> None:
        self.versions.write_text('variables:\n  fsdk-ref: "abc"\n', encoding="utf-8")
        before = self.versions.read_text(encoding="utf-8")
        result = self.run_updater()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no complete Dakota pin", result.stderr)
        self.assertEqual(self.versions.read_text(encoding="utf-8"), before)
        self.assertNotIn(".tar.gz", self.calls())


if __name__ == "__main__":
    unittest.main()
