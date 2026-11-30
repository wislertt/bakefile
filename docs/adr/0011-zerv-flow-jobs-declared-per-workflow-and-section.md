---
status: accepted
---

# Zerv flow jobs are declared per workflow and section

`ZervFlowGitHubActionsSpace` writes `ci.yml` and `cd.yml`, and repos need to add their jobs (a Python repo's `test` and `pre-commit`, a library's `publish-pypi`, a company's deployments). The first attempt was a closed catalog of three named jobs that Spaces asked for by name: it fit only bakefile's own repo, a company Space could not add or swap a job, and the workflows lost the section banners every zerv repo uses.

## Decision

The repo's bakebook or a company Space declares jobs through `_get_zerv_flow_jobs() -> ZervFlowJobs` on `ZervFlowGitHubActionsSpace`, composed through `super()` like `_get_managed_files` and `_get_migrations`. The value is typed: `ZervFlowJobs` has `ci` and `cd`, each a `ZervFlowWorkflow` with one `ZervFlowSection` per fixed section (`versioning`, `test_and_lint`, `deploy_env`, `deploy`, `extra`). A section's `jobs` is an ordered list of `ZervFlowJob`, a frozen name and the job's YAML text, and the section renders it in list order. A later Space places, replaces or drops a job with ordinary list operations; `index(name)` on the section is the one lookup added, and it fails when the name is absent. The flow renders each section as a banner and one editable block, and leaves out a section with no jobs unless `shown` is set.

There is one mechanism for every job. Versioning is a section like the other four, shown by default, and the flow's own hook fills it from exported sets of jobs (pre-release for ci, the release set for cd). The gates on the `deploy-*` labels and on the `deploy` label are exported jobs that a declarer puts first in a ci deployment section; the flow adds none on its own. bakelib's own job text lives in plain YAML files next to the Space, outside `managed/`, and an exported reader splits such a file into jobs.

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
- **Section jobs as a dict of name to text** (the first build). Rejected: a new job can only go last, so a child Space cannot place a job between two of its parent's, and a gate added to a section that already has jobs lands after them. A list keeps the order the file shows, and a job carries its own name.
- **An `OrderedDict`, or our own collection with `add`, `replace`, `remove` and `move`.** Rejected: the first moves a key only to an end, and the second is four methods and their errors to do what a list already does.
- **A versioning template returned from `_get_zerv_versioning()`** (the first build, with a read-templates hook on `BaseSpace` so the template suite knew the file, and cd's versioning as fixed template text). Rejected: a second and a third mechanism next to the hook. Adding one job to the versioning section of ci and cd needed a custom template for ci and a hand edit for cd.
- **Gates the flow adds on its own** (the first build: a side table that put a gate first in each ci deployment section). Rejected: a rule outside the value a reader sees, and a repo could not drop, replace or move a gate the way it does any other job.
- **One editable block per job plus a trailing block per section.** Rejected for simplicity: one block per section. The cost is that a repo that edits a section's block stops receiving new defaults for the Space jobs in it.
- **Always render every section.** Rejected: repos without deployments would carry empty banners; `shown` covers a repo that wants an empty section's block.
