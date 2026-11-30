# Zerv flow stack jobs: notes for a later spec

Status: needs-triage

Moved out of the [zerv flow spec](../zerv-flow/spec.md) on 2026-11-29 by [ticket 05](../zerv-flow/issues/05-stack-spaces-neutral.md). See [ADR 0011](../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

## The question

Can bakelib ship stack jobs for the zerv flow (`test` and `pre-commit` for a Python repo, `publish-pypi` for a Python library, with their reusable workflow files) while stack Spaces stay neutral? A stack Space must not know GitHub or the flow. Today each repo's bakebook or company Space declares these jobs itself through the flow's `_get_zerv_flow_jobs()` hook.

The first build had `PythonSpace` and `PythonLibSpace` declare the jobs, with the hook on `BaseSpace`. It worked, but tied stack Spaces to GitHub and the flow. That code is on `zerv-flow/03-deployment-gates` (tickets 01 and 02), as evidence for the next attempt.

## Options

- **Pairing Spaces per stack in the GitHub Actions package**, e.g. `ZervFlowPythonSpace` and `ZervFlowPythonLibSpace`. Each subclasses the flow and the stack Space and declares the stack's jobs. Stack Spaces stay neutral. The cost is one class per stack, and per company stack. Deferred in ADR 0011.
- **The flow detects the stack** (for example, checks whether the bakebook is a `PythonLibSpace`) and adds its jobs. Rejected-leaning: the flow would hold a list of stacks, and a company stack could not plug in without a bakelib release.

## Templates without a Space

bakelib still ships the `test.yml`, `pre-commit.yml` and `publish.yml` templates in `bakelib.spaces.github_actions`, but no bakelib Space writes them: only bakefile's own bakebook (through `ZervFlowJobs.workflows`) and a test-only Space in the template suite (`ReusableWorkflowsSpace`) do. Decide with the stack-jobs question whether they stay in bakelib or move into bakefile's repo.
