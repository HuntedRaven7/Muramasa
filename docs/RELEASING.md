# Releasing

Stable is a **digest promotion**, never a rebuild. Development happens on
`testing`; `stable` is a pointer to a digest that already passed CI on
`testing`.

## Streams

| Branch | Image tags | Purpose |
| --- | --- | --- |
| `testing` | `:testing`, `:testing-nvidia` | Daily builds |
| `stable` | `:stable`, `:stable-nvidia` | Promoted releases |

There is no `next` branch. `testing` is the primary/default branch;
`stable` is the promotion branch — a released digest is never rebuilt.

## Procedure

1. Pick successful `:testing` builds with passing scan, signing and content
   assertions for **both** flavors at the **same commit** on `testing`. The
   promotion gate below rechecks that binding at apply time.
2. `just release` — dry run; dispatches `execute-release.yml` in preflight mode
   and prints the current digests of `:testing`, `:testing-nvidia`, `:stable`
   and `:stable-nvidia` in the run summary.
3. Record the two reviewed digests from that summary. A build landing after the
   review does not change them.
4. `just release --apply base_digest=sha256:... nvidia_digest=sha256:...` —
   dispatches `execute-release.yml` on `testing` with those exact digests.
   Apply requires both, fails if either is missing from the registry, and
   passes only when the same-SHA promotion gate below succeeds. It never
   re-resolves `:testing` at apply time. If `:testing` has moved since the
   review, the summary says so and the reviewed digests are promoted.
5. Both flavors are promoted together to `:stable` and `:stable-nvidia`.
   Verify with:
   ```sh
   skopeo inspect docker://ghcr.io/huntedraven7/muramasa:stable
   skopeo inspect docker://ghcr.io/huntedraven7/muramasa:stable-nvidia
   ```

The GitHub Release records both promoted digests in its variant table.

## Promotion gate

`just release --apply` runs the gate before any tag moves. Each supplied digest
must carry a verified SLSA v1 provenance attestation from `build.yml` on
`testing`, and both attestations must name the **same** git commit. That commit
must be reachable from `testing`, and both required image checks,
`image (base, false)` and `image (nvidia, true, -nvidia)`, must be successful at
that commit. A missing attestation, a mismatched commit, a commit outside
`testing` or a failed check stops the run before promotion.

The gate proves which commit produced each digest and that CI reported both
flavor checks green at that commit. It does **not** prove that the images pass
`just verify` again at apply time, that they boot or install on real hardware,
that a later scan finds no new vulnerability, or that a workflow with write
access could not forge the provenance fields it writes. It does not rebuild
either flavor, and it never pushes the `stable` git branch. Promotion only
copies the immutable digests to the `:stable` OCI tags.

## Verification

`just verify <tag|sha256:digest>` checks both flavors of a candidate before it
is trusted. It requires `cosign`, `oras`, `gh` and `python3`, plus GHCR and
GitHub credentials. For each image it checks:

- a keyless cosign signature whose OIDC identity matches the `build.yml`
  workflow on `testing` (the GitHub owner is kept in its original mixed case;
  only the registry path is lowercased),
- an attached SBOM referrer with artifact type `application/vnd.spdx+json`,
- a GitHub attestation with the default SLSA v1 provenance predicate for this
  repository.

Any missing proof fails the command with a `FAIL:` line naming the check.
`rollback-stable.yml` verifies each supplied flavor digest at its own image
before it moves either `:stable` tag, so a failed check leaves both tags
untouched. A digest passed with `replace_both=true` is verified once against
its own flavor; the same manifest is then copied to both tags.

The signing action skips the GitHub **SBOM attestation** when the generated
SBOM exceeds 16 MB (the attestation API limit). The SBOM is still attached via
ORAS and signed as a referrer, so `just verify` still passes; it does not require
a separate SBOM attestation.

The promotion gate reuses the same `gh attestation verify` identity check as
`just verify`, but does not repeat its signature, SBOM or attestation checks
at apply time. Run `just verify <digest>` when that extra proof is needed.

## Recovery

The build workflow does not publish a commit-named image tag: it pushes only
`:testing` and `:testing-nvidia`, and writes the digest to the build run's
output and log. Its SLSA provenance records the source commit for each digest;
the promotion gate reads that mapping. To recover a particular build, take its
digest from that run (or from the registry) and pass the digest itself; there
is no `sha=` recovery input.

`rollback-stable.yml` restores each flavor independently with the reviewed
known-good digests:

```sh
# Restore only the base flavor
gh workflow run rollback-stable.yml --ref testing -f base_digest=sha256:...
# Restore only the NVIDIA flavor
gh workflow run rollback-stable.yml --ref testing -f nvidia_digest=sha256:...
# Restore both
gh workflow run rollback-stable.yml --ref testing \
  -f base_digest=sha256:... -f nvidia_digest=sha256:...
```

Each digest is checked against the registry before any tag is written. A
single digest is rejected unless the operator explicitly confirms replacing
both tags with it:

```sh
gh workflow run rollback-stable.yml --ref testing \
  -f base_digest=sha256:... -f replace_both=true
```

Never delete tags; GHCR cleanup handles old untagged manifests. `just test`
runs the release workflow simulation (`tests/test_release_workflows.py`),
including the same-SHA gate and its mutable-source self-test. CI's `validate`
job runs it too with PyYAML 6.0.2 installed by the workflow. `just test` needs
PyYAML on the host.

Release notes are generated from Conventional Commits with `git-cliff`
(`cliff.toml`), and include SBOM and provenance links from the signing step.
