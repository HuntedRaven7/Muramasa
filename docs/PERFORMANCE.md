# Chunked multi-runner builds (design)

Status: design only. Nothing here is implemented. This document lands no workflow, element, or pin change.

## Root cause

`image` builds `oci/muramasa.bst` — roughly 1,136 elements — on one runner (`.github/workflows/build.yml:61-64`). The in-step budget is 270m inside a 360m job limit (`docs/CACHE.md:56-60`). No run finishes, so the push step unsets `BST_CACHE_KEY` and publishes only a rolling per-flavor `-partial` archive (`.github/workflows/build.yml:284-291`, `scripts/bst-cache-oci.sh:21-24`). Every attempt restores a ~20 GB partial archive, rechecks thousands of element states, then times out. Serializing the whole graph on one runner is the bottleneck; a longer timeout only delays the same result.

Read-only research of the reference multi-runner design confirms the shape of the fix: bound the build *inside* the step, push cache on `if: always()`, and give each parallel slice its own cache tag. A job-level `timeout-minutes` kill discards work because the push step never runs.

## Target architecture

**Plan.** `plan` runs `bst show --deps all` against the remote FSDK caches (`project.conf:58-61`), removes satisfied elements, and writes a manifest splitting the remainder round-robin into slices plus a `core` holding elements needed by two or more slices. One owner per element; stable slice names keep tags valid across runs.

**Jobs.** `validate` → `plan` → `build-core` → `build-chunk` (matrix `chunk-0…chunk-7`) → `image`. Chunks are independent of each other; core runs first because chunk elements may depend on core artifacts. `build-core` and `build-chunk` call the same reusable `.github/workflows/build-chunk.yml` (`workflow_call`), so the bounded-step and push rules exist once.

**Shared cache rules.** Each slice writes only its own tag: `bst-${os}-${flavor}-core-${schema}-${hash}` and `bst-${os}-${flavor}-chunkN-${schema}-${hash}`, extending the existing per-flavor keys (`build.yml:113-116`). The exact key is published only on full slice success; a rolling `-partial` tag is published on `if: always()`. Chunk archives are deltas that exclude objects restored from core, so final assembly does not re-download core eight times. Other jobs pull only; the slice writer is sole publisher. `scripts/bst-cache-oci.sh` gains named-slice push/restore; `scripts/bst-local-cache.py` stays pull-only, keeping SHA-256 verification and HTTP Range resume (`:1-6`).

**Final assembly.** `image` stays in `build.yml` with its name unchanged. It pulls core and chunk archives, runs `bst build oci/muramasa.bst` (now mostly cached), then lint, rechunk, push and sign. Keeping the job ID and file preserves both the required checks (`docs/BRANCH_PROTECTION.md:22-26`) and the Fulcio identity regexp pinned to `build.yml` (`:262`).

**Failure and retry.** `timeout 270m` returning 124 is a checkpoint, not a failure. Push steps run `if: always()`; a failed slice gets `-partial` but never the exact key; `fail-fast: false` lets other slices finish. No retry loop that can exit 0 and mark a failed exact key green. Retry is idempotent: a later run re-plans from remote state and skips satisfied elements, converging across attempts.

## Flavor matrix and branch protection

Slice tags carry `matrix.flavor.name` and nvidia as today; one element graph still builds both flavors (`project.conf:27-33`). New jobs are not required checks; `image` remains the single gate for both flavors, so branch-protection payloads need no change. PR flow stays squash-merge with no direct pushes. `concurrency` currently cancels any in-progress `build-${ref}` run (`build.yml:13-15`); implementation should cancel only manual dispatches so queued push and merge-group attempts keep converging.

## Exact names proposed

Workflows: `build.yml` (existing), `build-chunk.yml` (new, reusable). Jobs: `validate`, `plan`, `build-core`, `build-chunk` (matrix `chunk-0…chunk-7`), `image`. Artifact: `chunk-plan`. Tags as above, plus rolling `…-partial`.

## Migration sequence (each step verifiable)

1. **Baseline.** Record `bst-local-cache.py list`: only `*-partial` tags; `build.yml:289` unsets the complete key. No code change.
2. **Expand.** Add `plan` only; `image` unchanged. Verify its manifest covers every element from `bst show --deps all` exactly once, with shared deps in core.
3. **One slice.** Add `build-core` and `build-chunk (chunk-0)` with distinct tags. Verify no tag collision and `image` still green on a PR.
4. **Ramp.** Eight slices. Verify all exact keys distinct, every planned element owned, and final-assembly cache hits rising.
5. **Migrate.** `image` consumes slice archives. Verify every element reports a cached state at the same pins (`build.yml:161-163`, `bst-local-cache.py states`), the image passes `just test-image`, and the signing identity is unchanged.
6. **Contract.** Only after a complete tag is published: retire the monolithic build path. Keep `-partial` fallback until a cold machine bootstraps green. Rollback is reverting that step's PR; mixed versions stay safe because old partial tags remain readable.

## Risks

- **Cache race:** two slices writing one tag. Single writer per tag and disjoint ownership prevent it; final assembly only reads.
- **Tag collisions:** a slice rename or omitted flavor reuses a key. Include flavor, schema, hash and slice id; a changed split costs one cold cache.
- **Runner disk:** eight ~20 GB archives plus CAS. Stream restore and decompress, delete archives after push, ship chunk deltas.
- **OCI layer size:** a single ~20 GB layer risks push failures. Split layers and monitor sizes with `bst-local-cache.py list` (`:53-69`).

## To implement

Extend both cache scripts for named and delta slice archives; add a plan generator and `build-chunk.yml`; rewire the `build.yml` jobs; update `docs/CACHE.md`; run `just validate` and `just test`; land via PR with required checks green. No new dependencies, elements or pins.
