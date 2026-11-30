# 05: Stack Spaces stay neutral, the hook moves to the flow Space

Status: resolved

Blocked by: 03, 04

Spec: [zerv flow jobs and sections](../spec.md). ADR: [0011](../../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

**What to build:** stack Spaces know nothing about GitHub or the zerv flow. `PythonSpace` and `PythonLibSpace` stop declaring jobs, and `_get_zerv_flow_jobs()` lives on `ZervFlowGitHubActionsSpace`. bakefile's own bakebook declares its jobs itself through the hook. Sections, banners, `shown`, the clash check, versioning shapes, gates and `ZervFlowJobs.workflows` stay as built.

- [x] `PythonSpace` no longer declares `test` and `pre-commit`, and `PythonLibSpace` no longer declares `publish-pypi`; their job texts and reusable workflow entries go
- [x] `_get_zerv_flow_jobs()` moves off `BaseSpace` onto `ZervFlowGitHubActionsSpace`, with any type import it needs; the types can move into the GitHub Actions package now that no cycle forces them into `bakelib.spaces.base`
- [x] bakefile's bakebook extends the hook through `super()`: `test` and `pre-commit` in ci and cd Test and Lint, `publish-pypi` in cd Deployment without environment, and the three reusable workflow files in `ZervFlowJobs.workflows`; it keeps its test-PyPI jobs; `bake mc sync` and `bake lint` pass
- [x] The template suite drops its Python cases (`ZervFlowPythonSpace`, `ZervFlowPythonLibSpace`) and their expected files; the flow alone, minimal shape and gates test Spaces remain
- [x] Tests through the sync seam use test bakebooks that declare jobs through the flow's hook instead of stack Spaces
- [x] Docs drop the shipped-jobs parts: managed-content, the Spaces page, the README, the bakebook README hooks table (the hook now belongs to the flow Space), and the glossary if it mentions stack Spaces declaring jobs
- [x] The Python Spaces import nothing from `bakelib.spaces.github_actions`

## Comments

- The types and the hook live in `bakelib/spaces/github_actions/zerv_flow.py`; `bakelib/spaces/base/_zerv_flow.py` is gone.
- The template suite keeps the flow alone, minimal shape and gates Spaces, and adds `ReusableWorkflowsSpace(ZervFlowGitHubActionsSpace)`, which declares only `test.yml`, `pre-commit.yml` and `publish.yml` in `ZervFlowJobs.workflows`: no bakelib Space writes these templates any more, and without it "no Space writes it" fails. Their expected files are unchanged.
- bakefile's `ci.yml`, `cd.yml` and `bake.lock` are byte-identical after `bake mc sync`; its job texts moved verbatim from the Python Spaces into `bakefile.py`.
- The README needed no change: it links to the zerv flow docs without naming shipped jobs.
- Review fixes on `zerv-flow/review-fixes`:
    - The job name clash check runs on the blocks as sync writes them, so a job the repo added by hand to `versioning` or a deployment block counts. It is a per-path check that `ManagedContent` runs on each file's editable blocks during the sync plan; a clash is a plan error (exit 2, nothing written).
    - A versioning template with editable block tags, or with no job key at column 0, raises `ManagedContentError`; the docs state the format.
    - A `ZervFlowJobs.workflows` path a Space already manages (such as `ci.yml` or `.releaserc.mjs`) raises `ManagedContentError`.
    - ci and cd come from a per-workflow spec (`ZervFlowWorkflowSpec`: path, name, versioning, gates); gates are `ZervFlowGate`.
    - `_get_read_templates()` on `BaseSpace` lists templates a Space reads rather than writes; the flow lists its versioning shape and `TemplateSuite` reads the hook instead of `_get_zerv_versioning()`.
    - Test cleanups in the flow, template suite and managed-content tests; tracker notes in 02 and 03 corrected.
