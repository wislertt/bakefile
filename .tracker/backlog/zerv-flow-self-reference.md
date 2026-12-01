# zerv flow: let zerv itself adopt ZervFlowGitHubActionsSpace

Status: needs-triage

Raised on 2026-11-30 from the zerv repo. Goal: zerv's own `ci.yml` and `cd.yml` come from `ZervFlowGitHubActionsSpace`, so the versioning jobs are the same template in zerv and in every repo that consumes zerv's shared workflows. zerv already uses `SecurityGitHubActionsSpace`, `RenovateSpace` and `MintlifySpace` (bakelib 0.0.93).

Update 2026-11-30: zerv has adopted the Space on bakelib 0.0.93 (zerv commit `7a22723`, branch `chore/use-mintlify-space`). The bakelib changes are staged in zerv's `bakelib_next/` as edited copies of bakelib's template files. What is left here is to copy them into bakelib and release.

## What bakelib needs

Copy each file from zerv's `bakelib_next/` over bakelib's file of the same path, then update the expected files in `tests/unit/bakelib/managed_content/expected/`:

- `managed/ci.yml`, `managed/cd.yml` → `src/bakelib/spaces/github_actions/managed/`. The whole `concurrency` block becomes an editable block named `concurrency`, default unchanged. zerv's ci needs `cancel-in-progress: false`: cancelling a run mid-flight strands the sandbox locks its lock tests seed. Concurrency depends on the repo in general (stateful CI, locks, deployments), so the block is editable, not one boolean, and a repo can keep a comment in it.
- `zerv_flow_jobs/cd-versioning.yml` → `src/bakelib/spaces/github_actions/zerv_flow_jobs/`. `create-version-prefix-tags` gets `needs: [semantic-release, zerv-versioning]` and `if: ${{ needs.semantic-release.outputs.new_release_published == 'true' }}`. Without the guard, the prefix tags are pushed even when no new release was published.

Keep the block name `concurrency`: zerv's stored value in `bake.lock` (`editable.concurrency`) carries over only if the name matches.

## Not a bakelib change

- **Self-repo calls.** zerv must call its own shared workflows at the commit under test with `uses: $/.github/workflows/<file>.yml` (GitHub self-repository syntax, runner 2.336.0+), not a released pin. The earlier proposal of a `zerv_flow_self` switch on the Space is dropped: only zerv needs it. zerv's `bakefile.py` rewrites the declared jobs with `_call_self_repo` before passing them in `zerv_flow`, and `$/` calls get no pin block.
- **`ZervFlowGitHubActionsSpace` subclass in `bakelib_next/zerv_flow.py`.** A temporary adapter that points the Space at the template copies, because bakelib hardcodes its own package as the template source. It is deleted, not upstreamed.

## Settled on the zerv side

- `semantic-pull-request`: renamed to `.yml` and the template accepted (`timeout-minutes: 5`, group `semantic-pull-request-...`).
- `.releaserc.mjs`: taken over, identical to the template.
- Section titles: zerv's jobs moved into the template's sections.
- Top-level `permissions`: template `contents: read` accepted; zerv's jobs keep their own.
- zerv's Rust plus maturin build matrix stays repo-owned; `ZERV_FLOW_PYTHON_LIB` does not fit it.

## Steps

1. bakelib: copy the three files, update the expected template outputs, then release.
2. zerv: follow the cleanup list in `bakelib_next/__init__.py` (bump bakefile, import from bakelib, delete `bakelib_next/` and its lint exclusions, `bake mc sync`, `bake lint`, check a CI run including `test-shared / lock-contract / contract`).
