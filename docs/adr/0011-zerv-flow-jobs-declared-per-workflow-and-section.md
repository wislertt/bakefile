---
status: accepted
---

# Zerv flow jobs are declared per workflow and section

`ZervFlowGitHubActionsSpace` writes `ci.yml` and `cd.yml`, and repos need to add their jobs (a Python repo's `test` and `pre-commit`, a library's `publish-pypi`, a company's deployments). The first attempt was a closed catalog of three named jobs that Spaces asked for by name: it fit only bakefile's own repo, a company Space could not add or swap a job, and the workflows lost the section banners every zerv repo uses.

## Decision

The repo's bakebook or a company Space declares jobs through `_get_zerv_flow_jobs() -> ZervFlowJobs` on `ZervFlowGitHubActionsSpace`, composed through `super()` like `_get_managed_files` and `_get_migrations`. The value is typed: `ZervFlowJobs` has `ci` and `cd`, each a `ZervFlowWorkflow` with one `ZervFlowSection` per fixed section (`test_and_lint`, `deploy_env`, `deploy`, `extra`), and each section maps job names to the job's YAML text. A later Space replaces or drops a job by name. The flow renders each section as a banner and one editable block, and leaves out a section with no jobs unless `shown` is set. The ci versioning section is a template a Space returns from `_get_zerv_versioning()`.

Stack Spaces stay neutral: `PythonSpace`, `PythonLibSpace` and the others know nothing about GitHub or the zerv flow, and declare no jobs. The hook lives on the flow Space, not on `BaseSpace`. A repo's bakebook or a company Space subclasses the flow and extends the hook through `super()`. Its jobs are zerv-aware YAML (`needs: zerv-versioning`, the pep440 version expression), which is fine because the class that writes them already chose the flow. Shipping stack jobs without breaking this is an open question, see `.tracker/backlog/zerv-flow-stack-jobs.md`.

For these jobs, this supersedes ADR 0007's "no removal by name": the hook is a declaration the flow reads, not a text `insert()`, so dropping a job by name is the point.

## Considered Options

- **A closed catalog of named jobs** (the first attempt). Rejected: a company Space cannot add or replace a job, and an unknown name is an error.
- **ADR 0007's `insert()` into `ci.yml` from each stack Space.** Rejected: `PythonSpace` does not inherit the flow, so its insert works only when the flow comes after it in the MRO.
- **Neutral jobs with placeholders the flow fills in.** Rejected: a placeholder language for one flow. The class that declares jobs has already chosen the flow, so it can refer to zerv directly. A second CI flow would revisit this.
- **Stack Spaces declare zerv-aware jobs** (`PythonSpace` declares `test` and `pre-commit`, `PythonLibSpace` declares `publish-pypi`). Rejected: a stack Space would know GitHub and the flow, and the hook would sit on `BaseSpace`.
- **Pairing Spaces per stack in the GitHub Actions package**, e.g. `ZervFlowPythonLibSpace`. Deferred: it needs one class per stack. Revisit with the backlog note on stack jobs.
- **A structured job body** (`{"uses": ..., "with": {...}}`). Rejected: it loses the pin comments Renovate and actions-up read, the `jactionlint ignore` lines and the permission notes, and needs a YAML writer that matches oxfmt.
- **Plain nested dicts** (`{"ci": {"deploy": {...}}}`). Rejected: a mistyped section name becomes a silent new section; dataclass attributes fail in `ty`.
- **One editable block per job plus a trailing block per section.** Rejected for simplicity: one block per section. The cost is that a repo that edits a section's block stops receiving new defaults for the Space jobs in it.
- **Always render every section.** Rejected: repos without deployments would carry empty banners; `shown` covers a repo that wants an empty section's block.
