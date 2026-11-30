# 11: Shipped Python jobs and kinds

Status: resolved

Blocked by: 10

Spec: [zerv flow jobs and sections](../spec.md), stories 61 to 69, 71 and 72, and the sections "Shipped Python jobs and kinds" under Implementation Decisions and Testing Decisions. Background: the backlog note on zerv flow stack jobs (deleted in ticket 12).

**What to build:** a Python repo gets its flow by picking a kind. bakelib exports the `test`, `pre-commit` and `publish-pypi` jobs and two kinds built from them, a Python project and a Python library. A bakebook that sets `zerv_flow` to one of them gets ci and cd with those jobs and the reusable workflow files they call, with no job text of its own. bakefile's own bakebook does not change in this ticket, so the repo's rendered workflows stay as they are.

- [x] Three jobs named `test`, `pre-commit` and `publish-pypi` are exported, with their text in a jobs file next to the other shipped jobs. The text is what bakefile's bakebook declares today, except the comment above `secrets:`, which now says to take the job over in the section's block
- [x] A Python kind is exported: the base value plus `test` and `pre-commit` in Test and Lint of ci and cd, and the `test` and `pre-commit` reusable workflow files
- [x] A Python library kind is exported: the Python kind plus `publish-pypi` in Deployment without environment of cd, and the `publish` reusable workflow file
- [x] The reusable workflow files of each kind are reachable as an exported value, so a company kind built from the exported jobs lists them without naming bakelib's template package
- [x] A bakebook that picks a kind and syncs gets ci, cd and the reusable workflows written, and a second sync writes nothing. A bakebook that picks nothing gets what it gets today
- [x] A kind is changed in the hook like any other value (a gate added, `pre-commit` dropped, `test` replaced), and the exported kind is unchanged afterwards
- [x] `PythonSpace` and `PythonLibSpace` are not touched and import nothing from the GitHub Actions Spaces
- [x] Tests at the sync seam for both kinds, the change on top and the unchanged shared kind. Template suite expected files and block-name snapshots for both kinds, passing the format check, pedantic jactionlint, a second sync and the read back to defaults. The suite's test-only Space for the reusable workflows goes if the kinds cover every template it covered
- [x] Docs: the managed-content page lists the shipped jobs and kinds and its Python library example picks the kind; the Spaces page and the bakebook README where they describe the flow's defaults. ADR 0011 records that stack jobs and kinds ship as values in the GitHub Actions Spaces and that pairing Spaces and stack detection were not needed
- [x] Report, without changing it, whether the local calls written `$/.github/workflows/<name>.yml` are what the reusable workflow call needs or should read `./.github/workflows/<name>.yml` (spec, Further Notes)
- [x] The repo is green: `bake mc sync` writes nothing, `bake lint` passes, the targeted tests pass

## Comments

- The names are the spec's proposed ones: `ZERV_TEST`, `ZERV_PRE_COMMIT`, `ZERV_PUBLISH_PYPI`, `ZERV_FLOW_PYTHON` and `ZERV_FLOW_PYTHON_LIB`. The reusable workflow files of each kind are `ZERV_PYTHON_WORKFLOWS` (`test.yml`, `pre-commit.yml`) and `ZERV_PYTHON_LIB_WORKFLOWS` (those plus `publish.yml`), each a dict of project path to `ManagedFile`. The job text is `src/bakelib/spaces/github_actions/zerv_flow_jobs/python.yml`.
- The secrets comment now reads `# repository secrets; to use an environment, take this job over in the section's block and drop the ignore`. Ticket 12 will show this line in bakefile's ci and cd.
- New next to the kinds: `ZervFlowJobs` stores a copy of the `workflows` dict it is given, as a section copies its list, so a company kind written `workflows=ZERV_PYTHON_WORKFLOWS` does not share the dict with the shipped kind.
- Sync seam: `TestShippedPythonKinds` in `test_zerv_flow.py`. Template suite: the test-only `ReusableWorkflowsSpace` is gone, replaced by `ZervFlowPythonSpace` and `ZervFlowPythonLibSpace`, which each pick a kind and between them write all three reusable workflows. They are siblings, so each has its own ci and cd expected files; the two ci files are the same text.
- `bakefile.py`, the rendered workflows, `bake.lock`, `PythonSpace` and `PythonLibSpace` are untouched. The backlog note stays until ticket 12; ADR 0011 no longer points at it.
- `$/` versus `./` (report only, nothing changed). `$/.github/workflows/<name>.yml` is right for these jobs and should stay.
    - GitHub's "Reuse workflows" page lists both forms for a reusable workflow in the same repository and calls `$/` the recommended one. With either, the called workflow comes from the same commit as the caller. A `$/` reference takes no `@ref`.
    - jactionlint 2.7.0 with the pedantic profile, which `bake lint` and the template suite run, reports `./` under the rule `self-repository` (info, and the suite runs with `--strict-exit`) and accepts `$/`. The default profile accepts both. Checked on a two-file probe outside the repo.
    - The cost: the same docs page says `$/` is not available in GitHub Enterprise Server. A company on GHES would have to replace the three jobs with `./` text and ignore or relax the `self-repository` rule. Whether bakelib should offer that is the user's call.
    - Not checked: a runner version floor for reusable workflow calls. The runner release notes name `$/` for actions (v2.336.0), not for reusable workflows, and the docs page gives no version. bakefile's own ci and cd have used `$/` since e01050a.
