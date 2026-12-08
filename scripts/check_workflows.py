#!/usr/bin/env python3
"""Offline consistency checks for CI workflow and branch-protection metadata.

No network, no Actions runtime and no PyYAML: workflow files are read as text
with a small indentation-aware reader, and the branch-protection payload is
parsed with ``json``. The checks cover the metadata that protects a slow build:

* every pull-request check context required on ``testing`` maps to a real job,
  with both flavors expanded from the build matrix;
* the base and nvidia flavors each push to their own tag;
* release and rollback promote a resolved digest; ``promote_sha`` may only be a
  preflight diagnostic hint, never a promotion source;
* every repository secret used by a workflow is documented.

Usage::

    check_workflows.py [--root DIR]

The default root is the repository containing this script. Exit status is 1 if
any invariant is broken, 0 otherwise.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ERRORS: list[str] = []

FLAVORS = {
    "base": {"nvidia": "false", "suffix": ""},
    "nvidia": {"nvidia": "true", "suffix": "-nvidia"},
}

# These build.yml jobs move cache slices; image stays the required gate.
NON_GATING_JOBS = ("plan", "build-core", "build-chunk")
SECRET_USE = re.compile(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)")
TAG_EXPR = re.compile(r"tag=([A-Za-z0-9_-]*)\$\{\{\s*matrix\.flavor\.suffix\s*\}\}")


def error(message: str) -> None:
    ERRORS.append(message)


def lines_of(path: Path) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        out.append((len(raw) - len(raw.lstrip(" ")), stripped))
    return out


def block(lines: list[tuple[int, str]], key: str, indent: int) -> list[tuple[int, str]]:
    for index, (level, text) in enumerate(lines):
        if level != indent or text != f"{key}:":
            continue
        end = index + 1
        while end < len(lines) and lines[end][0] > indent:
            end += 1
        return lines[index + 1 : end]
    return []


def keyed(lines: list[tuple[int, str]], indent: int) -> dict[str, tuple[str, list[tuple[int, str]]]]:
    out: dict[str, tuple[str, list[tuple[int, str]]]] = {}
    for index, (level, text) in enumerate(lines):
        if level != indent or not text.endswith(":"):
            continue
        key = text[:-1].strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            continue
        end = index + 1
        while end < len(lines) and lines[end][0] > indent:
            end += 1
        out[key] = (text, lines[index + 1 : end])
    return out


def job_blocks(lines: list[tuple[int, str]]) -> dict[str, tuple[str, list[tuple[int, str]]]]:
    return keyed(block(lines, "jobs", 0), 2)


def flavors_of(job_lines: list[tuple[int, str]]) -> list[dict[str, str]]:
    strategy = block(job_lines, "strategy", 4)
    matrix = block(strategy, "matrix", 6)
    flavor_lines = block(matrix, "flavor", 8)
    if not flavor_lines:
        return []
    items: list[dict[str, str]] = []
    item_indent = min(level for level, text in flavor_lines if text.startswith("- "))
    for level, text in flavor_lines:
        if level == item_indent and text.startswith("- "):
            items.append({})
            body = text[2:]
            if ":" in body:
                name, value = body.split(":", 1)
                items[-1][name.strip()] = value.strip().strip("\"'")
            continue
        if not items or level != item_indent + 2 or ":" not in text:
            continue
        name, value = text.split(":", 1)
        items[-1][name.strip()] = value.strip().strip("\"'")
    return items


def contexts_for_job(job_name: str, job_lines: list[tuple[int, str]]) -> set[str]:
    flavors = flavors_of(job_lines)
    if not flavors:
        return {job_name}
    contexts: set[str] = set()
    for flavor in flavors:
        values = [flavor.get("name", ""), flavor.get("nvidia", ""), flavor.get("suffix", "")]
        contexts.add(f"{job_name} ({', '.join(v for v in values if v)})")
    return contexts


def workflow_contexts(lines: list[tuple[int, str]]) -> set[str]:
    """Derive the check-run names GitHub publishes for a workflow's jobs."""
    triggers = keyed(block(lines, "on", 0), 2)
    if "pull_request" not in triggers and "pull_request_target" not in triggers:
        return set()
    contexts: set[str] = set()
    for job_name, (_head, job_lines) in job_blocks(lines).items():
        contexts |= contexts_for_job(job_name, job_lines)
    return contexts


def check_contexts(root: Path) -> set[str]:
    payload = json.loads((root / ".github/branch-protection/testing.json").read_text(encoding="utf-8"))
    checks = payload.get("required_status_checks")
    required = set(checks.get("contexts", [])) if checks else set()

    actual: set[str] = set()
    for path in sorted((root / ".github/workflows").glob("*.yml")):
        actual |= workflow_contexts(lines_of(path))
    # Only the three named slice jobs are exempt. Every other unrequired job
    # still fails the gate, so a new required check cannot be forgotten here.
    build = lines_of(root / ".github/workflows/build.yml")
    for job_name in NON_GATING_JOBS:
        entry = job_blocks(build).get(job_name)
        if entry is not None:
            actual -= contexts_for_job(job_name, entry[1])
    for context in sorted(required - actual):
        error(f"required context {context!r} has no matching pull-request workflow job")
    for context in sorted(actual - required):
        error(f"pull-request workflow job {context!r} is not required by testing.json")

    image_entry = job_blocks(build).get("image")
    if image_entry is None:
        error("build.yml is missing the 'image' job")
        return required
    image = image_entry[1]
    for name, expected in FLAVORS.items():
        match = [f for f in flavors_of(image) if f.get("name") == name]
        if len(match) != 1:
            error(f"build matrix must define exactly one {name!r} flavor")
            continue
        flavor = match[0]
        for field, value in expected.items():
            if flavor.get(field) != value:
                error(f"{name} flavor has {field}={flavor.get(field)!r}, expected {value!r}")
        context = f"image ({name}, {expected['nvidia']}"
        context += f", {expected['suffix']}" if expected["suffix"] else ""
        if context + ")" not in required:
            error(f"{name} flavor context {context + ')'!r} is not required by testing.json")
    return required


def check_flavor_tags(root: Path) -> None:
    build = lines_of(root / ".github/workflows/build.yml")
    image_entry = job_blocks(build).get("image")
    if image_entry is None:
        error("build.yml is missing the 'image' job")
        return
    image = image_entry[1]
    texts = [text for _level, text in image]
    expressions = [TAG_EXPR.search(text) for text in texts]
    matches = [match.group(1) for match in expressions if match]
    if len(matches) != 1:
        error("image job must publish exactly one tag expression based on matrix.flavor.suffix")
        return
    prefix = matches[0]
    if not any("steps.flavor.outputs.tag" in text for text in texts):
        error("image job does not read the per-flavor tag output in its push step")
    if not any('"docker://${IMAGE}:${TAG}"' in text for text in texts):
        error("image job does not push the image to its computed tag")

    tags = []
    for name, expected in FLAVORS.items():
        if any(f.get("name") == name for f in flavors_of(image)):
            tags.append(prefix + expected["suffix"])
    if len(set(tags)) != len(FLAVORS) or tags != [prefix + FLAVORS[n]["suffix"] for n in FLAVORS]:
        error(f"flavors do not resolve to distinct tags: {tags}")


DIGEST_INPUTS = ("base_digest", "nvidia_digest")
DIGEST_REF = re.compile(r"muramasa@\$\{[A-Za-z_][A-Za-z0-9_]*\}")
PROMOTION_FORMS = {
    "execute-release.yml": ("muramasa:stable", "muramasa:stable-nvidia", None),
    "rollback-stable.yml": ("muramasa:stable", "muramasa:stable-nvidia", None),
}


def promotes_both_flavors(texts: list[str], forms: tuple[str, str | None, str | None]) -> bool:
    joined = "\n".join(texts)
    base, explicit, suffix = forms
    if base not in joined:
        return False
    if explicit and explicit in joined:
        return True
    return suffix is not None and suffix in joined


def check_release_digest(root: Path) -> None:
    release_path = root / ".github/workflows/execute-release.yml"
    rollback_path = root / ".github/workflows/rollback-stable.yml"
    release = lines_of(release_path)
    rollback = lines_of(rollback_path)

    rollback_inputs = keyed(block(block(block(rollback, "on", 0), "workflow_dispatch", 2), "inputs", 4), 6)
    for name in DIGEST_INPUTS:
        digest_input = rollback_inputs.get(name)
        if digest_input is None:
            error(f"rollback-stable.yml must declare a '{name}' input")
            continue
        fields: dict[str, str] = {}
        for _level, text in digest_input[1]:
            if ":" in text:
                field, value = text.split(":", 1)
                fields[field.strip()] = value.strip().strip("\"'")
        if fields.get("type") != "string":
            error(f"rollback-stable.yml '{name}' input must be a string")
    rollback_jobs = job_blocks(rollback)
    rollback_body = [text for _level, text in rollback_jobs.get("rollback", ("", []))[1]]
    for name in DIGEST_INPUTS:
        if not any(f"{name.upper()}: ${{{{ inputs.{name} }}}}" in text for text in rollback_body):
            error(f"rollback job must promote the digest supplied by inputs.{name}")
    if (not any("skopeo copy" in text for text in rollback_body)
            or sum(len(DIGEST_REF.findall(text)) for text in rollback_body) < 2):
        error("rollback job must copy an immutable digest reference")

    release_jobs = job_blocks(release)
    preflight = [text for _level, text in release_jobs.get("preflight", ("", []))[1]]
    promote = [text for _level, text in release_jobs.get("promote", ("", []))[1]]
    for name in DIGEST_INPUTS:
        if not any(f"{name}: ${{{{ steps.capture.outputs.{name} }}}}" in text for text in preflight):
            error(f"execute-release.yml preflight must expose the resolved {name} as an output")
        if not any(f"{name.upper()}: ${{{{ needs.preflight.outputs.{name} }}}}" in text for text in promote):
            error(f"promote job must consume the {name} resolved by preflight")
    if (not any("skopeo copy" in text for text in promote)
            or sum(len(DIGEST_REF.findall(text)) for text in promote) < 2):
        error("promote job must copy an immutable digest reference")
    if not promotes_both_flavors(promote, PROMOTION_FORMS["execute-release.yml"]):
        error("promote job must promote both the base and nvidia stable tags")
    if not promotes_both_flavors(rollback_body, PROMOTION_FORMS["rollback-stable.yml"]):
        error("rollback job must promote both the base and nvidia stable tags")

    for workflow, jobs in ((release_path, release_jobs), (rollback_path, rollback_jobs)):
        for job_name, (_head, job_lines) in jobs.items():
            texts = [text for _level, text in job_lines]
            if any("inputs.promote_sha" in text for text in texts) and job_name != "preflight":
                error(f"{workflow.name}: promote_sha may only be a preflight recovery hint, used in {job_name!r}")
            if any("skopeo copy" in text and "promote_sha" in text for text in texts):
                error(f"{workflow.name}: a promote step must not use promote_sha")


def check_secrets(root: Path) -> None:
    docs = [root / "README.md", root / "AGENTS.md", *sorted((root / "docs").glob("*.md"))]
    declared = "\n".join(path.read_text(encoding="utf-8") for path in docs if path.exists())
    used = set()
    for path in sorted((root / ".github/workflows").glob("*.yml")):
        used |= set(SECRET_USE.findall(path.read_text(encoding="utf-8")))
    for name in sorted(used):
        if not re.search(rf"\b{re.escape(name)}\b", declared):
            error(f"secret {name!r} is used by a workflow but not declared in the repository docs")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT), help="repository root (default: this script's repository)")
    args = parser.parse_args()
    root = Path(args.root).resolve()

    check_contexts(root)
    check_flavor_tags(root)
    check_release_digest(root)
    check_secrets(root)

    if ERRORS:
        for message in ERRORS:
            print(f"ERROR: {message}", file=sys.stderr)
        print(f"check-workflows: {len(ERRORS)} error(s)", file=sys.stderr)
        return 1
    print("check-workflows: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
