# Cache

Muramasa uses three caches:

| Cache | URL | Direction |
| --- | --- | --- |
| GNOME build cache | `https://gbm.gnome.org:11003` | pull only |
| Bluefin cache | `https://cache.projectbluefin.io:11001` | pull only |
| Muramasa cache | `ghcr.io/huntedraven7/muramasa-cache` | pull + push |

The upstream caches are FSDK-based, so they contain reusable artifacts for our
junction even though Muramasa does not ship GNOME Shell. They are configured in
`project.conf` under both `artifacts` and `source-caches`.

Pulling from these caches means trusting two third parties to have built the
artifacts from exactly the pinned sources. BuildStream verifies artifact keys
against the local element and source definitions, so a mismatched or tampered
artifact is rejected rather than used. We still depend on GNOME and Bluefin
being available and honest about their cache contents; the pin set in
`include/versions.yml` is what anchors that trust.

## Why the Muramasa cache is in GHCR

GitHub Actions cache has a 10 GB per-repository cap. A full FSDK cache is much
larger and gets evicted, which makes every CI run cold. GHCR artifacts are free
and uncapped for public projects, so `scripts/bst-cache-oci.sh` moves the cache
directory as an OCI artifact. `oras` writes pushed layers as named files and
does not unpack tar layers, so the pull path explicitly unpacks the
`buildstream-cache.tar.zst` artifact into the cache directory. Without that
step the CAS stays empty and every build starts from scratch.

## Key scheme

`BST_CACHE_KEY` is derived from `BST_CACHE_SCHEMA` and the CI hash of
`project.conf`, `include/versions.yml` and `elements/freedesktop-sdk.bst`
(`hashFiles` in `build.yml`), not from the whole graph. The sources cache uses a
wider key covering `include/**/*.yml`, `elements/**/*.bst` and `patches/**/*`.
It is written only by a build that finishes inside the soft budget. Timed-out
checkpoints count as incomplete, even though their build step exits 0.
Incomplete builds publish two other tags:
`BST_CACHE_FALLBACK_KEY`, an immutable snapshot named for the run and attempt,
and `BST_CACHE_LATEST_KEY`, a rolling pointer to the newest snapshot. Pull
tries the exact key, then the rolling pointer, then this run's snapshot, so a
long build converges across attempts without a partial cache ever claiming to
be complete.

A complete archive carries a `.bst-cache-complete` marker in its cache
directory. The push path writes that marker only when `BST_CACHE_KEY` is set,
and the restore path refuses a complete-key archive that lacks it. A partial
snapshot never has the marker, so even a workflow bug that publishes a
checkpoint under the complete tag cannot poison later builds. Bumping
`BST_CACHE_SCHEMA` retires an entire complete namespace in one step: v2 drops
the tag that a pre-`0ed4f53` timed-out build published as complete, which made
later runs restore an incomplete CAS and time out again.

The build has a 270-minute soft budget inside the 360-minute job limit and
runs with `--builders 4 --max-jobs 4 --on-error quit` so a cold graph advances
faster. A `timeout` exit of 124 still saves a partial cache, but image export,
content checks and the registry push are skipped for that attempt; a green
build can therefore publish no image. There is no mid-build archive: writing a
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
variable would change every key and force a full rebuild. Both FSDK patch
queues from Dakota are applied for the same reason. Only the FSDK/GNOME Build
Meta portion of the graph can hit Bluefin's cache; Muramasa's own compositor,
tooling and shell elements are built locally and cached in GHCR.
Plugin junctions are pinned to Dakota's versions (`buildstream-plugins` 2.8.0
and `buildstream-plugins-community` 2.4.0) so GBM's plugin declarations resolve
with matching keys. `cache-clean.yml` prunes old cache tags.

## Build estimate

After restoring the per-flavor cache, the image job pipes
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

For a complete build, copy the exact key printed by the `Cache key` step of a
successful `build.yml` run (`bst-Linux-<flavor>-<schema>-<hashFiles>`):

```sh
BST_CACHE_REF=ghcr.io/huntedraven7/muramasa-cache \
BST_CACHE_KEY='bst-Linux-base-v2-<hashFiles>' \
just cache-pull
```

`git rev-parse HEAD` is not a cache key: CI never publishes a tag with that
value.
