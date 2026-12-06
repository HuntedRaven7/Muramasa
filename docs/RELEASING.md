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
   assertions for **both** flavors.
2. `just release` — dry run; dispatches `execute-release.yml` in preflight mode
   and prints the current digests of `:testing`, `:testing-nvidia`, `:stable`
   and `:stable-nvidia` in the run summary.
3. Record the two reviewed digests from that summary. A build landing after the
   review does not change them.
4. `just release --apply base_digest=sha256:... nvidia_digest=sha256:...` —
   dispatches `execute-release.yml` on `testing` with those exact digests.
   Apply requires both and fails if either is missing from the registry; it
   never re-resolves `:testing` at apply time. If `:testing` has moved since
   the review, the summary says so and the reviewed digests are promoted.
5. Both flavors are promoted together to `:stable` and `:stable-nvidia`.
   Verify with:
   ```sh
   skopeo inspect docker://ghcr.io/huntedraven7/muramasa:stable
   skopeo inspect docker://ghcr.io/huntedraven7/muramasa:stable-nvidia
   ```

The GitHub Release records both promoted digests in its variant table.

## Recovery

The build workflow does not record a commit → digest mapping: it pushes only
`:testing` and `:testing-nvidia`, and writes the digest to the build run's
output and log. To recover a particular build, take its digest from that run
(or from the registry) and pass the digest itself; there is no `sha=` recovery
input.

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
runs the release workflow simulation (`tests/test_release_workflows.py`);
CI's `validate` job runs it too (with PyYAML 6.0.2 installed by the workflow;
`just test` needs PyYAML on the host).

Release notes are generated from Conventional Commits with `git-cliff`
(`cliff.toml`), and include SBOM and provenance links from the signing step.
