# Source updates

Pinned git refs live in `include/versions.yml`; elements reference them as
`%{variable}`. The weekly `auto-pins` workflow (and `workflow_dispatch`) runs
`python3 scripts/update-pins.py`, which resolves each upstream track and
rewrites the pins. Version and track changes are separate from the hash that
pins the download.

The script exits nonzero when a ref cannot be resolved or a tracked pin is
missing from `include/versions.yml`, and writes nothing on failure. `just track`
runs the same updater locally; `python3 scripts/update-pins.py --check` reports
stale pins with a nonzero exit and no write. Both need network access to the
upstream git remotes.

If anything changed, the workflow opens a PR against `testing` using the
`ADMIN_TOKEN` secret, because this repository does not allow the built-in
`GITHUB_TOKEN` to create pull requests. Reviewers must
check upstream changelogs before merging, because a pin change invalidates
BuildStream artifact keys and triggers rebuilds.

Renovate handles other dependency PRs from `renovate.json`. Its
`:semanticCommits` preset supplies the conventional commit titles for those PRs.

To check locally:

```sh
python3 scripts/update-pins.py --check
```

To apply updates locally:

```sh
just track
```

HTTP-delivered artifacts (Steam's launcher, Homebrew tarballs, Zig, Voxtype)
are not handled by this script; update their checksums by hand after verifying
the upstream signed manifest.
