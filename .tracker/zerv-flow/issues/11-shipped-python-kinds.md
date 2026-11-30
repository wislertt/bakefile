# 11: Shipped Python jobs and kinds

Status: ready-for-agent

Blocked by: 10

Spec: [zerv flow jobs and sections](../spec.md), stories 61 to 69, 71 and 72, and the sections "Shipped Python jobs and kinds" under Implementation Decisions and Testing Decisions. Background: [the backlog note](../../backlog/zerv-flow-stack-jobs.md).

**What to build:** a Python repo gets its flow by picking a kind. bakelib exports the `test`, `pre-commit` and `publish-pypi` jobs and two kinds built from them, a Python project and a Python library. A bakebook that sets `zerv_flow` to one of them gets ci and cd with those jobs and the reusable workflow files they call, with no job text of its own. bakefile's own bakebook does not change in this ticket, so the repo's rendered workflows stay as they are.

- [ ] Three jobs named `test`, `pre-commit` and `publish-pypi` are exported, with their text in a jobs file next to the other shipped jobs. The text is what bakefile's bakebook declares today, except the comment above `secrets:`, which now says to take the job over in the section's block
- [ ] A Python kind is exported: the base value plus `test` and `pre-commit` in Test and Lint of ci and cd, and the `test` and `pre-commit` reusable workflow files
- [ ] A Python library kind is exported: the Python kind plus `publish-pypi` in Deployment without environment of cd, and the `publish` reusable workflow file
- [ ] The reusable workflow files of each kind are reachable as an exported value, so a company kind built from the exported jobs lists them without naming bakelib's template package
- [ ] A bakebook that picks a kind and syncs gets ci, cd and the reusable workflows written, and a second sync writes nothing. A bakebook that picks nothing gets what it gets today
- [ ] A kind is changed in the hook like any other value (a gate added, `pre-commit` dropped, `test` replaced), and the exported kind is unchanged afterwards
- [ ] `PythonSpace` and `PythonLibSpace` are not touched and import nothing from the GitHub Actions Spaces
- [ ] Tests at the sync seam for both kinds, the change on top and the unchanged shared kind. Template suite expected files and block-name snapshots for both kinds, passing the format check, pedantic jactionlint, a second sync and the read back to defaults. The suite's test-only Space for the reusable workflows goes if the kinds cover every template it covered
- [ ] Docs: the managed-content page lists the shipped jobs and kinds and its Python library example picks the kind; the Spaces page and the bakebook README where they describe the flow's defaults. ADR 0011 records that stack jobs and kinds ship as values in the GitHub Actions Spaces and that pairing Spaces and stack detection were not needed
- [ ] Report, without changing it, whether the local calls written `$/.github/workflows/<name>.yml` are what the reusable workflow call needs or should read `./.github/workflows/<name>.yml` (spec, Further Notes)
- [ ] The repo is green: `bake mc sync` writes nothing, `bake lint` passes, the targeted tests pass

## Comments
