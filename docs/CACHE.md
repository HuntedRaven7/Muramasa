# Cache

Muramasa uses three caches:

| Cache | URL | Direction |
| --- | --- | --- |
| GNOME build cache | `https://gbm.gnome.org:11003` | pull only |
| Bluefin cache | `https://cache.projectbluefin.io:11001` | pull only |
| Muramasa cache | `ghcr.io/huntedraven7/muramasa-cache` | pull + push |

The upstream caches are FSDK-based, so they contain reusable artifacts for our
junction even though Muramasa does not ship GNOME Shell. `project.conf` lists
them for the top-level project, and `buildstream-ci.conf` lists them as
pull-only servers for CI jobs. A project's `project.conf` remotes do not reach
junction elements, so the CI file is what lets Dakota's artifacts be reused.
The GHCR cache is an OCI archive of the local CAS, not a BuildStream cache
server. `scripts/bst-cache-oci.sh` restores it into `/root/.cache/buildstream`.

Pulling from GNOME and Bluefin means trusting two third parties to have built
the artifacts from exactly the pinned sources. BuildStream verifies artifact
keys against the local element and source definitions, so a mismatched or
tampered artifact is rejected rather than used. We still depend on GNOME and
Bluefin being available and honest about their cache contents; the pin set in
`include/versions.yml` is what anchors that trust.

## Why the Muramasa cache is in GHCR

GitHub Actions cache has a 10 GB per-repository cap. A full FSDK cache is much
larger and gets evicted, which makes every CI run cold. GHCR artifacts are free
and uncapped for public projects, so `scripts/bst-cache-oci.sh` moves the cache
directory as an OCI artifact. `oras` writes pushed layers as named files and
does not unpack tar layers, so the pull path explicitly unpacks the
`buildstream-cache.tar.zst` artifact into the cache directory. Without that
step the CAS stays empty and every build starts from scratch.

`BST_CACHE_KEY` is derived from `BST_CACHE_SCHEMA` and the CI hash of
`project.conf`, `include/versions.yml` and `elements/freedesktop-sdk.bst`
(`hashFiles` in `build.yml`), not from the whole graph. Slice keys append the
slice id: `bst-${os}-${flavor}-${slice}-${schema}-${hash}`, where `${slice}` is
`core` or `chunk-0` through `chunk-7`. The sources cache uses a wider key
covering `include/**/*.yml`, `elements/**/*.bst` and `patches/**/*`. Slice jobs
only restore that sources cache; the `image` job is the sole writer, so parallel
slices do not race to save the same key.

A slice publishes its exact key only when its build finishes inside the soft
budget. A failed or timed-out slice publishes two other tags:
`BST_CACHE_FALLBACK_KEY`, an immutable snapshot named for the run, slice and
attempt, and `BST_CACHE_LATEST_KEY`, a rolling pointer to the newest partial
snapshot for that slice. Pull tries the exact key, then the rolling pointer,
then this run's snapshot, so a long build converges across attempts without a
partial cache ever claiming to be complete. The `image` job pulls slices but
publishes none.

A complete archive carries a `.bst-cache-complete` marker in its cache
directory. The push path writes that marker only when the slice succeeded
inside its budget, and the restore path refuses a complete-key archive that
lacks it. A partial snapshot never has the marker. Bumping
`BST_CACHE_SCHEMA` retires an entire complete namespace in one step: v2 drops
the tag that a pre-`0ed4f53` timed-out build published as complete.

Each slice build has a 270-minute soft budget inside a 360-minute job and runs
with `--builders 4 --max-jobs 4 --on-error quit` so a cold graph advances
faster. A `timeout` exit of 124 still saves a partial slice cache, but the
slice does not publish its exact key. The assembly job is bounded the same way,
skips image export and push on timeout, and never archives the CAS. Writing a
large tar while GCC fills the CAS exhausted runner disk. Sources are kept in a
separate GitHub Actions cache and excluded from the GHCR CAS archive.

Before archiving, CI stops any leftover `bst2` container and checks that at
least 1 GiB of disk is free. The archive excludes volatile scratch state
(`sources/*`, `casserver-*.sock`, `cas/tmp/*`, `cas/staging/*` and `tmp/*`),
which is recreated on restore. Transient files that disappear mid-read are
ignored. Each push logs the source size, archive size and destination tag. The
archive uses a relative path because `oras` rejects
absolute paths. The FSDK junction mirrors Dakota's boolean `x86_64_v3`
conditional so artifact keys match the upstream caches; passing a string
variable would change every key and force a full rebuild. Dakota's
`patches/freedesktop-sdk-dakota` queue is still applied for the same reason.
The old `patches/freedesktop-sdk/0001-project.conf-Add-GNOME-CAS-servers.patch`
is removed. It changed the junction's `project.conf` and its cache keys.
`buildstream-ci.conf` now declares those cache servers for junction elements.
Only the FSDK/GNOME Build Meta portion of the graph can hit Bluefin's cache;
Muramasa's own compositor, tooling and shell elements are built locally and
cached in GHCR.
Every other patch in a junction queue must match Dakota's green commit, because
a local patch changes cache keys. Dakota's commit
`96f2055dbfc6a1081aa35789291348755b2b84ce` has only
`0003-initramfs-boot-modules.patch` and `0006-drop-sushi.patch` in its GNOME
Build Meta queue. It sets `recc: passthrough` as a junction option instead of
patching `project.conf`.
Plugin junctions are pinned to Dakota's versions (`buildstream-plugins` 2.8.0
and `buildstream-plugins-community` 2.4.0) so GBM's plugin declarations resolve
with matching keys. `cache-clean.yml` prunes old cache tags.

## Slice archives

`plan` in `build.yml` writes `chunk-plan-<flavor>.json` into the `chunk-plan`
artifact. `scripts/chunk-plan.py` reads `bst show --deps all`, drops cached and
available elements, then gives every remaining element one owner. Elements used
by two or more slices go to `core` together with their dependencies. The rest
are assigned round robin to `chunk-0` through `chunk-7`.

`build-core` and `build-chunk` call `.github/workflows/build-chunk.yml`. A
chunk restores core before its own tag. `scripts/bst-cache-oci.sh pull-slice`
records restored core paths in `BST_CACHE_DELTA_FROM`, and `push-slice` excludes
those paths, so a chunk archive holds only objects the core archive lacks. The
save step runs `if: always()`. Only a slice that succeeded inside the soft
budget publishes its exact key.

`image` downloads the plan, pulls the legacy per-flavor fallback, then pulls
core and each chunk in order. `scripts/bst-local-cache.py` stays pull-only:
`bootstrap` accepts several named slice tags, verifies SHA-256 against the
manifest digest, resumes downloads with HTTP Range, and can record verified
members with `--delta-from=PATH`.

## Build estimate

After restoring the slice archives, the image job pipes
`bst show --deps all --format '%{name}||%{state}'` through
`bst-local-cache.py states --summary` to append cached-vs-needed counts and the
list of elements still to build to the job summary. `just cache-status` prints
the same counts locally. The estimate is informational; it does not change the
cache key or the soft-budget behavior.

## Local use

```sh
# Newest partial snapshot; works without knowing a complete key.
just bootstrap-cache
```

For slices, pass every tag in restore order. `--delta-from=PATH` records
verified archive members so `bst-cache-oci.sh push-slice` can omit core objects:

```sh
python3 scripts/bst-local-cache.py bootstrap \
  'bst-Linux-base-core-v2-<hash>' 'bst-Linux-base-chunk-0-v2-<hash>' \
  --delta-from=/tmp/slice-objects.txt
```

For a complete build, copy the exact key printed by the `Cache key` step of a
successful `build.yml` run (`bst-Linux-<flavor>-<schema>-<hashFiles>`):

```sh
BST_CACHE_REF=ghcr.io/huntedraven7/muramasa-cache \
BST_CACHE_KEY='bst-Linux-base-v2-<hashFiles>' \
just cache-pull
```

`git rev-parse HEAD` is not a cache key: CI never publishes a tag with that
value.
