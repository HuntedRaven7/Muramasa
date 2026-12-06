#!/usr/bin/env python3
"""Exercise the release workflow shell steps against local registry stubs.

The shell blocks are read from the workflow YAML, so the checks run the code
that GitHub Actions runs. skopeo/oras stubs use a JSON state file on disk; no
registry is contacted.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
BASE_OLD = "sha256:" + "a" * 64
NVIDIA_OLD = "sha256:" + "b" * 64
BASE_NEW = "sha256:" + "c" * 64
NVIDIA_NEW = "sha256:" + "d" * 64
MISSING = "sha256:" + "e" * 64

ORAS_STUB = """#!/usr/bin/env python3
import json, os, sys
ref = sys.argv[3]
state = json.load(open(os.environ["STATE_FILE"]))
if "@sha256:" in ref:
    digest = ref.split("@", 1)[1]
    descriptor = {"digest": digest} if digest in state["digests"] else None
else:
    tag = ref.rsplit(":", 1)[1]
    descriptor = {"digest": state["tags"][tag]} if tag in state["tags"] else None
if descriptor is None:
    sys.exit(1)
print(json.dumps(descriptor))
"""

SCOPEO_STUB = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
state_path = os.environ["STATE_FILE"]
state = json.load(open(state_path))
if args[0] == "inspect":
    digest = args[1].split("@", 1)[1] if "@" in args[1] else ""
    sys.exit(0 if digest in state["digests"] else 1)
if args[0] != "copy" or args[1] != "--all":
    sys.exit(2)
digest = args[2].split("@", 1)[1]
tag = args[3].rsplit(":", 1)[1]
if tag not in ("stable", "stable-nvidia") or digest not in state["digests"]:
    sys.exit(2)
state["tags"][tag] = digest
with open(state_path, "w") as fh:
    json.dump(state, fh)
with open(os.environ["COPY_LOG"], "a") as fh:
    fh.write(f"{digest}->{tag}\\n")
"""

workflows = {
    name: yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text())
    for name in ("execute-release.yml", "rollback-stable.yml")
}


def check(label: str, condition: bool, detail: str = "") -> None:
    if not condition:
        print(f"FAIL {label}: {detail}", file=sys.stderr)
        sys.exit(1)
    print(f"PASS {label}")


def step_run(workflow: str, job: str, name: str) -> str:
    steps = workflows[workflow]["jobs"][job]["steps"]
    return next(s["run"] for s in steps if s.get("name") == name)


class Harness:
    def __init__(self, root: Path) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="release-sim-")
        self.dir = Path(self.tmp.name)
        self.state_file = self.dir / "state.json"
        self.copy_log = self.dir / "copies.log"
        self.script = self.dir / "step.sh"
        self.output = self.dir / "github-output"
        self.summary = self.dir / "github-summary"
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        for name, source in (("oras", ORAS_STUB), ("skopeo", SCOPEO_STUB)):
            path = bin_dir / name
            path.write_text(source)
            path.chmod(0o755)
        self.env = os.environ.copy()
        self.env["PATH"] = f"{bin_dir}:{self.env['PATH']}"
        self.env["STATE_FILE"] = str(self.state_file)
        self.env["COPY_LOG"] = str(self.copy_log)
        self.env["IMAGE_OWNER"] = "huntedraven7"

    def __enter__(self) -> "Harness":
        return self

    def __exit__(self, *_: object) -> None:
        self.tmp.cleanup()

    def state(self, stable: str, nvidia: str, testing: str, testing_nvidia: str) -> None:
        self.state_file.write_text(
            json.dumps(
                {
                    "tags": {
                        "stable": stable,
                        "stable-nvidia": nvidia,
                        "testing": testing,
                        "testing-nvidia": testing_nvidia,
                    },
                    "digests": [BASE_OLD, NVIDIA_OLD, BASE_NEW, NVIDIA_NEW],
                }
            )
        )
        self.copy_log.write_text("")

    def run(self, script: str, **variables: str) -> tuple[int, dict[str, str], str]:
        self.script.write_text(script)
        self.output.write_text("")
        self.summary.write_text("")
        env = self.env | {
            "GITHUB_OUTPUT": str(self.output),
            "GITHUB_STEP_SUMMARY": str(self.summary),
            **variables,
        }
        result = subprocess.run(["bash", str(self.script)], env=env, capture_output=True, text=True)
        self.last_summary = self.summary.read_text()
        outputs = dict(
            line.split("=", 1)
            for line in self.output.read_text().splitlines()
            if "=" in line
        )
        return result.returncode, outputs, result.stderr.strip()


def main() -> int:
    execute = workflows["execute-release.yml"]
    rollback = workflows["rollback-stable.yml"]
    dispatch = execute[True]["workflow_dispatch"]["inputs"]  # PyYAML reads `on` as True
    check("execute-release has two digest inputs and no promote_sha",
          {"base_digest", "nvidia_digest"} <= set(dispatch) and "promote_sha" not in dispatch)
    rollback_inputs = rollback[True]["workflow_dispatch"]["inputs"]
    check("rollback has per-flavor inputs and confirmation",
          {"base_digest", "nvidia_digest", "replace_both"} <= set(rollback_inputs)
          and "digest" not in rollback_inputs)

    with Harness(ROOT) as sim:
        scripts = []
        for name, workflow in workflows.items():
            for job in workflow["jobs"].values():
                for step in job["steps"]:
                    if "run" in step:
                        scripts.append((f"{name}:{step.get('name', 'step')}", step["run"]))
        for label, script in scripts:
            sim.script.write_text(script)
            result = subprocess.run(["bash", "-n", str(sim.script)], capture_output=True, text=True)
            check(f"bash -n {label}", result.returncode == 0, result.stderr)

        capture = step_run("execute-release.yml", "preflight", "Capture digests")
        promote = step_run("execute-release.yml", "promote", "Promote reviewed digests")
        restore = step_run("rollback-stable.yml", "rollback", "Restore stable tags")

        sim.state(BASE_OLD, NVIDIA_OLD, BASE_NEW, NVIDIA_NEW)
        rc, outputs, err = sim.run(capture, DRY_RUN="true")
        check("dry-run preflight captures both flavor digests",
              rc == 0 and outputs == {"base_digest": BASE_NEW, "nvidia_digest": NVIDIA_NEW}, err)

        # :testing has moved to NEW since review; reviewed digests are OLD.
        sim.state(BASE_NEW, NVIDIA_NEW, BASE_NEW, NVIDIA_NEW)
        rc, outputs, err = sim.run(capture, DRY_RUN="false",
                                   BASE_DIGEST=BASE_OLD, NVIDIA_DIGEST=NVIDIA_OLD)
        check("apply preflight keeps reviewed digests when :testing moved",
              rc == 0 and outputs == {"base_digest": BASE_OLD, "nvidia_digest": NVIDIA_OLD}, err)
        check("drift is reported", ":testing has moved" in sim.last_summary, sim.last_summary)

        rc, outputs, err = sim.run(capture, DRY_RUN="false", BASE_DIGEST=BASE_OLD)
        check("apply without both digests is rejected", rc != 0, err)

        rc, _, err = sim.run(promote, BASE_DIGEST=BASE_OLD, NVIDIA_DIGEST=MISSING)
        check("promote refuses a digest absent from the registry",
              rc != 0 and sim.copy_log.read_text() == "", err)

        rc, _, err = sim.run(promote, BASE_DIGEST=BASE_OLD, NVIDIA_DIGEST=NVIDIA_OLD)
        state = json.loads(sim.state_file.read_text())["tags"]
        copies = sim.copy_log.read_text().splitlines()
        check("promote copies each reviewed digest to its own tag",
              rc == 0
              and copies == [f"{BASE_OLD}->stable", f"{NVIDIA_OLD}->stable-nvidia"]
              and state["stable"] == BASE_OLD and state["stable-nvidia"] == NVIDIA_OLD,
              f"{err} {copies} {state}")

        create = next(s for s in execute["jobs"]["promote"]["steps"] if s.get("name") == "Create release")
        with_block = create["with"]
        variants = with_block["variants-json"]
        rendered = (variants.replace("${{ needs.preflight.outputs.base_digest }}", BASE_OLD)
                            .replace("${{ needs.preflight.outputs.nvidia_digest }}", NVIDIA_OLD))
        parsed = json.loads(rendered)
        check("release records both promoted digests",
              with_block["digest"] == "${{ needs.preflight.outputs.base_digest }}"
              and [(v["name"], v["tag"], v["digest"]) for v in parsed]
              == [("base", ":stable", BASE_OLD), ("nvidia", ":stable-nvidia", NVIDIA_OLD)])

        sim.state(BASE_OLD, NVIDIA_OLD, BASE_NEW, NVIDIA_NEW)
        rc, _, err = sim.run(restore, BASE_DIGEST=BASE_NEW, NVIDIA_DIGEST=NVIDIA_NEW,
                             REPLACE_BOTH="false")
        state = json.loads(sim.state_file.read_text())["tags"]
        check("rollback restores flavors independently",
              rc == 0 and state["stable"] == BASE_NEW and state["stable-nvidia"] == NVIDIA_NEW, err)

        sim.state(BASE_NEW, NVIDIA_NEW, BASE_OLD, NVIDIA_OLD)
        rc, _, err = sim.run(restore, BASE_DIGEST=BASE_OLD, REPLACE_BOTH="false")
        state = json.loads(sim.state_file.read_text())["tags"]
        check("single-digest rollback is refused without confirmation",
              rc != 0 and state["stable"] == BASE_NEW and state["stable-nvidia"] == NVIDIA_NEW
              and sim.copy_log.read_text() == "", err)

        rc, _, err = sim.run(restore, NVIDIA_DIGEST=NVIDIA_OLD, REPLACE_BOTH="false")
        state = json.loads(sim.state_file.read_text())["tags"]
        check("single NVIDIA digest is also refused",
              rc != 0 and state["stable-nvidia"] == NVIDIA_NEW, err)

        rc, _, err = sim.run(restore, BASE_DIGEST=BASE_OLD, REPLACE_BOTH="true")
        state = json.loads(sim.state_file.read_text())["tags"]
        check("confirmed single digest replaces both tags",
              rc == 0 and state["stable"] == BASE_OLD and state["stable-nvidia"] == BASE_OLD, err)

        sim.state(BASE_NEW, NVIDIA_NEW, BASE_OLD, NVIDIA_OLD)
        rc, _, err = sim.run(restore, BASE_DIGEST="not-a-digest", NVIDIA_DIGEST=NVIDIA_OLD,
                             REPLACE_BOTH="false")
        state = json.loads(sim.state_file.read_text())["tags"]
        check("invalid digest is rejected before any write",
              rc != 0 and state["stable"] == BASE_NEW and state["stable-nvidia"] == NVIDIA_NEW
              and sim.copy_log.read_text() == "", err)

        rc, _, err = sim.run(restore, BASE_DIGEST=MISSING, NVIDIA_DIGEST=NVIDIA_OLD,
                             REPLACE_BOTH="false")
        state = json.loads(sim.state_file.read_text())["tags"]
        check("digest absent from registry is rejected before any write",
              rc != 0 and state["stable"] == BASE_NEW and state["stable-nvidia"] == NVIDIA_NEW
              and sim.copy_log.read_text() == "", err)

        rc, _, err = sim.run(restore, REPLACE_BOTH="false")
        check("empty rollback is rejected", rc != 0, err)
    return 0


if __name__ == "__main__":
    sys.exit(main())
