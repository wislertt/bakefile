# Spec: zerv flow jobs and sections

Status: resolved

Decided in a grilling session on 2026-11-29 and rescoped the same day: stack Spaces stay neutral (ticket 05). ADR: [0011](../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md). Replaces the flow jobs of [bakelib-implementation ticket 09](../bakelib-implementation/issues/09-zerv-flow.md), reverted on `refactor/bakelib-restructure`; that code (8fca81e, 18c88dd) is evidence for this one.

## Problem Statement

`ZervFlowGitHubActionsSpace` writes the zerv flow's ci and cd workflows, but every job past versioning is hand-written in one editable block. A first attempt filled them from stack Spaces through a closed catalog of three named jobs, which fit only bakefile's own repo. As a bakefile user:

- A company Space cannot add or swap a job. The scbabacus repos call a company pre-commit workflow instead of bakelib's, and a job name the catalog did not know was an error.
- The managed workflows lost the ruler banners (Versioning and Release, Test and Lint, Deployment with environment, Deployment without environment) that all 15 of my zerv repos use, so generated jobs and my own run together with no clear separation.
- Every repo copies the deployment gates (the `deploy-*` labels check, the deploy label check) by hand.
- The ci versioning jobs come in a few shapes (with or without pre-releases, a different fallback schema per company, an extra job for monorepos), and the only way to pick one is editing YAML that then stops following bakelib.

## Solution

The ci and cd workflows are built from fixed, ordered sections, each under its banner and each one editable block. The repo's bakebook or a company Space declares **zerv flow jobs** per workflow and per section through one typed hook on the flow Space, composed through `super()`, replacing or dropping a job by name. Stack Spaces such as `PythonSpace` know nothing about GitHub or the flow and declare no jobs. A section with no jobs is left out unless the repo asks to show it. The ci versioning section is a shape a Space picks by returning a template, and a company Space can ship its own. Each deployment section in ci starts with its gate. bakefile's own repo dogfoods all of it.

## User Stories

### Sections

1. As a bakefile user, I want ci and cd split into sections in a fixed order (Versioning and Release, Test and Lint, Deployment with environment, Deployment without environment, Extra), so that the managed workflows read like my hand-written ones.
2. As a bakefile user, I want each section under a ruler banner (`# ====`, the title, `# ====`), so that I see at a glance where each part of the workflow starts.
3. As a bakefile user, I want a section with no jobs left out of the file, so that a repo without deployments carries no empty banners.
4. As a bakefile user, I want Versioning and Release always present, so that every repo gets zerv versioning.
5. As a bakefile user, I want an Extra section last, so that a job that fits no other section (such as a label gate for a minimal CI run) still sits under a banner.
6. As a bakefile user, I want each section to be one editable block marked `# (editable) <section>`, so that I add my own jobs next to the ones my Spaces declare without writing Python.
7. As a bakefile user, I want to show an empty section with one line in my bakebook, so that I get its block for my first job there.
8. As a bakefile user, I want to show a section in ci only or in cd only, so that a job that runs on pull requests but not on main gets its block where it runs.
9. As a bakefile user, I want my edits in a section's block kept across syncs, like any editable block, so that bakelib upgrades do not undo them.
10. As a bakefile user, I want a note when a section I edited stops rendering, so that I know its content was dropped and that git still has it.

### Declaring jobs

11. As a company Space author or a bakefile user, I want to declare jobs per workflow (ci, cd) and per section in one hook on the flow Space, extended through `super()` in my subclass of it, so that I add jobs the way I add managed files and Migrations.
12. As a Space author, I want the sections as typed attributes, so that a mistyped section fails in the type checker instead of becoming a silent new section.
13. As a Space author, I want a job to be its YAML text, so that pin comments, `jactionlint` ignores and permission notes survive as written.
14. As a Space author, I want jobs in a section to render in declaration order, parents first, so that the output does not depend on chance.
15. As a bakefile user, I want the same output whatever the order of my bakebook's bases, so that `class MyBakebook(ZervFlowGitHubActionsSpace, PythonLibSpace)` and the reverse write the same files, with the hook coming from the flow Space either way.
16. (Out of scope, ticket 05: stack Spaces declare no jobs.) As a Python repo maintainer, I want `PythonSpace` to declare `test` and `pre-commit` in the Test and Lint section of both ci and cd, so that a Python repo gets them by adding the flow.
17. (Out of scope, ticket 05.) As a Python library maintainer, I want `PythonLibSpace` to declare `publish-pypi` in cd's Deployment without environment, so that a release on main publishes to PyPI.
18. (Out of scope, ticket 05.) As a Python app maintainer, I want no publish job and no publish workflow when I use `PythonSpace` alone, so that an app does not publish.
19. As a company Space author or a bakefile user, I want to replace a job by name, so that my version replaces the one a parent Space declares.
20. As a company Space author, I want to add jobs bakelib does not know, so that company deployments plug in without a bakelib release.
21. As a bakefile user, I want to drop a job by name in my bakebook, so that I opt out of a job a Space declares.
22. As a company Space author or a bakefile user, I want to declare the reusable workflow files my jobs call, next to the jobs in the flow's hook, so that they are written when my jobs are.
23. As a bakefile user, I want those reusable workflow files written only by the flow Space, so that a repo without the flow gets no stray workflow files.
24. As a Space author, I want a job name used twice in one workflow (in two sections, or clashing with a versioning or gate job) to fail in my own CI, naming both places, so that GitHub never sees a duplicate job key.
25. As a Space author, I want my jobs to refer to zerv directly (`needs: zerv-versioning`, the zerv version outputs), so that a deploy job gets the release version without a placeholder language.

### Versioning

26. As a bakefile user, I want the ci versioning section to default to the pre-release shape (check the pre-release label, version with zerv, tag the pre-release), so that pull requests labelled `pre-release` get a tagged pre-release.
27. As a bakefile user without pre-releases, I want to pick the minimal shape (zerv versioning only) by returning it from one method in my bakebook, so that ci skips the pre-release jobs.
28. As a company Space author, I want to return my own versioning template, so that every company repo gets its fallback schema without editing.
29. As a bakefile user, I want the versioning section to stay an editable block, so that one-off variants (an extra job for monorepos, local workflow paths in the zerv repo) are edits I keep.
30. As a bakefile user, I want cd's versioning (semantic-release, zerv versioning, version prefix tags) to stay one fixed default block, so that the release on main is the same everywhere.

### Gates

31. As a bakefile user, I want Deployment with environment in ci to start with a gate that reads `deploy-*` labels, so that a deploy job runs only for the environments a pull request is labelled for.
32. As a bakefile user, I want Deployment without environment in ci to start with a gate on the `deploy` label, separate from the pre-release label, so that it works with the minimal versioning shape.
33. As a bakefile user, I want the gates inside the section's editable block, so that I can change a label.
34. As a Space author, I want my deployment jobs in ci to only `needs` the section's gate, so that I do not copy the gate into every job.
35. As a bakefile user, I want no gates in cd, so that deployments on main run on every release.

### Upgrade and bakefile's own repo

36. As a bakefile user upgrading from the layout with one `jobs` block, I want sync to drop the old blocks with a note, so that I move my jobs into the sections knowing git keeps the old content.
37. As a bakefile maintainer, I want bakefile's own bakebook to declare its test, pre-commit and publish jobs and their reusable workflow files through the flow's hook, so that the repo dogfoods it.
38. As a bakefile maintainer, I want bakefile's test-PyPI job in Deployment without environment in ci (shown by its bakebook) and in cd, so that it sits under the right banner.

### Docs and testing

39. As a bakefile user, I want the managed-content docs to explain the sections, the hook, the versioning shapes, the gates and the cost of editing a section's block, so that I adopt the flow without reading the source.
40. As a Space author, I want expected files for the flow alone, each versioning shape and the gates, checked by the template suite and by pedantic jactionlint, so that a change to the flow shows up in review.

## Implementation Decisions

### Types and the hook

- One hook on `ZervFlowGitHubActionsSpace`, `_get_zerv_flow_jobs()`, returns an empty value. A repo's bakebook or a company Space subclasses the flow, extends the hook through `super()` and changes the value in place, the same style as `_get_managed_files` and `_get_migrations`. `BaseSpace` has no such hook.
- The value is mutable dataclasses. Shape, from the grilling session:

    ```python
    @dataclass
    class ZervFlowSection:
        jobs: dict[str, str]  # job name -> the job's YAML text
        shown: bool = False  # render even with no jobs


    @dataclass
    class ZervFlowWorkflow:
        test_and_lint: ZervFlowSection
        deploy_env: ZervFlowSection
        deploy: ZervFlowSection
        extra: ZervFlowSection


    @dataclass
    class ZervFlowJobs:
        ci: ZervFlowWorkflow
        cd: ZervFlowWorkflow
        workflows: dict[str, ManagedFile]  # reusable workflow files by project path
    ```

- The types belong to the GitHub Actions Spaces and are exported from there. With the hook off `BaseSpace`, nothing in `bakelib.spaces.base` or the stack Spaces imports them.
- No catalog and no "unknown name" error: everything declared renders. Replacing or dropping is plain dict assignment or `del` by job name.
- Stack Spaces stay neutral: they know nothing about GitHub or the flow, and import nothing from `bakelib.spaces.github_actions`. Jobs declared through the hook are zerv-aware YAML, since the class that declares them already chose the flow (ADR 0011).
- Shipped jobs: none. No stack Space declares zerv flow jobs and bakelib ships no test, pre-commit or publish job; see Out of Scope.

### Rendering

- `ZervFlowGitHubActionsSpace` collects the value once and builds the ci and cd managed files from it.
- Section order is fixed: Versioning and Release, Test and Lint, Deployment with environment, Deployment without environment, Extra. A section renders when it has jobs in that workflow or `shown` is set; Versioning and Release always renders.
- A rendered section is the banner (rule, title, rule), the `# (editable) <section>` marker, and one editable block. Block names: `versioning`, `test_and_lint`, `deploy_env`, `deploy`, `extra`. They are `bake.lock` keys, guarded by the template suite's block-name snapshot.
- A block's default is the section's gate (ci deployment sections only), then its jobs in declaration order.
- The template engine has no conditionals, so the Space assembles section text before the engine reads it, through the existing template hook and `insert()` mechanism or by building the template text. Either way the result is an ordinary managed file.
- The reusable workflow files are added to the managed files only by the flow Space.
- A job name that appears twice in one workflow, or matches a versioning or gate job name, raises `ManagedContentError` naming both places; commands report it as exit 2 with nothing written (ADR 0007's rule).
- Accepted cost of one block per section: once a repo edits a section's block, it stops following new defaults there, including later changes to a Space's job in it. Pin bumps are unaffected, since they edit the file.
- A section whose block the repo edited and that no longer renders drops its content with a note.

### Versioning

- ci: `_get_zerv_versioning()` on the flow Space returns a `ManagedFile` whose text becomes the default of the `versioning` block. Shipped constants: `ZERV_PRE_RELEASE` (default: pre-release label check, zerv versioning with the label-switched schema, pre-release tag) and `ZERV_MINIMAL` (zerv versioning only). A company Space returns its own template.
- cd: versioning stays a fixed default in the cd template, one editable block.
- Variants without a shape of their own are block edits.

### Gates

- ci only. Deployment with environment starts with `check-deploy-env-labels` (zerv's labels-with-prefix workflow, prefix `deploy-`). Deployment without environment starts with `check-deploy-label` (zerv's label-and-branch workflow, label `deploy`). Jobs in the section declare `needs` on the gate.
- The no-environment gate no longer reuses the pre-release check. bakefile's ci test-PyPI job therefore moves from the `pre-release` label to `deploy`.

### Upgrade and bakefile's own repo

- The previous layout's `space_jobs` and `jobs` blocks are dropped on sync with a note. No Migration: bakefile is the only repo whose ci and cd are managed, and it moves by hand in the same change.
- bakefile's bakebook extends the flow's hook itself: it declares `test` and `pre-commit` in ci and cd Test and Lint and `publish-pypi` in cd Deployment without environment, with the three reusable workflow files in `ZervFlowJobs.workflows`. It shows Deployment without environment in ci and keeps its test-PyPI jobs in the `deploy` blocks.

### Glossary and docs

- **Zerv flow job** is in the glossary. Sections get no glossary term.
- The managed-content docs regain a zerv flow section; the Spaces page and the README link to it.

## Testing Decisions

- Good tests here check what a repo gets: the files sync writes and the errors a command reports. They do not inspect `ZervFlowJobs` or the section assembly directly.
- Seam 1, the Space's sync into a temporary project: a composed test Bakebook runs the managed sync and the test reads the written ci and cd workflows. Composed test Bakebooks declare their jobs through the flow's hook; no stack Space supplies jobs. Covers base order not changing output, hidden sections and `shown` (per workflow), replacing and dropping a job, the clash error, both versioning shapes and a custom one, gates present only in ci deployment sections, reusable workflows written only with the flow, and dropping an edited section with a note. Prior art: the ci/cd and workflow test classes in the managed-content tests, and the reverted flow-job tests (8fca81e) for the composed-Space pattern.
- Seam 2, `TemplateSuite`: expected files and block-name snapshots for the flow alone, a test Space for the minimal versioning shape and a test Space for the gates; no Python cases. Every rendered workflow passes pedantic jactionlint. Prior art: the template suite test module and its pedantic workflow check.
- No new seams.
- bakefile's own workflows are checked by its `bake mc sync` and `bake lint` in CI, not by a unit test.

## Out of Scope

- Stack jobs shipped by bakelib: `test` and `pre-commit` from `PythonSpace`, `publish-pypi` from `PythonLibSpace`, and their reusable workflow files. Stack Spaces must not know GitHub or the flow. How to ship such jobs another way is open in [the backlog note](../backlog/zerv-flow-stack-jobs.md).
- Zerv flow jobs for Rust, Node, Terraform or Docker (the hook allows them in a repo's bakebook or a company Space; none ships here).
- A cd versioning shape.
- Moving secrets to environments (the `secrets-outside-env` ignores stay in the job text).
- A Migration from the previous layout.
- Moving the 14 hand-written zerv repos onto the flow.
- A second CI flow, or neutral jobs that do not know zerv.

## Further Notes

Survey of the 15 local repos with both a ci and a cd workflow (2026-11-29): `scbabacus/{af-abc-dags, af-abc-platform, data-kit, dataflow-extension, gcp-landing-zone, glz-projects, python-logger, run-abc}` and `wislertt/{bakefile, dotfiles, example-zerv-flow, leetcode-py, portfolio, resume-as-code, zerv}`.

- Every repo uses the ruler banners. Versioning and Release and Test and Lint (two say "Test") are in all 15. Deployment with environment is in 7, with the `deploy-*` labels gate in ci. Deployment without environment, or plain "Deployment" in cd, is in 9.
- ci versioning: the pre-release shape in most; zerv versioning only in `portfolio` and `resume-as-code`; a `-post-dev-context` fallback schema in the scbabacus repos; an `affected-projects` job in `run-abc`; local workflow paths in `zerv`. cd versioning is identical in 8 of 14; the rest differ in pins or local paths.
- An Extra-like job: `example-zerv-flow`'s `ci-minimal-gate`.
- Only bakefile manages its ci and cd today. The scbabacus repos compose a company Space (`GlzPythonLibSpace`).
