# zerv flow: let zerv itself adopt ZervFlowGitHubActionsSpace

Status: needs-triage

Raised on 2026-11-30 from the zerv repo. Goal: zerv's own `ci.yml` and `cd.yml` come from `ZervFlowGitHubActionsSpace`, so the versioning jobs are the same template in zerv and in every repo that consumes zerv's shared workflows. zerv already uses `SecurityGitHubActionsSpace`, `RenovateSpace` and `MintlifySpace` (bakelib 0.0.93).

## Blockers in bakelib

1. **Pins cannot reference the same repo.** `_with_pin_blocks` renders `uses: wislertt/zerv/.github/workflows/<file>.yml@{% editable pin_... %}<ref>{% endeditable %}`. Only the ref is editable. zerv must call its own shared workflows at the commit under test with `uses: $/.github/workflows/<file>.yml` (GitHub self-repository syntax, runner 2.336.0+), or CI tests a released zerv instead of the change. Proposal: a switch on the Space (for example a `zerv_flow_self: ClassVar[bool]`) that renders declared jobs calling `wislertt/zerv` as `$/...` with no pin block.
2. **`ci.yml` concurrency is fixed.** The template has `cancel-in-progress: true`. zerv needs `false`: cancelling a run mid-flight strands the sandbox locks its lock tests seed. Proposal: make `cancel-in-progress` (or the whole `concurrency` block) editable in `managed/ci.yml`.

## Differences to settle before zerv switches

- `cd.yml` `create-version-prefix-tags`: zerv has `needs: [semantic-release, zerv-versioning]` and `if: ${{ needs.semantic-release.outputs.new_release_published == 'true' }}`; `cd-versioning.yml` has neither. Without the guard, the prefix tags are pushed even when no new release was published. Likely fix: add the guard to the template.
- `semantic-pull-request`: zerv's file is `.github/workflows/semantic-pull-request.yaml` (template path is `.yml`), `timeout-minutes: 10` (template `5`), concurrency group `${{ github.workflow }}-...` (template `semantic-pull-request-...`). Rename and accept the template on the zerv side.
- `.releaserc.mjs`: identical to the template already.
- Section titles: zerv uses "Versioning and Release", "Test and Lint", "Deployment"; the template uses "Versioning", "Checks", "Deployment with environment", "Deployment without environment", "Extra". zerv moves its jobs into the template's sections.
- `ci` and `cd` top-level `permissions`: zerv has `{}`, the template `contents: read`. Every zerv job sets its own, so the template value works.

## Shape of zerv after the change

`MyBakebook` adds `ZervFlowGitHubActionsSpace` with the self switch on and the base versioning sections declared (`ZERV_FLOW_BASE`). Its own jobs go in the editable section blocks: `test`, `pre-commit`, `build-bin`, `test-shared` (Checks); `check-deploy-env-labels`, `test-shared-global-lock`, `test-shared-service-lock` (Deployment with environment); `release-bin`, `publish-test-pypi`, `publish-pypi`, `publish-crates`, `publish-crates-dry-run` (Deployment without environment). zerv's Rust plus maturin build matrix stays repo-owned; `ZERV_FLOW_PYTHON_LIB` does not fit it.

## Steps

1. bakelib: self switch and editable `ci` concurrency, with template tests, then release.
2. zerv: bump bakefile, add the Space, `bake mc sync --force`, move jobs into the blocks, check `bake lint` and a full CI run (including `test-shared / lock-contract / contract`).
