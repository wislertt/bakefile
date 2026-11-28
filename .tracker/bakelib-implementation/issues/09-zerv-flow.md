# 09: Zerv flow: stack Spaces plug jobs in by name

Status: ready-for-agent

Blocked by: 08

Spec: [bakelib restructure](../spec.md). Decided in: [Zerv flow Space](../../bakelib-restructure/issues/08-zerv-flow-space.md). Prior prototype (evidence only, never merged): branch `prototype/zerv-flow-jobs`.

**What to build:** a repo adopts the zerv flow by adding `ZervFlowGitHubActionsSpace`, and its stack Spaces' jobs appear in `ci.yml` and `cd.yml` with no `_get_managed_files` override.

- [ ] `ZervFlowGitHubActionsSpace` owns `ci.yml`, `cd.yml`, `semantic-pull-request.yml`, `.releaserc.mjs`
- [ ] Hook `_get_github_actions_jobs() -> set[str]` on `BaseSpace`, empty by default; `PythonSpace` adds `python-test`, `python-pre-commit`; `PythonLibSpace` adds `pypi-publish`; a repo drops one by subtracting it
- [ ] A catalog maps each name to its `ci.yml` job, its `cd.yml` job and its reusable workflow files (`test.yml`, `pre-commit.yml`, `publish.yml`); zerv wiring lives only there
- [ ] `space_jobs` becomes a template hook; selected jobs are inserted in catalog order through `insert()` (ADR 0007), each one whole editable block (`job_python_test`, `job_python_pre_commit`, `job_pypi_publish`); the repo's `jobs` block stays editable
- [ ] Reusable workflow files managed only for received names; an unknown name raises in `_get_managed_files`; without the flow, names do nothing
- [ ] Tests: both base orders render identical files; an app gets no `publish.yml`; a Rust-only Space gets an empty `space_jobs`; unknown name fails
- [ ] Expected files per combination; the template suite's `unused` list is empty
- [ ] Rendered files pass jactionlint pedantic
- [ ] bakefile's `bakefile.py` drops its `_get_managed_files` override; its `publish-test-pypi` job stays in its `jobs` block; `bake mc sync` leaves its workflows equivalent
- [ ] Glossary (**Zerv flow**, **Flow job**), docs-site page and README updated
