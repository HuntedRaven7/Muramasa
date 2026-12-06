---
name: muramasa-release
description: Promote a tested Muramasa testing digest to the stable stream and cut a GitHub Release.
---

# Releasing

1. Confirm the candidate digests for both flavors are from successful `:testing`
   builds with passing scan, signing, and content assertions.
2. Run `just release` for the preflight report. It dispatches
   `execute-release.yml` in dry-run mode on `testing` and prints both digests.
3. Review the printed base and NVIDIA digests and the comparison with current
   `:stable`.
4. Run `just release --apply base_digest=sha256:... nvidia_digest=sha256:...`
   to promote those exact digests. Apply never re-resolves `:testing`.
5. Verify both flavors: `muramasa:stable` and `muramasa:stable-nvidia` point to
   the intended manifests.

Stable is always a promotion of an existing digest, never a rebuild. Roll back
each flavor independently with `rollback-stable.yml` (`base_digest` and/or
`nvidia_digest`); a single digest requires `replace_both=true` to write both
tags. There is no commit → digest mapping: recover by digest, not by SHA.
