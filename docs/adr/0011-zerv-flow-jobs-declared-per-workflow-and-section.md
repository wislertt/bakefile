# Zerv flow jobs are declared per workflow and section

`ZervFlowGitHubActionsSpace` writes `ci.yml` and `cd.yml`, and repos need to add their jobs (a Python repo's `test` and `lint`, a library's `publish-pypi`, a company's deployments).

## Decision

A kind of flow (a Python library, a company service) is one declared `ZervFlowJobs` value that a reader takes in top to bottom: `ci` and `cd`, each a `ZervFlowWorkflow` with one `ZervFlowSection` per fixed section, each section an ordered list of `ZervFlowJob` (a name, the job's YAML text and the GitHub labels the job reads), and `workflows`, the reusable workflow files its jobs call. A repo's bakebook or a company Space picks a kind with the class attribute `zerv_flow`; `ZERV_FLOW_BASE` is the default, so a repo that picks nothing gets only versioning. `_get_zerv_flow_jobs()` is the one hook, for a change on top of a picked kind: it returns a deep copy, and a subclass places, replaces or drops a job with ordinary list operations.

Every job has one owner. A declared job is fixed text that sync rewrites on every run, so a change in its Space always reaches the repo. A section ends in one editable block that holds only the repo's own jobs. Pins belong to the repo: everything after the `@` of a pinned `uses:` in a declared job is an inline editable block, so a Renovate or `actions-up` bump is kept and freezes nothing. A repo takes a declared job over by dropping it in the hook, syncing, and then writing it in the block.

There is one mechanism for every job: versioning is a section like the others, and the deploy-label gates are exported jobs a declarer puts first in a deployment section. Dropping a job by name is the point, because the value is a declaration the flow reads, not a text insert: this is the one exception to ADR 0006's "no removal by name" for template inserts.

Stack Spaces stay out of the flow: `PythonSpace`, `PythonLibSpace` and the others name no job or section of the zerv flow, though they may write a GitHub Actions step (ADR 0030); the hook that declares jobs lives on the flow Space, not on `BaseSpace`. The methods that declare GitHub labels and repository settings stay off `BaseSpace` too. They sit on a private base that only the flow Space and `GitHubSettingsSpace` extend. The flow does not extend `GitHubSettingsSpace` itself, since that would write `.github/settings.yml` in every flow repo. The jobs are zerv-aware YAML (`needs: zerv-versioning`), which is fine because the class that writes them already chose the flow. Stacks describe themselves through `BaseSpace` methods, and the flow builds the caller `test` and `lint` jobs from them (passing exactly the secrets of the selected CI steps): the one exception to fixed job text, and only where the job is the shipped `ZERV_TEST` or `ZERV_LINT`.

## Considered Options

- **A closed catalog of named jobs that Spaces ask for by name.** Rejected: a company Space cannot add or replace a job, and the workflows lose the section banners every zerv repo uses.
- **`insert()` into `ci.yml` from each stack Space.** Rejected: `PythonSpace` does not inherit the flow, so its insert works only when the flow comes after it in the MRO.
- **Neutral jobs with placeholders the flow fills in.** Rejected: a placeholder language for one flow. A second CI flow would revisit this.
- **Stack Spaces declare zerv-aware jobs.** Rejected: a stack Space would know the flow's jobs, and the hook would sit on `BaseSpace`.
- **A pairing Space per stack (`ZervFlowPythonLibSpace`), or a flow that detects the stack.** Rejected: once a kind is one value, shipping a stack's flow is shipping a value. A pairing Space adds a class per stack, and detection puts a list of stacks in the flow that a company stack cannot join without a bakelib release.
- **A structured job body** (`{"uses": ..., "with": {...}}`). Rejected: it loses the pin comments Renovate and `actions-up` read, the `jactionlint ignore` lines and the permission notes.
- **Plain nested dicts.** Rejected: a mistyped section name becomes a silent new section; dataclass attributes fail in `ty`.
- **Section jobs as a dict of name to text.** Rejected: a new job can only go last, so a child Space cannot place a job between two of its parent's.
- **Our own collection with `add`, `replace`, `remove` and `move`.** Rejected: four methods and their errors to do what a list already does.
- **A flow built only by hooks, or by functions that fill a value.** Rejected: the flow is known only by running them, so there is no kind to read, name and pick.
- **A Space class per kind.** Rejected: kinds do not combine without more classes.
- **A shared value handed out as is.** Rejected: its lists are mutable, so one bakebook could change another's flow.
- **Gates the flow adds on its own.** Rejected: a rule outside the value a reader sees, and a repo could not drop or move a gate like any other job.
- **Declared jobs as the default of one editable block per section, or one block per job.** Rejected: the first edit in a block, often a pin bump, silently froze every declared job in it, and sync reported nothing.
- **Comparing blocks without their pins in the engine.** Rejected: a new entry kind in `bake.lock` for one flow.
- **Always render every section.** Rejected: repos without deployments would carry empty banners; `shown` covers a repo that wants an empty section's block.
