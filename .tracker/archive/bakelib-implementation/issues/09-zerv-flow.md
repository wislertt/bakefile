# 09: Zerv flow: stack Spaces plug jobs in by name

Status: wontfix

Blocked by: 08

Spec: [bakelib restructure](../spec.md). Decided in: [Zerv flow Space](../../bakelib-restructure/issues/08-zerv-flow-space.md). Prior prototype (evidence only, never merged): branch `prototype/zerv-flow-jobs`.

**What to build:** a repo adopts the zerv flow by adding `ZervFlowGitHubActionsSpace`, and its stack Spaces' jobs appear in `ci.yml` and `cd.yml` with no `_get_managed_files` override.

- [x] `ZervFlowGitHubActionsSpace` owns `ci.yml`, `cd.yml`, `semantic-pull-request.yml`, `.releaserc.mjs`
- [x] Hook `_get_github_actions_jobs() -> set[str]` on `BaseSpace`, empty by default; `PythonSpace` adds `python-test`, `python-pre-commit`; `PythonLibSpace` adds `pypi-publish`; a repo drops one by subtracting it
- [x] A catalog maps each name to its `ci.yml` job, its `cd.yml` job and its reusable workflow files (`test.yml`, `pre-commit.yml`, `publish.yml`); zerv wiring lives only there
- [x] `space_jobs` becomes a template hook; selected jobs are inserted in catalog order through `insert()` (ADR 0007), each one whole editable block (`job_python_test`, `job_python_pre_commit`, `job_pypi_publish`); the repo's `jobs` block stays editable
- [x] Reusable workflow files managed only for received names; an unknown name raises in `_get_managed_files`; without the flow, names do nothing
- [x] Tests: both base orders render identical files; an app gets no `publish.yml`; a Rust-only Space gets an empty `space_jobs`; unknown name fails
- [x] Expected files per combination; the template suite's `unused` list is empty
- [x] Rendered files pass jactionlint pedantic
- [x] bakefile's `bakefile.py` drops its `_get_managed_files` override; its `publish-test-pypi` job stays in its `jobs` block; `bake mc sync` leaves its workflows equivalent
- [x] Glossary (**Zerv flow**, **Flow job**), docs-site page and README updated

## Comments

- 2026-11-28: The catalog is `FLOW_JOBS` in `src/bakelib/spaces/github_actions/flow_jobs.py`; Rust and Node entries go there. Catalog jobs that pass secrets carry `# jactionlint ignore=secrets-outside-env` above `secrets:` inside their editable block (ticket 08's approach), so a repo that moves to environments drops it per job.
- 2026-11-28: `space_jobs` is gone as an editable block, so a repo that upgrades gets a sync note that its `space_jobs` content is dropped (git keeps it); jobs the catalog does not cover move to the `jobs` block by hand. The upgrade path for downstream repos stays out of scope.
- 2026-11-28: `TemplateSuite` takes `spaces=[...]` for combinations defined in the test module; `test_templates.py` passes `ZervFlowPythonSpace` and `ZervFlowPythonLibSpace`, and `ReusableWorkflowsSpace`/`REUSABLE_WORKFLOWS` are removed.
- 2026-11-28 (review fix): The `pypi-publish` catalog entry carried bakefile's test-PyPI job into every library's `ci.yml`, against user story 65 and decision ticket 08. A flow job's `ci` or `cd` may now be `None` (no job in that workflow); `pypi-publish` adds only `publish-pypi` to `cd.yml`, with no hard-coded `python_version` (`publish.yml` skips `set-python-version` when the input is empty, so the repo's `.python-version` applies). bakefile's `publish-test-pypi` moved back into its `ci.yml` `jobs` block, and the stale `ci.yml@ZervFlowPythonLibSpace` expected files are deleted.
- 2026-11-29: Moved out of this spec by the maintainer: the closed `FLOW_JOBS` catalog fit only bakefile's own jobs, and the ci and cd workflows lost their section banners. The flow jobs (8fca81e, 18c88dd) are reverted on the integration branch: `ZervFlowGitHubActionsSpace` still owns `ci.yml`, `cd.yml`, `semantic-pull-request.yml` and `.releaserc.mjs` with `main`'s `space_jobs` and `jobs` blocks, and bakefile's `bakefile.py` adds `test.yml`, `pre-commit.yml` and `publish.yml` itself again. `publish.yml`'s `.python-version` fallback and `TemplateSuite(spaces=...)` stay. The redesign is [zerv-flow/spec.md](../../zerv-flow/spec.md).
