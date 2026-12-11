# Chunked multi-runner builds

Status: implemented.

## Root cause

`image` built `oci/muramasa.bst`, roughly 1,136 elements, on one runner in `.github/workflows/build.yml`. The in-step budget was 270m inside a 360m job limit. No run finished, so the push step unset `BST_CACHE_KEY` and published only a rolling per-flavor `-partial` archive. Every attempt restored a ~20 GB partial archive, rechecked thousands of element states, then timed out. Serializing the whole graph on one runner was the bottleneck; a longer timeout only delayed the same result.

Bound the build inside the step, push cache on `if: always()`, and give each parallel slice its own cache tag. A job-level `timeout-minutes` kill discards work because the push step never runs.

## Target architecture

**Plan.** `plan` runs `bst show --deps all` against the remote FSDK caches in `project.conf`, removes satisfied elements, and writes a manifest splitting the remainder into slices plus a `core` holding elements needed by two or more slices and every element whose owner would be another slice. `data/build-times.json` records measured BuildStream build durations; the planner sorts by descending recorded seconds and assigns each element to the least-loaded chunk, so one slow element does not own a whole slice. Elements without a recorded duration weigh one second. One owner per element; stable slice names keep tags valid across runs.

**Jobs.** `validate` → `plan` → `build-core` → `build-chunk` (matrix `chunk-0` through `chunk-7`) → `image`. Chunks are independent of each other; core runs first because chunk elements may depend on core artifacts. `build-core` and `build-chunk` call the same reusable `.github/workflows/build-chunk.yml` (`workflow_call`), so the bounded-step and push rules exist once.

**Shared cache rules.** Each slice writes only its own tag: `bst-${os}-${flavor}-core-${schema}-${hash}` and `bst-${os}-${flavor}-chunkN-${schema}-${hash}`. The exact key is published only on full slice success; a rolling `-partial` tag is published on `if: always()`. Chunk archives are deltas that exclude objects restored from core, so final assembly does not re-download core eight times. Other jobs pull only; the slice writer is sole publisher. `scripts/bst-cache-oci.sh` has named-slice push and restore; `scripts/bst-local-cache.py` stays pull-only with SHA-256 verification and HTTP Range resume.

**Final assembly.** `image` stays in `build.yml` with its name unchanged. It pulls core and chunk archives, runs `bst build oci/muramasa.bst` (now mostly cached), then lint, rechunk, push and sign. Keeping the job ID and file preserves both the required checks in `docs/BRANCH_PROTECTION.md` and the Fulcio identity regexp pinned to `build.yml`.

**Failure and retry.** `timeout 270m` returning 124 is a checkpoint, not a failure. Push steps run `if: always()`; a failed slice gets `-partial` but never the exact key; `fail-fast: false` lets other slices finish. A slice whose exact GHCR key already exists is a cache hit: the reusable workflow checks the tag with `oras manifest fetch`, skips restore-core, build and save, and leaves the complete key untouched. No retry loop that can exit 0 and mark a failed exact key green. Retry is idempotent: a later run re-plans from remote state and skips satisfied elements, converging across attempts.

## Flavor matrix and branch protection

Slice tags carry `matrix.flavor.name` and nvidia as today; one element graph still builds both flavors (`project.conf`). New jobs are not required checks; `image` remains the single gate for both flavors, so branch-protection payloads need no change. PR flow stays squash-merge with no direct pushes. `concurrency` cancels superseded PR and manual runs while queued push and merge-group attempts keep converging; otherwise a new PR head waits behind a stale head's long build.

## Exact names

Workflows: `build.yml` (existing), `build-chunk.yml` (new, reusable). Jobs: `validate`, `plan`, `build-core`, `build-chunk` (matrix `chunk-0` through `chunk-7`), `image`. Artifact: `chunk-plan`. Tags as above, plus rolling `-partial`.

## Measured timings

`data/build-times.json` holds the longest final BuildStream `SUCCESS` elapsed
time observed per element in two base-flavor runs: build-core in run 48159413611
and image in run 48228195554. Together they cover 942 of the 1,135 unscheduled
elements and 81,070 seconds of element build time; the top 100 entries account
for 90.7% of that total. These are per-element build durations, not wall-clock
slice times. Refresh the file from a fresh CI log when pins change; stale
weights change ownership only, not correctness.

An offline replay of the base plan's 1,135 names with these weights cut the
worst recorded chunk load from 11,626 seconds to 10,162 seconds. That is a
planning estimate, not CI wall-clock time; the real plan still moves shared
dependencies into `core`.

## Risks

- **Cache race:** two slices writing one tag. Single writer per tag and disjoint ownership prevent it; final assembly only reads.
- **Tag collisions:** a slice rename or omitted flavor reuses a key. Include flavor, schema, hash and slice id; a changed split costs one cold cache.
- **Runner disk:** eight ~20 GB archives plus CAS. Stream restore and decompress, delete archives after push, ship chunk deltas.
- **OCI layer size:** a single large layer risks push failures. Split layers and monitor sizes with `bst-local-cache.py list`.
- **Source fetch race:** duplicate FSDK junction elements fetch one git cache path. Slice builds use `--fetchers 1`, trading fetch parallelism for a stable cold cache.
- **Stale timing data:** a pin change can move build cost between elements. Refresh `data/build-times.json` from a current log when changing the pin set.

## Implementation

`scripts/chunk-plan.py` writes the manifest using `data/build-times.json`, `.github/workflows/build-chunk.yml`
runs both core and chunks, and `build.yml` sequences validate, plan, core, eight
chunks and image. `docs/CACHE.md` records the tag and delta rules.
`scripts/check_workflows.py` allows exactly the three slice job IDs as
non-gating contexts; `image` remains the required check for both flavors.
Focused tests cover shared and cross-slice dependencies landing in core, exact-once ownership,
stable slice names, measured balancing, cache-hit gating and the named-slice cache actions.
`chunk-plan.py check-timeouts` runs in `validate` and fails when a job with a
270-minute soft budget has a hard timeout below 330 minutes. The PR estimate step writes
`bst show` and `bst artifact show` files and passes them to `scripts/estimate-build.py`,
so the PR comment also carries the alignment summary. Run `just validate`,
`just test` and `just check-workflows` before changing this path.
