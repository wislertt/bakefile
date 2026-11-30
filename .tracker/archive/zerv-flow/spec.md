# Spec: zerv flow jobs and sections

Status: ready-for-agent

Before starting, read the "How to proceed" section of [the plan](plan.md): it holds the ticket order and the commit rules.

Rewritten on 2026-11-30 after a review of the first build (tickets 01 to 05, resolved, on `zerv-flow` at f93af80). This text is the whole target. [The plan](plan.md) holds the evidence, the rejected options and the work breakdown, and tickets 06 onward build the difference between the first build and this spec.

Extended on 2026-11-30, after tickets 06 to 10 were resolved (on `zerv-flow` at 2b9dde0): bakelib now ships the Python jobs and two Python kinds. This reverses the first Out of Scope item of the rewrite and takes the backlog note on zerv flow stack jobs (deleted in ticket 12). Stories 61 to 72 and the sections named "Shipped Python jobs and kinds" are the addition, built by tickets 11 and 12.

First decided in a grilling session on 2026-11-29. ADR: [0011](../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md). Replaces the flow jobs of [bakelib-implementation ticket 09](../bakelib-implementation/issues/09-zerv-flow.md).

## Problem Statement

`ZervFlowGitHubActionsSpace` writes the zerv flow's ci and cd workflows. The first build lets a bakebook or a company Space declare jobs per section, but as a bakefile user I still hit these:

- A job is declared four different ways. Section jobs are a dict in a hook, ci versioning is a template behind its own method, the gates are a side table, and cd versioning is fixed text. I have to learn each one, and only the first lets me add, replace or drop a job.
- A section silently stops following my Spaces. Declared jobs are the default of the section's editable block, so the first edit in that block (my own job, or a pin bump by Renovate or `actions-up`) freezes every declared job in it, and sync reports nothing. The 14 repos that pin zerv's shared workflows carry four versions, so this happens in every repo at its first bump. It already happens in bakefile's own repo.
- I cannot put a job where it should read. A new job can only go last in its section, so a child Space cannot place a job between two of its parent's, and a gate added to a section that already has jobs lands after them.
- I cannot see what a flow looks like. A repo's flow is the result of hooks that change a value step by step, so there is nothing to read top to bottom, and no way to name a kind of flow (a Python library, a Rust library, a Python app) and pick it.
- I cannot change when ci and cd run without detaching the file. Six company repos declare `workflow_dispatch` inputs in cd.
- The pins in job text I write myself never move. bakelib's own job text is bumped by bakefile's `bake update`, but a job defined in my library or bakebook keeps its first SHA until I edit it by hand.
- A Python repo writes the same jobs again. bakelib ships the reusable `test`, `pre-commit` and `publish` workflows as templates, but no job that calls them and nothing that writes them, so every Python bakebook repeats the same three job texts and the same list of workflow files. bakefile's own bakebook does.

## Solution

One model for every job, written as a value I can read.

- A workflow has five sections in a fixed order, versioning included, and a section has an ordered list of named jobs. Versioning jobs and gates are ordinary jobs that bakelib exports.
- A kind of flow is one declared `ZervFlowJobs` value, built from job values. A repo or a company Space picks one with a class attribute, and a small change on top is ordinary list use in one hook.
- Every job has one owner. A declared job is fixed text that follows its Space on every sync. A section ends in an editable block that holds only the repo's own jobs. The ref of each pinned `uses:` in a declared job is its own inline editable block, so a pin bump is kept and freezes nothing.
- The triggers of ci and cd are an editable block.
- Job text can live in plain YAML files, and `bake update` bumps the pins in the job sources a Space lists.
- bakelib ships the jobs a Python repo needs and two ready kinds, a Python project and a Python library. A Python repo picks one with the class attribute and writes no job text.

## User Stories

### Sections

1. As a bakefile user, I want ci and cd split into sections in a fixed order (Versioning and Release, Test and Lint, Deployment with environment, Deployment without environment, Extra), so that the managed workflows read like my hand-written ones.
2. As a bakefile user, I want each section under a ruler banner (`# ====`, the title, `# ====`), so that I see at a glance where each part of the workflow starts.
3. As a bakefile user, I want a section with no jobs left out of the file, so that a repo without deployments carries no empty banners.
4. As a bakefile user, I want Versioning and Release shown by default, so that every repo gets zerv versioning and keeps the section's block when it writes its own versioning jobs.
5. As a bakefile user, I want an Extra section last, so that a job that fits no other section still sits under a banner.
6. As a bakefile user, I want to show an empty section, in ci only, in cd only or in both, so that I get its block for my first job where that job runs.

### Jobs as an ordered list

7. As a Space author, I want a job to be a name and its YAML text, so that pin comments, `jactionlint` ignores and permission notes survive as written.
8. As a Space author, I want a section's jobs to be a list that renders in list order, so that the order I read in Python is the order in the workflow file.
9. As a Space author, I want to put a job first, last or between two jobs a parent Space declared, so that a gate reads first and a related job sits next to the one it belongs with.
10. As a Space author, I want to replace a parent's job in place, so that my version keeps the position of the one it replaces.
11. As a bakefile user, I want to drop a job a Space declares, so that I opt out of it.
12. As a Space author, I want looking up a job that is not there to fail, naming the section and the job, so that I hear on the next sync when a parent renames or drops the job I anchor on.
13. As a Space author, I want a job name used twice in one section to fail, naming the section and the job, so that a list cannot produce a duplicate job key.
14. As a Space author, I want a shipped job to be unchangeable in place, so that one Space cannot alter a job for another.
15. As a Space author, I want my jobs to refer to zerv directly (`needs: zerv-versioning`, the zerv version outputs), so that a deploy job gets the release version without a placeholder language.

### A kind of flow as one value

16. As a company Space author, I want to write a kind of flow as one `ZervFlowJobs` value that lists each workflow's sections and their jobs, so that I read the whole flow top to bottom in one place.
17. As a bakefile user, I want to pick a kind of flow with one class attribute on my bakebook, so that I write no method for the common case.
18. As a company Space author, I want my Space to set the kind for every repo that uses it, so that company repos get the company flow by composing the Space.
19. As a bakefile user, I want a repo that sets nothing to get the two default versioning sets and no other job, so that the flow alone behaves as it does today.
20. As a Space author, I want to build kinds from shared job values and shared lists of jobs, so that a Python library and a Python app reuse the same test and lint jobs.
21. As a Space author, I want a job that needs arguments to come from a function that returns a job, so that a kind still reads as one value.
22. As a bakefile user, I want to change the picked kind in one hook, with a copy that is mine to change, so that one more job or one dropped job does not mean writing a new kind.
23. As a Space author, I want the hook to extend through `super()`, so that a child Space adds to what its parent declared.
24. As a Space author, I want a kind I share to be safe from changes by the repos that use it, so that one bakebook cannot alter the flow of another.
25. As a bakefile user, I want the same output whatever the order of my bakebook's bases, so that the flow does not depend on chance.
26. As a Space author, I want the sections as typed attributes, so that a mistyped section fails in the type checker instead of becoming a silent new section.
27. As a company Space author or a bakefile user, I want to declare the reusable workflow files my jobs call in the same value, so that they are written when my jobs are.
28. As a bakefile user, I want those reusable workflow files written only by the flow Space, and never over a file another Space manages, so that a repo without the flow gets no stray workflow files.

### Versioning

29. As a bakefile user, I want ci's versioning section to default to the pre-release set (check the pre-release label, version with zerv, tag the pre-release), so that pull requests labelled `pre-release` get a tagged pre-release.
30. As a bakefile user without pre-releases, I want to use the minimal set (zerv versioning only) in my kind, so that ci skips the pre-release jobs.
31. As a bakefile user, I want cd's versioning section to default to its set (semantic-release, zerv versioning, version prefix tags), so that the release on main is the same everywhere.
32. As a company Space author, I want to replace one versioning job, such as `zerv-versioning` with the company fallback schema, so that every company repo gets it without editing YAML.
33. As a monorepo maintainer, I want to add a job to the versioning section of ci and of cd, so that a job such as an affected-projects check sits with versioning.
34. As a bakefile user, I want to clear the versioning jobs and write my own in the section's block, so that a repo with one-off needs (local workflow paths in the zerv repo) still uses the flow.

### Gates

35. As a Space author, I want the gate on `deploy-*` labels and the gate on the `deploy` label as exported jobs that carry their own names, so that I add the right gate to a ci deployment section without copying it.
36. As a bakefile user, I want no gate unless one is declared, so that the flow has no rule outside the value I read.
37. As a Space author, I want my ci deployment jobs to only `needs` the section's gate, so that I do not copy the gate's condition into every job.
38. As a bakefile user, I want to replace a gate job with my own, so that I change its label.

### One owner per job

39. As a bakefile user, I want a declared job to be fixed text that sync rewrites, so that a change to the job in its Space always reaches my repo.
40. As a bakefile user, I want each section to end in one editable block under `# (editable) more jobs below`, empty by default, so that I add jobs only my repo needs without writing Python.
41. As a bakefile user, I want my own jobs in a section's block kept across syncs while the declared jobs above them keep following their Spaces, so that adding a job costs me nothing.
42. As a bakefile user, I want the ref of each pinned `uses:` in a declared job to be an inline editable block marked `# (editable) pin`, so that a Renovate or `actions-up` bump is kept and the rest of the job still follows its Space.
43. As a bakefile user, I want a stored pin dropped with a note when the declared job moves to another repository, so that I never render a SHA from the old one.
44. As a bakefile user, I want to take a declared job over by dropping it in the hook and writing it in the block, so that I can own any job fully when I need to.
45. As a Space author, I want a job name declared in two sections of one workflow to fail when the Space builds its files, naming both sections, so that the mistake shows before anything is read or written.
46. As a bakefile user, I want a job in a block that is named like a declared job, or like a job in another block of the file, to fail in the sync plan, naming both places and telling me to remove one, so that GitHub never sees a duplicate job key.
47. As a bakefile user, I want a note when a section whose block I edited stops rendering, so that I know its content was dropped and that git still has it.

### Triggers

48. As a bakefile user, I want the body of `on:` in ci and in cd to be one editable block named `events`, so that I change when the workflows run without detaching the file.
49. As a company Space author, I want to change the default triggers for my repos, such as `workflow_dispatch` inputs in cd, so that company repos get them without editing.
50. As a bakefile user, I want `permissions:` and `concurrency:` to stay fixed, so that the flow's safety settings are the same everywhere.

### Job text and pins

51. As a Space author, I want to keep job text in a plain YAML file and read it into job values, so that it gets YAML highlighting and formatting instead of living in Python strings.
52. As a Space author, I want to list where my job sources are and have `bake update` bump the action pins in them, so that the pins in my own jobs move like bakelib's.
53. As a bakefile user, I want `bake update` to bump the job sources and the rendered workflows in one run, so that the rendered pin matches the new default and `bake.lock` stores no pin edit.
54. As a Space author, I want the pin bumper exported as a function, so that I can call it from my own command.
55. As a bakefile user with no job sources listed, I want `bake update` unchanged, so that the feature costs nothing until I use it.

### Upgrade, bakefile's own repo, docs and testing

56. As a bakefile maintainer, I want bakefile's own bakebook to declare its flow as one value (test and pre-commit in both workflows, the ci gate, `publish-pypi` in cd, the three reusable workflow files), so that the repo dogfoods the readable form. Story 70 replaces the hand-written value with the shipped Python library kind.
57. As a bakefile maintainer, I want bakefile's test-PyPI jobs to stay hand-written in the Deployment without environment blocks of ci and cd, so that the repo also dogfoods a block.
58. As a bakefile maintainer, I want bakefile's own job sources bumped through the listed sources, so that its private pin script is no longer needed.
59. As a bakefile user, I want the managed-content docs to explain the sections, the value, picking a kind, the list operations, the ownership rule, pins, taking a job over, triggers, job text in YAML files and pin sources, so that I adopt the flow without reading the source.
60. As a Space author, I want expected files for the flow alone, the minimal versioning set, the gates and a job with steps and two pinned actions, checked by the template suite and by pedantic jactionlint, so that a change to the flow shows up in review.

### Shipped Python jobs and kinds

61. As a bakefile user with a Python project, I want to pick a shipped Python kind with the class attribute, so that ci and cd run my tests and pre-commit without my writing any job text.
62. As a bakefile user with a Python library, I want to pick a shipped Python library kind, so that cd also publishes to PyPI.
63. As a bakefile user, I want the kind I pick to write the reusable workflow files its jobs call, so that I list no workflow file myself.
64. As a bakefile user, I want a repo that picks nothing to stay as it is, with the two versioning sets and no other job, so that the Python kinds cost nothing until I pick one.
65. As a company Space author, I want the `test`, `pre-commit` and `publish-pypi` jobs exported one by one, so that I build my own kind from them.
66. As a company Space author, I want the reusable workflow files of the Python jobs exported as a value I can put in my own kind, so that I do not name bakelib's template package myself.
67. As a bakefile user, I want to change a shipped kind in the hook like any other (add the gate, drop `pre-commit`, replace `test`), so that one difference does not mean writing a kind.
68. As a bakefile user without Sonar or Codecov, I want the shipped `test` job to work with those secrets unset, so that I do not replace the job to drop them.
69. As a bakefile user, I want the comment on a shipped job's secrets to say how to move to an environment in a way that works for a declared job, so that I am not told to edit fixed text.
70. As a bakefile maintainer, I want bakefile's own bakebook to pick the Python library kind and add only the ci gate in the hook, so that the repo dogfoods the shipped kind and its own job strings go.
71. As a Space author, I want `PythonSpace` and `PythonLibSpace` to stay neutral, so that the shipped kinds do not tie the stack Spaces to GitHub.
72. As a bakefile user, I want the docs to list the shipped jobs and kinds and show a Python library picking one, so that I find them before I write my own.

## Implementation Decisions

### Types

- The value is plain dataclasses, exported from the GitHub Actions Spaces. Nothing in `bakelib.spaces.base` or the stack Spaces imports them. Shape, from the design discussion:

    ```python
    @dataclass(frozen=True)
    class ZervFlowJob:
        name: str
        text: str  # the body under the job's key, at column 0


    @dataclass
    class ZervFlowSection:
        jobs: list[ZervFlowJob]
        shown: bool = False  # render even with no jobs

        def index(self, name: str) -> int: ...


    @dataclass
    class ZervFlowWorkflow:
        versioning: ZervFlowSection  # shown by default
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

- All three containers take their content in the constructor, every part optional, so a kind is one literal. A workflow accepts a plain list or tuple of jobs where a section is expected.
- `jobs` is a plain list. Every change is ordinary list use (`append`, `insert`, `extend`, `del`, item assignment, `clear`). `index(name)` is the only method added: the position of the job with that name, raising with the section and the job when it is absent.
- No catalog and no "unknown name" error: everything declared renders.
- `workflows` stays a dict, since the files have no order and the path is the key.

### Picking and changing a kind

- `ZervFlowGitHubActionsSpace` has a class attribute, `zerv_flow`, that holds a `ZervFlowJobs`. Its default is an exported base value with the two default versioning sets and nothing else.
- `_get_zerv_flow_jobs()` stays the one hook, on the flow Space only. Its default returns a deep copy of `zerv_flow`, so no caller ever holds the shared value. A subclass extends it through `super()` and changes its copy.
- A bakebook or a company Space sets the attribute for the common case and overrides the hook for a change on top. Both can be used together.
- Stack Spaces stay neutral: they know nothing about GitHub or the flow. The Python jobs and kinds bakelib ships are values in the GitHub Actions Spaces, not part of `PythonSpace` or `PythonLibSpace`; see "Shipped Python jobs and kinds" below.

### Shipped jobs

- Exported: the ci pre-release versioning set, the ci minimal versioning set and the cd versioning set, each a tuple of jobs in render order; the gate on `deploy-*` labels and the gate on the `deploy` label, each a single job named `check-deploy-env-labels` and `check-deploy-label`; and the base value.
- bakelib's job text lives in plain YAML files next to the Space, outside the managed templates folder, since they are not templates. The job text does not change from the first build.
- A reader, exported for Space authors, turns such a file into a tuple of jobs: it splits at the keys in column 0, in file order.
- The flow adds no gate on its own. cd has no gate unless one is declared.

### Shipped Python jobs and kinds

- Exported from the GitHub Actions Spaces, next to the versioning sets and the gates: three jobs named `test`, `pre-commit` and `publish-pypi`, and two kinds.
- The Python kind is the base value plus `test` and `pre-commit` in Test and Lint of ci and cd, and the `test` and `pre-commit` reusable workflow files in `workflows`.
- The Python library kind is the Python kind plus `publish-pypi` in Deployment without environment of cd, and the `publish` reusable workflow file.
- Proposed names, from the design discussion: `ZERV_TEST`, `ZERV_PRE_COMMIT`, `ZERV_PUBLISH_PYPI`, `ZERV_FLOW_PYTHON` and `ZERV_FLOW_PYTHON_LIB`. The kinds carry `PYTHON` because the three reusable workflows run `uv` and `bake`.
- The reusable workflow files of each kind are also reachable as a value by themselves, so a company kind built from the exported jobs gets the files without naming bakelib's template package.
- The kinds are written out in full from shared job values and a shared list (story 20). Nothing merges two kinds, which stays out of scope.
- The job text lives in a jobs file next to the other shipped jobs and moves from bakefile's bakebook as written, with one change: the comment above `secrets:` no longer says to edit the job, since a declared job is fixed text. It says to take the job over in the section's block. The `secrets-outside-env` ignore stays.
- The `test` job passes `SONAR_TOKEN` and `CODECOV_TOKEN`, which the reusable workflow declares as not required, so the same text serves a repo without them.
- The jobs call their reusable workflows by local path, so they have no pin and get no pin block.
- No gate and no test-PyPI job is in either kind. A repo that wants one adds the gate in the hook and writes its job in the block, as bakefile does.
- No pairing Space per stack (the option deferred in ADR 0011): a kind is a value, and a bakebook composes the flow Space and its stack Space itself.
- `ZERV_FLOW_BASE` and the default of `zerv_flow` do not change.

### Rendering

- The ci and cd templates hold the header, the triggers, `jobs:` and one template hook. The Space assembles all five sections from the value and inserts them there, so the result is an ordinary managed file.
- A section renders when it has declared jobs or `shown` is set. It is the banner, its declared jobs as fixed text in list order, the marker `# (editable) more jobs below`, and one editable block that defaults to empty. Block names stay `versioning`, `test_and_lint`, `deploy_env`, `deploy` and `extra`; they are `bake.lock` keys, guarded by the template suite's block-name snapshot.
- In a declared job, each pinned `uses:` line gets `# (editable) pin` on the line above and an inline editable block around everything after `@`. The block is named from the job and the action's owner and repository, with a number suffix for a repeat within one job. Local paths and lines that already hold a template tag stay as written. Two jobs that give one block name fail, naming both jobs.
- Because the repository is in the block's name, a job that moves to another repository drops the stored pin through the engine's existing note.
- The reusable workflow files are added to the managed files only by the flow Space. A path a Space already manages fails instead of replacing that file.
- The body of `on:` is an editable block named `events` whose defaults are today's triggers. A Space changes the default on the managed file its parent returns.

### Name checks

- A name twice in one section, and a name declared in two sections of one workflow, raise `ManagedContentError` when the Space builds its managed files, before anything is read or written.
- A job in a block that is named like a declared job, or like a job in another block of the same file, fails in the sync plan.
- Both are exit 2 with nothing written and name the two places (ADR 0007's rule). The block message says to remove one of the two.

### Pin sources

- The pin bumper moves from bakefile's own scripts into the GitHub Actions Spaces and is exported. It finds pins written as owner, repository, a 40 character SHA and a tag comment, in YAML files and in Python strings, and asks `actions-up` for the newer pin with the Space's minimum age.
- `GitHubActionsSpace` gains a hook that lists job source paths, empty by default and extended through `super()`. `bake update` bumps those sources first, then runs `actions-up` on the workflows as it does today. In dry-run it only says so.
- bakefile's own bakebook lists its sources through the hook, and its private script and the step that calls it go.

### Removed from the first build

- The workflow spec type, the gate type and the gates table, the method that returns the workflow specs, the versioning method with its template-format errors, the two versioning template constants, the two versioning templates in the managed folder, and the read-templates hook on the base Space with the template suite's support for it. All are unreleased, so nothing needs a deprecation.

### Upgrade and bakefile's own repo

- No Migration: bakefile is the only repo whose ci and cd are managed, and it moves by hand in the change that moves the layout. The plan lists the steps, which were checked on the engine.
- bakefile's bakebook declares its flow as one value and keeps `publish-test-pypi` in the `deploy` blocks of ci and cd.
- With the shipped kinds, bakefile's bakebook picks the Python library kind and its hook only sets `shown` on ci's Deployment without environment section, which holds its hand-written test-PyPI job. That job runs on the `pre-release` label through `check-pre-release`, as it did before the flow. Its three job strings, its list of reusable workflow files and the imports only they used go. Its rendered ci and cd change only in the reworded secrets comment of `test` and `publish-pypi`; `bake.lock` keeps its blocks.

### Glossary, docs and ADRs

- **Zerv flow job** in the glossary is reworded: a named job in a section's list, declared in a kind or in the hook, owned by its Space. Sections and kinds get no glossary term.
- The managed-content page, the Spaces page and the bakebook README's hooks table are updated.
- ADR 0011 is edited in place, since it is unreleased: the decision becomes this model, and the first build's choices move to Considered Options. ADR 0007 notes that clashes between declared jobs raise at the Space's own call again.
- For the shipped Python kinds, ADR 0011 records that bakelib ships stack jobs and kinds as values in the GitHub Actions Spaces, and that pairing Spaces and stack detection were not needed. The managed-content page lists the shipped jobs and kinds and its example for a Python library picks the kind. The backlog note on stack jobs is deleted, since this spec takes it.

## Testing Decisions

- Good tests here check what a repo gets: the files sync writes, what `bake.lock` holds and the errors a command reports. They do not inspect the value or the section assembly directly.
- Seam 1, the Space's sync into a temporary project. A composed test Bakebook picks a kind or changes it in the hook, runs the managed sync, and the test reads the written workflows and the lock. Covers: the default with nothing set; a kind picked by the attribute; a change on top in the hook; a job placed first, last and between two parent jobs; replace in place; drop; `index()` of a missing name; the duplicate and clash errors; the minimal versioning set, a company set, an extra versioning job in ci and cd, cleared versioning; gates declared in ci only; `shown` per workflow; base order not changing output; reusable workflows written only with the flow; a pin bump plus an own job in the block, after which a changed declared job still arrives and both are kept; a job moved to another repository; a taken-over job; the default triggers, a Space's triggers and a repo's edit; a shared kind unchanged after a repo changes its copy. Prior art: the flow's own sync-seam test module and the ci/cd test class in the managed-content tests.
- Seam 2, `TemplateSuite`: expected files and block-name snapshots for the flow alone, the minimal set, the gates, and a job with steps and two pinned actions. Every rendered case passes the format check, pedantic jactionlint, a second sync and the read back to defaults. Prior art: the template suite test module.
- Seam 3, the pin bumper with `actions-up` faked, as its tests do today; they move with the function. The `bake update` step is tested where the Space's other update steps are, by the commands it runs.
- The reader of job files is tested through seams 1 and 2, by Spaces that take their jobs from files. It gets direct tests only for its error cases.
- Shipped Python kinds, seam 1: a test Bakebook that picks each kind syncs into a temporary project, and the test reads the written ci, cd and reusable workflows; one more picks a kind and changes it in the hook; one checks the shared kind is unchanged afterwards. Seam 2: expected files and block-name snapshots for each kind, with pedantic jactionlint, a second sync and the read back to defaults. The template suite's test-only Space that exists to write the reusable workflows goes if the kinds cover every template it covered.
- No new seams.
- bakefile's own workflows are checked by its `bake mc sync` and `bake lint` in CI, not by a unit test.

## Out of Scope

- Kinds and stack jobs for stacks other than Python (a Rust library, for one), and a Python app kind with a deploy job. The Python project and Python library kinds are in scope since 2026-11-30.
- A shipped test-PyPI job or a kind with a gate.
- A pairing Space per stack, and a flow that detects the stack.
- Tying a job to its reusable workflow file in the model (a job that carries its file). A kind lists both.
- Adding two kinds together into one. A kind is written out in full; shared pieces are job values.
- Bakebook fields for common knobs, such as the fallback schema. A Space replaces the job.
- Editable `permissions:` or `concurrency:`.
- New sections beyond the five, or a third sectioned workflow.
- Bumping pins written as a bare tag, or pins in files a Space does not list.
- Moving secrets to environments (the `secrets-outside-env` ignores stay in the job text).
- A Migration from the first build's layout.
- Moving the 14 hand-written zerv repos onto the flow.
- A second CI flow, or neutral jobs that do not know zerv.

## Further Notes

- Survey of the 15 local repos with both a ci and a cd workflow, 7 personal and 8 company (2026-11-29, read again on 2026-11-30). Every repo uses the ruler banners. Versioning and Release and Test and Lint are in all 15. Deployment with environment is in 7, with the `deploy-*` labels gate in ci. Deployment without environment, or plain "Deployment" in cd, is in 9. ci versioning is the pre-release set in 13 and zerv versioning only in 2; one monorepo adds a job to it; the zerv repo calls its workflows by local path. The plan's "Why" section has the counts behind each problem above.
- Only bakefile manages its ci and cd today.
- The name `workflows` on `ZervFlowJobs` sits next to `ci` and `cd`, which are also workflows. A clearer name is an open question, cheap while unreleased.
- Nothing ties a declared job to the reusable workflow file it calls. `bake lint` catches a missing file through jactionlint.
- Open: bakefile's job strings call the reusable workflows as `$/.github/workflows/<name>.yml` where a local call is usually written `./.github/workflows/<name>.yml`. Ticket 11 moves the text as written and reports what it finds; changing it is the user's call.
- Open: the `ZERV_` prefix on jobs that do not call zerv (`ZERV_TEST`). It follows the exported gates. Cheap to rename while unreleased.
