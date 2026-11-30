# 01: Sections and the zerv flow job hook, with Python test and pre-commit

Status: resolved

Blocked by: None (can start immediately)

Spec: [zerv flow jobs and sections](../spec.md). ADR: [0011](../../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

**What to build:** a Python repo adds `ZervFlowGitHubActionsSpace` and its ci and cd workflows come out in banner-headed sections, with `test` and `pre-commit` under Test and Lint, declared by `PythonSpace` through the new hook. This is the tracer bullet: the types, the hook, section rendering and bakefile's own repo moving over.

- [x] The ci and cd templates render sections in the fixed order Versioning and Release, Test and Lint, Deployment with environment, Deployment without environment, Extra; each is a ruler banner, a `# (editable) <section>` marker and one editable block (`versioning`, `test_and_lint`, `deploy_env`, `deploy`, `extra`)
- [x] `_get_zerv_flow_jobs()` on `BaseSpace` returns an empty `ZervFlowJobs`; Spaces extend it through `super()` in place. Type shape as in the spec (`ZervFlowJobs` with `ci`, `cd`, `workflows`; `ZervFlowWorkflow` with one `ZervFlowSection` per section; `ZervFlowSection` with `jobs` and `shown`), exported from the GitHub Actions Spaces
- [x] A section renders when it has jobs in that workflow or `shown` is set; Versioning and Release always renders. Jobs render in declaration order, and base order does not change the output
- [x] Reusable workflow files in `ZervFlowJobs.workflows` are written only by the flow Space
- [x] A job name in two sections of one workflow raises `ManagedContentError` naming both; a command reports exit 2 with nothing written
- [x] `PythonSpace` declares `test` and `pre-commit` in ci and cd Test and Lint, with the test and pre-commit reusable workflows; a repo replaces or drops one by name
- [x] Syncing a repo on the previous layout drops its `space_jobs` and `jobs` blocks with a note; a section the repo edited that stops rendering drops with a note
- [x] Tests through the sync seam (composed test Bakebooks into a temporary project) and `TemplateSuite` expected files for the flow alone and with `PythonSpace`; rendered workflows pass pedantic jactionlint; block-name snapshots updated
- [x] bakefile's bakebook stops adding the test and pre-commit workflows by hand; its ci and cd move to the sections; `bake mc sync` and `bake lint` pass
- [x] Managed-content docs regain a zerv flow section (sections, the hook, hidden sections and `shown`, the edited-block cost); the Spaces page and the README link to it

## Comments

- The types live in `bakelib/spaces/base/_zerv_flow.py` (importing them from `bakelib.spaces.github_actions` inside `BaseSpace` is a cycle) and are re-exported from `bakelib.spaces.github_actions`. Their fields have empty defaults, so `ZervFlowJobs()` is the empty value.
- A job's text is the body under the job's key, at column 0; the flow writes `<name>:` and indents it, so the dict key is always the YAML key.
- Sections are inserted at a new `zerv_flow_sections` template hook in `ci.yml` and `cd.yml`, so the flow alone keeps `ci.yml.expected` and the flow with `PythonSpace` gets `@ZervFlowPythonSpace` expected files.
- The drop note is the engine's generic "editable block ... is no longer in the template" note, which now ends with "(git diff shows it)" for every managed file.
- Until 02, bakefile's bakebook still adds `publish.yml` by hand and keeps its publish and test-PyPI jobs in the `extra` block, shown in ci and cd.
- The clash check covers section job names only; versioning and gate names come with 03 and 04.
- Ticket 05 removed the shipped Python jobs from scope: `PythonSpace` declares no `test` or `pre-commit`, the hook moves to the flow Space, and bakefile's bakebook declares its own jobs.
