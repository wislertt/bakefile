# Plan: one owner per job (zerv flow rework)

Status: ready-for-agent

Written 2026-11-30, after the first build (tickets 01 to 05) was checked against the 15 local zerv repos. [The spec](spec.md) was rewritten the same day and is the target; this plan holds the evidence, the rejected options, the design detail and the work order. Tickets: [06](issues/06-every-section-holds-jobs.md), [07](issues/07-a-kind-of-flow-as-one-value.md), [08](issues/08-one-owner-per-job.md), [09](issues/09-editable-triggers.md), [10](issues/10-pin-sources.md). ADR to edit in place: [0011](../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

## How to proceed

For the session that picks this up with no context:

1. Read the spec, this plan, then tickets 06 to 10, then the files under [Where things are](#where-things-are). ADR 0011 and the code describe the first build; the spec says what replaces it.
2. Work on branch `zerv-flow`, the integration branch. Its pull request (base `refactor/bakelib-restructure`) is already open, so every change lands as a new commit: no amend, no rebase, no force-push. Commit and push only when the user names that step.
3. Run the tickets in order, 06 to 09. Each rewrites the same module, templates and expected files, so there is no parallel frontier until ticket 10, which can run beside 09. `/implement-spec .tracker/zerv-flow/spec.md` works with one implementer at a time, and so does doing them inline.
4. When written, this plan, the five tickets and the rewritten spec were uncommitted. Check `git status`. Implementers in worktrees see only committed files, so these need a commit first, when the user names it.
5. In a git worktree, commit with `env -u VIRTUAL_ENV git commit`. The pre-commit hook otherwise loads bakelib from the main checkout's `.venv`.
6. Each ticket ends with the repo itself green: `bake mc sync` writes nothing, `bake lint` passes and the targeted tests pass. See [Verification](#verification).
7. After ticket 10: the pull request body needs a new Summary and Evidence (ask the user first, it is outward-facing), and `.tracker/zerv-flow/` is deleted in a last commit before the pull request lands (tracker convention), when the user asks.

## State when this was written

- `zerv-flow` is at f93af80, one commit ahead of `refactor/bakelib-restructure` (0372593). That commit holds tickets 01 to 05.
- Baseline at f93af80: 3222 tests passed, 3 xfailed; `bake lint` and `bake mc sync` clean.
- Only bakefile's own repo has managed ci and cd workflows, so no other repo upgrades from the layout this plan replaces.
- Still open from before, each only when the user asks: after the base pull request is squash-merged, merge its target branch into `zerv-flow` as a new commit; decide the unused `test.yml`, `pre-commit.yml` and `publish.yml` templates with the backlog note on zerv flow stack jobs (deleted in ticket 12).

## Why: what the review found

The review read `ci.yml` and `cd.yml` in the 15 local repos that have both (7 personal, 8 company), the managed-content engine, the spec and ADRs 0006, 0007 and 0011. The typed hook (workflow, then section, then job) fits every repo. Three things around it do not.

### 1. A job is declared four different ways

- Section jobs are a dict in `_get_zerv_flow_jobs()`, which cannot place a job between two others.
- ci versioning is a template file behind `_get_zerv_versioning()`, with `_get_read_templates()` on the base Space only so `TemplateSuite` knows the file.
- Gates are the `ZERV_GATES` side table inside `ZervFlowWorkflowSpec`.
- cd versioning is fixed text in the cd template.

A monorepo that adds one job to the versioning section of both ci and cd therefore needs a custom template for ci and a hand edit for cd.

### 2. A section's block freezes silently

Declared jobs are the default of the section's editable block. Any edit in the block stops the whole section following its Spaces, and sync says nothing.

- Checked in a temp project with the real flow Space at f93af80. After bumping the zerv pin in ci's versioning block (what Renovate or `actions-up` does) and relocking, `bake.lock` gained `editable.versioning`. A changed versioning shape then wrote nothing, and sync reported "managed content up to date". Adding an own job to the Test and Lint block froze the declared `test` job the same way.
- The 14 repos that pin zerv's shared workflows carry four versions (v0.8.38 in 1, v0.8.39 in 2, v0.8.41 in 3, v0.8.42 in 8). Per-repo pin bumps are the normal state, so the versioning section would freeze in every repo at its first bump.
- It already happens in bakefile's own repo. `bake.lock` holds `editable.deploy` for `cd.yml`, so `PUBLISH_PYPI_JOB` in `bakefile.py` no longer drives the file: a dry-run sync with that constant changed in memory listed no file to write. With `TEST_JOB` changed as well, it listed `ci.yml` and `cd.yml`, because the Test and Lint blocks are untouched.

### 3. Triggers are fixed text

`on:` cannot be changed without detaching the file. Six company repos declare `workflow_dispatch` inputs in cd and jobs read them in three. Two repos use other pull request event types in ci.

### What the 15 repos need

| Need                                                                                   | Seen in                                                                                           |
| -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| ci versioning: pre-release shape, or zerv versioning only                              | 13 and 2                                                                                          |
| A different fallback schema in `zerv-versioning`                                       | 6 use `standard-base-prerelease-post-dev`, 6 use `standard-base-prerelease-post-dev-context`      |
| An extra job in the versioning section of ci and cd                                    | 1 (a monorepo)                                                                                    |
| Test and Lint jobs that ci and cd share carry the same text                            | Nearly all; one repo adds `needs` and `if` in ci only, and three have a job in ci only            |
| A deploy job that differs between ci and cd in `needs`, `if` and two to four inputs    | 7                                                                                                 |
| A gate for no-environment deploys in ci                                                | 5 reuse the pre-release check, 2 have a `deploy` label gate, 1 reuses the environment labels gate |
| Other gate-like jobs (a label gate before tests, a commit marker check before deploys) | 3                                                                                                 |
| One-off jobs only that repo has (e2e, reproducibility, dependency checks, binaries)    | 5                                                                                                 |
| Shared workflows called by local path instead of a pin                                 | 1 (zerv itself)                                                                                   |
| `workflow_dispatch` inputs in cd                                                       | 6 declare them, 3 use them                                                                        |

## Decisions

Accepted by the user on 2026-11-30.

1. **One model.** A workflow has sections and a section has jobs. Versioning is a section like the others, and versioning and gate jobs are ordinary jobs.
2. **One owner per job.** A job declared through the hook is fixed text that bake rewrites on every sync. A job written in a section's editable block is the repo's, and bake never touches it. No job has both owners.
3. **Pins belong to the repo.** In a declared job, the ref of each pinned `uses:` is an inline editable block, as in bakelib's other managed workflows, so a Renovate or `actions-up` bump is kept without freezing anything else.
4. **Gates are exported jobs.** The flow adds no gate on its own. Whoever declares a deploy job in ci adds the gate first.
5. **Triggers are editable.** The body of `on:` is one editable block named `events`, as in `security.yml`.
6. **bakelib's own job texts are plain YAML files** next to the Space, outside `managed/`, since they are not templates.
7. **A section's jobs are a list.** Order is what the rendered file shows, so it is the list's own order, and a job carries its name. Accepted on 2026-11-30, after the first six.
8. **A kind of flow is one declared value.** A whole flow is one `ZervFlowJobs` literal built from job values, and a bakebook or a Space picks it with a class attribute. The hook stays for a change on top.
9. **Pin sources.** A Space lists where its job text is, and `bake update` bumps the pins there with the bumper bakefile's own repo already uses.

Considered and rejected:

- **One editable block per declared job.** Every bakelib job has a pin, so each would still freeze at its first bump.
- **Comparing blocks without their pins in the engine.** It needs a new entry kind in `bake.lock`, for one flow.
- **Keeping one block per section and printing a note.** The note would fire on every sync for an intended edit, so it would be ignored.
- **Always-on gates as default jobs.** Every repo would run two label checks and carry two deploy banners with no deployments.
- **A whole `ci.yml` template per company stack.** No composition across Spaces, and each template would copy the versioning jobs.
- **Section jobs as a dict of name to text.** The first build. A new job can only go last, so a child Space cannot put a job between two of its parent's, and a gate added to a section that already has jobs lands after them.
- **An `OrderedDict`, or our own collection with `add`, `replace`, `remove` and `move`.** The first moves a key only to an end. The second is four methods and their errors to do what a list already does.
- **Functions that fill a value (`python_lib(jobs)`).** Nothing to read: the flow is only known by running them in your head.
- **A Space class per kind.** One class for each kind, and kinds do not combine without more classes.
- **A shared module-level value handed out as is.** The lists inside are mutable, so one bakebook could change the flow of another. The hook returns a deep copy instead.
- **Only `insert()` at one template hook per section.** No drop or replace by name, and empty banners in every repo.
- **A structured job body.** Already rejected in ADR 0011; the survey confirms pin comments, lint ignores and permission notes matter.

## Target design

### Types and the hook

```python
@dataclass(frozen=True)
class ZervFlowJob:
    name: str
    text: str


@dataclass
class ZervFlowSection:
    jobs: list[ZervFlowJob] = field(default_factory=list)
    shown: bool = False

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
    workflows: dict[str, ManagedFile]


class ZervFlowGitHubActionsSpace(GitHubActionsSpace):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = ZervFlowJobs()
        jobs.ci.versioning.jobs.extend(ZERV_CI_VERSIONING)
        jobs.cd.versioning.jobs.extend(ZERV_CD_VERSIONING)
        return jobs
```

- A `ZervFlowJob` is a job name and the job's YAML text at column 0, as today. It is frozen, so a shipped job cannot be changed in place.
- `jobs` is a plain list, and the section renders it in list order. Every change is ordinary list use: `append`, `insert`, `extend`, `del`, item assignment, `clear`.
- `index(name)` is the one lookup the list lacks: the position of the job with that name. A missing name raises, naming the section and the job, so a child Space hears on the next sync when its parent renames or drops the job it anchors on.
- A name twice in one section raises from `_get_managed_files()`, naming the section and the job.
- A section renders when it has declared jobs or `shown` is set. `versioning` defaults to `shown=True` in both workflows, so it keeps its block when a repo clears its jobs to write its own.
- `ZervFlowJobs.workflows` and its path collision error stay as built.
- Gone: `ZervFlowWorkflowSpec`, `ZervFlowGate`, `ZERV_GATES`, `_zerv_flow_workflows()`, `_get_zerv_versioning()`, `_versioning_default()` and its two template-format errors, `ZERV_PRE_RELEASE`, `ZERV_MINIMAL`, and `_get_read_templates()` on the base Space with `TemplateSuite`'s support for it. All of these are unreleased, so nothing needs a deprecation.

### A kind of flow

Added by ticket 07. The containers take their content in the constructor, and a workflow accepts a list or tuple of jobs where a section is expected:

```python
PYTHON_CHECKS = [PYTHON_TEST, PYTHON_PRE_COMMIT]

PYTHON_LIB = ZervFlowJobs(
    ci=ZervFlowWorkflow(
        versioning=ZERV_CI_VERSIONING,
        test_and_lint=PYTHON_CHECKS,
        deploy=[ZERV_CHECK_DEPLOY_LABEL, PUBLISH_TEST_PYPI],
    ),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        test_and_lint=PYTHON_CHECKS,
        deploy=[PUBLISH_PYPI],
    ),
    workflows={".github/workflows/test.yml": ManagedFile(PACKAGE, "test.yml")},
)


class Bakebook(PythonLibSpace, ZervFlowGitHubActionsSpace):
    zerv_flow = PYTHON_LIB
```

- The flow Space's default is `zerv_flow = ZERV_FLOW_BASE`, exported: the two default versioning sets and nothing else. After ticket 07 the default `_get_zerv_flow_jobs()` is `return copy.deepcopy(self.zerv_flow)`, which replaces the two `extend` lines shown above.
- The attribute is a class attribute, not a Bakebook field. A Bakebook is a pydantic model, so it is annotated `ClassVar[ZervFlowJobs]`; a subclass sets it without an annotation.
- A value passed in is never kept as is by a caller of the hook: the deep copy is what a subclass changes with list operations.
- A job that needs arguments comes from a function that returns a `ZervFlowJob`, so the kind still reads as one literal.
- A workflow written without `versioning=` has an empty, shown versioning section. A kind states its versioning set, as above.
- bakelib ships no kind. `PYTHON_LIB` above is what a bakebook or a company Space writes.

### Shipped jobs

Exported from `bakelib.spaces.github_actions`:

| Constant                       | Type                      | Holds                                                                                                            |
| ------------------------------ | ------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `ZERV_CI_VERSIONING`           | `tuple[ZervFlowJob, ...]` | `check-pre-release`, `zerv-versioning`, `tag-pre-release` (today's `zerv-versioning-pre-release.yml`)            |
| `ZERV_CI_VERSIONING_MINIMAL`   | `tuple[ZervFlowJob, ...]` | `zerv-versioning` only (today's `zerv-versioning-minimal.yml`)                                                   |
| `ZERV_CD_VERSIONING`           | `tuple[ZervFlowJob, ...]` | `semantic-release`, `zerv-versioning`, `create-version-prefix-tags` (today's default of cd's `versioning` block) |
| `ZERV_CHECK_DEPLOY_ENV_LABELS` | `ZervFlowJob`             | `check-deploy-env-labels`, the gate job on `deploy-*` labels (today's `ZERV_GATES["deploy_env"].text`)           |
| `ZERV_CHECK_DEPLOY_LABEL`      | `ZervFlowJob`             | `check-deploy-label`, the gate job on the `deploy` label (today's `ZERV_GATES["deploy"].text`)                   |

- The sets are tuples in the order they render, so a bakebook cannot change one in place: `jobs.ci.versioning.jobs = list(ZERV_CI_VERSIONING_MINIMAL)`.
- A gate carries its own name, so it cannot be filed under another one.
- The texts live in `src/bakelib/spaces/github_actions/zerv_flow_jobs/`: `ci-versioning.yml`, `ci-versioning-minimal.yml`, `cd-versioning.yml` and `ci-gates.yml`. Each is plain YAML with job keys at column 0, bodies indented four spaces and a blank line between jobs. A small reader splits a file at its column 0 keys into `ZervFlowJob` values, in file order. Job text does not change in the move.
- The folder is outside `managed/`, so `TemplateSuite` does not count the files as templates, oxfmt formats them like any YAML, and `scripts/template_pins.py` still bumps their pins (it scans every `.yml` and `.py` under `src/`). `uv_build` ships every file under the package, as it does for `managed/`.

How a bakebook or company Space uses them:

```python
def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
    jobs = super()._get_zerv_flow_jobs()
    jobs.ci.versioning.jobs = list(ZERV_CI_VERSIONING_MINIMAL)
    jobs.ci.versioning.jobs.append(ZervFlowJob("affected-projects", AFFECTED_PROJECTS_JOB))
    for workflow in (jobs.ci, jobs.cd):
        workflow.test_and_lint.jobs.append(ZervFlowJob("test", TEST_JOB))
    jobs.ci.deploy.jobs.insert(0, ZERV_CHECK_DEPLOY_LABEL)
    jobs.ci.deploy.jobs.append(ZervFlowJob("publish-test", PUBLISH_TEST_JOB))
    return jobs
```

Placing, replacing and dropping a parent's job by name:

```python
section = jobs.ci.test_and_lint
section.jobs.insert(section.index("existing-2"), ZervFlowJob("mine", MINE_JOB))
section.jobs[section.index("test")] = ZervFlowJob("test", OTHER_TEST_JOB)
del section.jobs[section.index("pre-commit")]
```

### How the surveyed cases fit

| Case                                                  | With this plan                                                       |
| ----------------------------------------------------- | -------------------------------------------------------------------- |
| Minimal versioning                                    | `jobs.ci.versioning.jobs = list(ZERV_CI_VERSIONING_MINIMAL)`         |
| Company fallback schema                               | The company Space replaces `zerv-versioning` at its `index()`        |
| Extra versioning job in ci and cd                     | Declared in `jobs.ci.versioning` and `jobs.cd.versioning`            |
| Company pre-commit and test jobs with per-repo inputs | The company Space builds the job text from Bakebook fields           |
| Deploy job that differs between ci and cd             | Two texts, or one function with arguments                            |
| Other gates                                           | Plain jobs                                                           |
| Shared workflows by local path (zerv)                 | `jobs.ci.versioning.jobs.clear()`, then hand-write them in the block |
| One-off repo jobs                                     | YAML in the section's block, no Python                               |
| `workflow_dispatch` inputs in cd                      | The `events` block                                                   |

### Rendering

A section is its banner, its declared jobs as fixed text, then one editable block for the repo's own jobs. bakefile's own `ci.yml` after tickets 06 to 09 (long jobs cut with `...`):

```yaml
# managed by bakefile; edit only the parts marked "editable"
name: ci

on:
    # (editable)
    pull_request:
        types: [opened, synchronize, reopened]

permissions:
    contents: read

concurrency:
    group: ci-caller-${{ github.event.pull_request.number || github.ref }}
    cancel-in-progress: true

jobs:
    # ====================================================
    # Versioning and Release
    # ====================================================
    check-pre-release:
        name: check-pre-release
        permissions:
            contents: read
            pull-requests: read # read the pre-release label of the pull request
        # (editable) pin
        uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42
        with:
            target_label: "pre-release"
            ...

    zerv-versioning:
        ...

    tag-pre-release:
        ...

    # (editable) more jobs below

    # ====================================================
    # Test and Lint
    # ====================================================
    test:
        uses: $/.github/workflows/test.yml
        ...

    pre-commit:
        uses: $/.github/workflows/pre-commit.yml

    # (editable) more jobs below

    # ====================================================
    # Deployment without environment
    # ====================================================
    check-deploy-label:
        name: check-deploy-label
        permissions:
            pull-requests: read # read the deploy label of the pull request
        # (editable) pin
        uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42
        with:
            target_label: "deploy"

    # (editable) more jobs below
    publish-test-pypi:
        if: ${{ needs.check-deploy-label.outputs.has_label == 'true' }}
        needs: [zerv-versioning, check-deploy-label]
        ...
```

- Section order and titles stay: Versioning and Release, Test and Lint, Deployment with environment, Deployment without environment, Extra.
- Block names stay `versioning`, `test_and_lint`, `deploy_env`, `deploy` and `extra`. They are `bake.lock` keys: do not rename them. Each block now defaults to empty and sits under `# (editable) more jobs below`, the marker bakelib's other workflows use.
- A shown section with no declared jobs is its banner, the marker and the block.
- One blank line separates jobs, the last declared job from the marker, and a block from the next banner. No blank line sits between `jobs:` and the first banner.
- `ci.yml` and `cd.yml` templates hold only the header, `jobs:` and `{% hook zerv_flow_sections %}`. The flow inserts all sections there.
- No engine change is needed. Checked on the engine at f93af80: this layout, written as a template and through `insert()`, kept a bumped pin and an own job in the block while a changed job text arrived, and a second sync changed nothing.

### Pins

A line of a declared job is a pinned call when, after its indentation and an optional `- `, it reads `uses: <owner>/<repo>[/<path>]@<ref>`, with at most a comment after the ref, and holds no template tag. For each one the flow:

- writes `# (editable) pin` on the line above, at the indentation of the line's first character;
- wraps everything after `@` up to the end of the line (the ref and its `# vX.Y.Z` comment) in an inline editable block;
- names the block `pin_<job>_<owner>_<repo>`, lowercase, with each run of characters outside `a-z0-9` turned into one `_`. A second or third pinned call to the same repository in one job ends in `_2`, `_3`.

Notes:

- Any ref counts, a SHA, a tag or a branch, because Renovate may rewrite any of them.
- A local path (`$/...` or `./...`) has no ref and stays fixed text.
- The repository is in the name so that a job a Space points at another repository gets a new block. The engine then drops the repo's stored pin with its usual note, instead of rendering a SHA that belongs to the old repository.
- Two declared jobs that give the same block name fail with a `ManagedContentError` naming both jobs.
- The names are `bake.lock` keys. `TemplateSuite`'s block-name snapshots show them in review.

### Pin sources

Added by ticket 10.

- Three places hold a pin. bakelib's job files are bumped by bakefile's own `bake update`. The rendered workflow in a repo is bumped by Renovate or `actions-up` and kept by the pin block. Job text a Space author writes, in a Python string or a YAML file, is bumped by nothing today.
- `bump_template_pins(paths, min_age_days)` in `scripts/template_pins.py` already does the work for YAML files and Python strings, with tests under `tests/unit/scripts/`. It moves into `bakelib.spaces.github_actions` and is exported as `bump_action_pins`.
- `GitHubActionsSpace` gains `_get_action_pin_sources()`, a list of paths (files or folders), empty by default. Its `update` bumps them with `ACTIONS_UP_MIN_AGE_DAYS`, then runs `_actions_up()` as today.
- Sources and rendered files get the same bump in one run, so the rendered pin equals the new default and `bake.lock` stores no pin edit.
- bakefile's bakebook returns `src/` from the hook. Its `_update_template_actions()` keeps only what is its own: regenerating the template suite's expected files after a bump.
- Only pins written as `owner/repo@<40 hex sha> # <tag>` are found. A bare tag and a local path are left alone.

### Job names

A job name appears once per workflow.

- A name declared in two sections of one workflow raises `ManagedContentError` from `_get_managed_files()`, at the Space's own call (ADR 0007's rule). Nothing is read or written.
- A job written in a block that has the name of a declared job, or of a job in another block of the same file, fails in the sync plan through the existing `checks` on `ManagedContent`. The check reads only the five section blocks.
- Both are exit 2 with nothing written, name both places, and the block message says to remove one of the two.

This settles the question left open after the first build: declared clashes fail early, and only hand-written jobs wait for sync.

### Triggers

```yaml
on:
    # (editable)
{% editable events %}
    pull_request:
        types: [opened, synchronize, reopened]
{% endeditable %}
```

- `cd.yml` has the same block with its own default (`push` on `main`, and `workflow_dispatch`).
- A company Space changes a default with `files[CD] = files[CD].set_default("events", ...)` on the file `super()._get_managed_files()` returns. A repo edits the block.
- `permissions:` and `concurrency:` stay fixed text.

### bakefile's own repo

`bakefile.py` after ticket 06:

```python
def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
    jobs = super()._get_zerv_flow_jobs()
    for workflow in (jobs.ci, jobs.cd):
        workflow.test_and_lint.jobs.append(ZervFlowJob("test", TEST_JOB))
        workflow.test_and_lint.jobs.append(ZervFlowJob("pre-commit", PRE_COMMIT_JOB))
    # ci's hand-written test-PyPI job needs this gate
    jobs.ci.deploy.jobs.append(ZERV_CHECK_DEPLOY_LABEL)
    jobs.cd.deploy.jobs.append(ZervFlowJob("publish-pypi", PUBLISH_PYPI_JOB))
    for name in ("test.yml", "pre-commit.yml", "publish.yml"):
        jobs.workflows[f".github/workflows/{name}"] = ManagedFile(WORKFLOWS_PACKAGE, name)
    return jobs
```

- The `publish-test-pypi` jobs stay hand-written in the `deploy` blocks of ci and cd, so the repo keeps using a block.
- In ticket 06 the rendered `ci.yml`, `cd.yml` and `bake.lock` do not change.
- In ticket 08 the `deploy` blocks in `bake.lock` still hold jobs that become declared (`check-deploy-label` in ci, `publish-pypi` in cd), so a plain sync stops on the name check, and `--force` does not help while the lock matches the files. Move by hand:
    1. In `bake.lock`, delete the `editable.deploy = ...` line of the `ci.yml` table and of the `cd.yml` table. Leave the hashes.
    2. Run `bake mc sync`. It writes both workflows in the new layout with empty blocks.
    3. Paste `publish-test-pypi` back under `# (editable) more jobs below` in Deployment without environment of both files. `git show HEAD:.github/workflows/ci.yml` and `cd.yml` have the text.
    4. Run `bake lint`, which relocks.
    5. Read `git diff`: the same jobs in the same order, plus pin markers and block markers, and `editable.deploy` now holds only `publish-test-pypi`.
- These steps were checked on the engine at f93af80 with a stand-in template and name check: the plain sync and `--force` both exited 2 with the file unchanged, and after step 1 the sync wrote the new layout.

## The spec

The spec was rewritten after this plan was first drafted and now states the whole target in 60 stories. Each ticket names the stories it builds. Where a detail is only here (the pin naming rule, the blank lines of the layout, bakefile's five steps), the tickets point at the section.

## ADR 0011 edits

Edit in place, since the ADR is unreleased. Ticket 06 covers the model, ticket 07 the kind as one value, ticket 08 the ownership rule.

- **Decision:** five sections, versioning included; a section's jobs are an ordered list of named jobs; a kind of flow is one value picked by a class attribute; default jobs come from the flow's own hook; gates are exported jobs; a declared job is fixed text with editable pins, and the section's block holds only the repo's own jobs.
- **Considered Options, new or reworded:** section jobs as a dict of name to text (the first build; no way to place a job between two others); declared jobs as the default of one block per section (the first build; rejected for the silent freeze, with the pin bump evidence); one block per declared job (replaces today's entry, with the pin reason); a versioning template returned from `_get_zerv_versioning()` (the first build; a second mechanism); gates the flow adds on its own (the first build; a rule outside the value); pin-insensitive comparison in the engine.
- **ADR 0007:** clashes between declared jobs raise at the Space's own call again; only hand-written jobs are checked at sync.

## Work breakdown

| Ticket                                                    | Builds                                                                                                        | Blocked by | Output                                  |
| --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- | ---------- | --------------------------------------- |
| [06](issues/06-every-section-holds-jobs.md)               | Decisions 1, 4, 6 and 7: versioning as a section, jobs as a list, gates as exported jobs, job files, removals | 05         | Rendered files unchanged, byte for byte |
| [07](issues/07-a-kind-of-flow-as-one-value.md)            | Decision 8: constructors, the `zerv_flow` attribute, the base value, bakefile's flow as one value             | 06         | Rendered files unchanged                |
| [08](issues/08-one-owner-per-job.md)                      | Decisions 2 and 3: fixed declared jobs, pin blocks, name checks, bakefile's move                              | 07         | New layout                              |
| [09](issues/09-editable-triggers.md)                      | Decision 5: the `events` block                                                                                | 08         | One marker line more per workflow       |
| [10](issues/10-pin-sources.md)                            | Decision 9: the exported bumper, the sources hook, `bake update`                                              | 08         | No rendered change                      |
| [11](issues/11-shipped-python-kinds.md)                   | Spec addition of 2026-11-30: the Python jobs and the two Python kinds, exported, with docs and ADR            | 10         | New expected files, repo unchanged      |
| [12](issues/12-bakefile-picks-the-python-library-kind.md) | bakefile's bakebook picks the Python library kind; the backlog note goes                                      | 11         | Two comment lines per workflow          |

Tickets 11 and 12 were added on 2026-11-30 after 06 to 10 were resolved and pushed; the spec's "Shipped Python jobs and kinds" sections hold their design, and this plan's "Not in this plan" no longer applies to the Python kinds.

Tickets 06 and 07 leave the output identical on purpose: they prove the model and the value before the layout moves in 08. Ticket 10 touches the base GitHub Actions Space, bakefile's bakebook and the docs page, so it can run beside 09.

## Verification

- Targeted tests while working:
    - `uv run pytest tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py -v`
    - `uv run pytest tests/unit/bakelib/managed_content -v`
    - `uv run pytest tests/unit/bakelib/spaces/base/test_managed_content.py -k "Zerv or CiCd or Split" -v`
- Expected files: `BAKE_UPDATE_EXPECTED=1 uv run pytest tests/unit/bakelib/managed_content/test_templates.py`, then read the `git diff` of `tests/unit/bakelib/managed_content/expected/`. In ticket 06 the only diff allowed there is the rename of cd's two files.
- The repo itself: `bake mc sync` writes nothing and `bake lint` passes (it runs jactionlint on the real workflows).
- Before a commit the developer runs `bake test` (about 80 seconds).
- `TemplateSuite` already runs `oxfmt --check`, pedantic jactionlint, a second sync and a read back to defaults on every rendered case. Keep every case passing instead of loosening a check.

## Not in this plan

- Stack jobs shipped by bakelib for stacks other than Python. The Python jobs and kinds were taken into the spec on 2026-11-30 (tickets 11 and 12).
- Adding two kinds together into one (`BASE + PYTHON_CHECKS + PYPI_PUBLISH`). It is short, but the final layout is then visible nowhere. It can be added on top of the value later.
- Bakebook fields for common knobs, such as the fallback schema. A company Space replaces the job for now.
- Editable `permissions:` or `concurrency:`. A job that needs more than `contents: read` declares its own permissions. zerv's own ci would need `cancel-in-progress` editable.
- New sections beyond the five, or a third sectioned workflow.
- Moving the 14 hand-written repos onto the flow.
- A Migration. bakefile moves by hand in ticket 08.

## Where things are

Line numbers are from f93af80.

- The flow: `src/bakelib/spaces/github_actions/zerv_flow.py` (types, `_sections()`, `_check_job_names()`, the Space). Exports: `src/bakelib/spaces/github_actions/__init__.py`.
- Templates: `src/bakelib/spaces/github_actions/managed/` (`ci.yml`, `cd.yml`, `zerv-versioning-pre-release.yml`, `zerv-versioning-minimal.yml`). `security.yml` there shows the `events` block and the pin block convention; `pre-commit.yml` shows pins on steps.
- Engine: `src/bakelib/managed_content/engine.py` (`ManagedFile.insert`, `set_default`, `plan_sync`, `BlockCheck`), `content.py` (`ManagedContent.checks`), `testing.py` (`TemplateSuite`, `_read_templates`).
- Base Space: `src/bakelib/spaces/base/_managed_content.py` (`_get_read_templates()`, `_managed_content()`).
- bakefile's own repo: `bakefile.py`, `.github/workflows/ci.yml`, `.github/workflows/cd.yml`, `bake.lock`.
- Tests:
    - `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`: the sync seam (`TestSections`, `TestDeclaringJobs`, `TestVersioning`, `TestGates`, `TestEditedBlocks`, `TestUpgrade`).
    - `tests/unit/bakelib/managed_content/test_templates.py` and `expected/bakelib/spaces/github_actions/managed/`: `TemplateSuite` with its test Spaces.
    - `tests/unit/bakelib/managed_content/test_testing.py`: `ReaderSpace` tests `_get_read_templates()`.
    - `tests/unit/bakelib/spaces/base/test_managed_content.py`: `TestCiCdWorkflows`, near line 1630.
- Docs: `docs/site/bakelib/managed-content.mdx` ("What each Space manages", "The zerv flow", "Testing templates"), `docs/site/bakelib/spaces.mdx` (the `ZervFlowGitHubActionsSpace` entry), `src/bake/bakebook/README.md` (the hooks table), `GLOSSARY.md` (**Zerv flow job**), `docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md`.
- Pin bumps for bakelib's own sources: `scripts/template_pins.py`, called from `_update_template_actions()` in `bakefile.py`.
