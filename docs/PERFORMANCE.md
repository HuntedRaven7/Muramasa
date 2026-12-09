# Chunked multi-runner builds

Status: implemented.

## Root cause

`image` built `oci/muramasa.bst`, roughly 1,136 elements, on one runner in `.github/workflows/build.yml`. The in-step budget was 270m inside a 360m job limit. No run finished, so the push step unset `BST_CACHE_KEY` and published only a rolling per-flavor `-partial` archive. Every attempt restored a ~20 GB partial archive, rechecked thousands of element states, then timed out. Serializing the whole graph on one runner was the bottleneck; a longer timeout only delayed the same result.

Bound the build inside the step, push cache on `if: always()`, and give each parallel slice its own cache tag. A job-level `timeout-minutes` kill discards work because the push step never runs.

## Target architecture

**Plan.** `plan` runs `bst show --deps all` against the remote FSDK caches in `project.conf`, removes satisfied elements, and writes a manifest splitting the remainder round robin into slices plus a `core` holding elements needed by two or more slices and every element whose owner would be another slice. One owner per element; stable slice names keep tags valid across runs.

**Jobs.** `validate` → `plan` → `build-core` → `build-chunk` (matrix `chunk-0` through `chunk-7`) → `image`. Chunks are independent of each other; core runs first because chunk elements may depend on core artifacts. `build-core` and `build-chunk` call the same reusable `.github/workflows/build-chunk.yml` (`workflow_call`), so the bounded-step and push rules exist once.

**Shared cache rules.** Each slice writes only its own tag: `bst-${os}-${flavor}-core-${schema}-${hash}` and `bst-${os}-${flavor}-chunkN-${schema}-${hash}`. The exact key is published only on full slice success; a rolling `-partial` tag is published on `if: always()`. Chunk archives are deltas that exclude objects restored from core, so final assembly does not re-download core eight times. Other jobs pull only; the slice writer is sole publisher. `scripts/bst-cache-oci.sh` has named-slice push and restore; `scripts/bst-local-cache.py` stays pull-only with SHA-256 verification and HTTP Range resume.

**Final assembly.** `image` stays in `build.yml` with its name unchanged. It pulls core and chunk archives, runs `bst build oci/muramasa.bst` (now mostly cached), then lint, rechunk, push and sign. Keeping the job ID and file preserves both the required checks in `docs/BRANCH_PROTECTION.md` and the Fulcio identity regexp pinned to `build.yml`.

**Failure and retry.** `timeout 270m` returning 124 is a checkpoint, not a failure. Push steps run `if: always()`; a failed slice gets `-partial` but never the exact key; `fail-fast: false` lets other slices finish. No retry loop that can exit 0 and mark a failed exact key green. Retry is idempotent: a later run re-plans from remote state and skips satisfied elements, converging across attempts.

## Flavor matrix and branch protection

Slice tags carry `matrix.flavor.name` and nvidia as today; one element graph still builds both flavors (`project.conf`). New jobs are not required checks; `image` remains the single gate for both flavors, so branch-protection payloads need no change. PR flow stays squash-merge with no direct pushes. `concurrency` cancels superseded PR and manual runs while queued push and merge-group attempts keep converging; otherwise a new PR head waits behind a stale head's long build.

## Exact names

Workflows: `build.yml` (existing), `build-chunk.yml` (new, reusable). Jobs: `validate`, `plan`, `build-core`, `build-chunk` (matrix `chunk-0` through `chunk-7`), `image`. Artifact: `chunk-plan`. Tags as above, plus rolling `-partial`.


## Risks

- **Cache race:** two slices writing one tag. Single writer per tag and disjoint ownership prevent it; final assembly only reads.
- **Tag collisions:** a slice rename or omitted flavor reuses a key. Include flavor, schema, hash and slice id; a changed split costs one cold cache.
- **Runner disk:** eight ~20 GB archives plus CAS. Stream restore and decompress, delete archives after push, ship chunk deltas.
- **OCI layer size:** a single large layer risks push failures. Split layers and monitor sizes with `bst-local-cache.py list`.
- **Source fetch race:** duplicate FSDK junction elements fetch one git cache path. Slice builds use `--fetchers 1`, trading fetch parallelism for a stable cold cache.

## Implementation

`scripts/chunk-plan.py` writes the manifest, `.github/workflows/build-chunk.yml`
runs both core and chunks, and `build.yml` sequences validate, plan, core, eight
chunks and image. `docs/CACHE.md` records the tag and delta rules.
`scripts/check_workflows.py` allows exactly the three slice job IDs as
non-gating contexts; `image` remains the required check for both flavors.
Focused tests cover shared and cross-slice dependencies landing in core, exact-once ownership,
stable slice names and the named-slice cache actions. Run `just validate`,
`just test` and `just check-workflows` before changing this path.
