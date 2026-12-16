# Spaces declare their GitHub labels and repository settings, written to `.github/settings.yml`

Status: ready-for-agent

Raised in the 2026-12-15 software-factory discussion; promoted from the backlog item `github-settings-labels`, which this spec replaces. Names, label colours, test seams, the absence of a load check and the CODEOWNERS docs note were approved on 2026-12-15, and a base Space ships no taste default. Auto-grilled on 2026-12-15 (see "Decisions record"). On 2026-12-15 the maintainer approved Q1 (the opt-in squash-merge Space) and every name in the spec, including `ZervFlowJob.labels`, `PRE_RELEASE_LABEL`, `DEPLOY_LABEL`, the `github-settings` step and the `repository`, `labels` and `repo` blocks.

## Problem Statement

Workflows bake writes read pull request labels, but nothing makes those labels exist. In a repo with the zerv flow, the `check-pre-release` job reads `pre-release`, and the deployment gates read `deploy` and every `deploy-<env>` label. Each repo creates these labels by hand in the GitHub UI, so a new repo silently runs with gates that can never open until someone notices and adds the label, and a typo in a hand-made label breaks the gate the same way.

Repository settings that bake's files depend on are also set by hand. The zerv flow checks the pull request title (`semantic-pull-request.yml`) and semantic-release reads conventional commit headers on `main`: the checked title is the released commit only under a squash merge that takes the pull request title. A repo that allows merge commits or rebase merges can release from commit headers nobody checked. Branches from merged pull requests pile up unless someone remembers to turn on branch deletion.

The planned Factory tasks (the `bake update` loop first) will add more labels (`bake-update`, `needs-a-human`, `blocked`), so the hand step grows with every task.

## Solution

Every Space can declare the GitHub labels and repository settings it depends on, as data, the way Spaces declare git hooks. One Space, `GitHubSettingsSpace`, writes them into `.github/settings.yml` as managed content. The Settings GitHub App ([repository-settings/app](https://github.com/repository-settings/app)), installed once per repo by hand, applies that file to GitHub on every push to the default branch.

The zerv flow's jobs carry the labels they read, so a kind of flow brings its labels with its jobs: `ZERV_CI_VERSIONING` brings `pre-release`, `ZERV_CHECK_DEPLOY_LABEL` brings `deploy`, and a repo's own deploy job brings its `deploy-<env>` label.

No shipped Space declares a repository setting by default: merge methods and branch deletion are taste, so neither `GitHubSettingsSpace` nor the zerv flow Space declares them. A repo opts in by writing them in the file's `repository` block, by declaring them in its bakebook (or a company Space) through `_get_github_repository_settings()`, or, for the squash-merge set, by listing `SquashMergeGitHubSettingsSpace`. The zerv flow docs say that squash merging with the pull request title as the commit title is expected for correct versioning.

The file keeps everything else the repo's own: its own labels, its own repository settings, and a catch-all block for `branches:` and any other key the app supports.

`bake mc sync`, `bake setup-dev` and `bake update` keep the file current through the usual managed-content sync; GitHub changes once the file reaches the default branch. A `bake setup-dev` step warns, without failing, when GitHub lacks a label the file lists (the app is likely not installed) or holds a label the file would delete.

## User Stories

1. As a repo maintainer using the zerv flow, I want the `pre-release` label to exist on GitHub without creating it by hand, so that pre-releases work in a new repo from the first pull request.
2. As a repo maintainer using a deployment gate, I want the `deploy` label created for me, so that the gated deploy job can run.
3. As a repo maintainer with per-environment deploys, I want each `deploy-<env>` label my ci deploy jobs read to be created, so that I can deploy a pull request to an environment by labelling it.
4. As a repo maintainer, I want one Space to list in my bakebook to get `.github/settings.yml`, so that adopting it is one line, like `PreCommitSpace`.
5. As a repo maintainer, I want the labels my Spaces declare written as fixed text that sync rewrites, so that a new or changed label in bakelib reaches my repo on the next `bake update`.
6. As a repo maintainer, I want an editable block for my own labels, so that labels only my repo uses (`bug`, `good first issue`) survive every sync.
7. As a repo maintainer, I want an editable block for my own repository settings, so that I can set `description:`, `topics:`, `has_wiki:` or `delete_branch_on_merge:` in the same file.
8. As a repo maintainer, I want a catch-all editable block for `branches:` and any other key the app supports, so that I can manage branch protection there without bake owning it.
9. As a repo maintainer, I want the declared labels and settings sorted by name, so that the order of my bakebook's bases never changes the file.
10. As a repo maintainer, I want `GitHubSettingsSpace` and the zerv flow to declare no repository setting of their own, so that listing them changes only the settings I or my Spaces chose.
11. As a repo maintainer using the zerv flow, I want the docs to say that squash merge with the pull request title is expected and to show how to opt into it, so that the title `semantic-pull-request` checks is the commit semantic-release reads.
12. As a repo maintainer whose company Space declares a repository setting I do not want, I want to drop it in my bakebook, so that I can opt out of one setting without forking the Space.
13. As a repo maintainer, I want to drop or replace a declared label in my bakebook, so that I can change a colour or description bakelib picked.
14. As a repo maintainer, I want sync to fail when I write a declared label or setting again in an editable block, naming it and how to drop the declared one, so that the file never holds two entries the app would fight over.
15. As a Space author, I want to declare a label from my Space through one method that composes with `super()`, so that my Space's labels reach every repo that lists it.
16. As a Space author, I want to declare a repository setting the same way, so that a setting my Space depends on, or my company's taste, travels with the Space.
17. As a Space author, I want two Spaces that declare the same label identically to produce one entry, so that shared labels need no coordination.
18. As a Space author, I want sync to fail when two Spaces declare one label with a different colour or description, naming both Spaces and both values, so that a clash is fixed in code instead of one Space silently winning.
19. As a Space author, I want the same failure when two Spaces declare one repository setting with different values, so that merge-method clashes are caught.
20. As a company Space author writing a kind of flow, I want a `ZervFlowJob` to carry the labels it reads, so that my deploy job and its `deploy-<env>` label are one value.
21. As a company Space author, I want replacing a gate at its `index()` to replace its labels too, so that changing a gate's label is one change.
22. As a company Space author, I want two flow jobs that declare one label with different values to fail sync naming both jobs and their workflow, as job-name clashes do, so that I can find the clash in my kind.
23. As a repo maintainer, I want a declared label to disappear from the file when the job that reads it leaves my flow (for example after switching to `ZERV_CI_VERSIONING_MINIMAL`), so that the file lists only labels something reads.
24. As a repo maintainer, I want labels exported as constants (`PRE_RELEASE_LABEL`, `DEPLOY_LABEL`), so that my own job that reads `pre-release` can declare the same label value without copying its colour and description.
25. As a repo maintainer adopting the Space, I want the docs to warn that the app deletes every label not in a non-empty `labels:` list, GitHub's defaults included, and to give a command that prints my current labels as YAML for the `labels` block, so that I keep the labels I want before the first merge.
26. As a repo maintainer adopting the Space, I want `bake setup-dev` to list the labels on GitHub that the file would delete, so that I see the loss on my machine before I merge.
27. As a repo maintainer, I want `bake setup-dev` to warn when a label the file lists is missing on GitHub and to link the app's install page, so that I notice when the app was never installed.
28. As a repo maintainer working offline, without `gh`, or with `gh` logged out, I want that setup-dev step to skip without a warning, so that setup-dev never fails or nags for a check it cannot run.
29. As a CI run, I want that setup-dev step to skip under GitHub Actions, so that CI makes no label API calls and needs no extra token permission.
30. As a repo maintainer, I want the docs to say the app install is a one-time manual step, where to do it and that it needs repo admin, so that I can plan for it.
31. As a repo maintainer, I want the docs to say the app applies the file only on a push to the default branch and reports no drift, so that I know a manual change in the GitHub UI stays until the next push.
32. As a repo owner, I want the docs to warn that anyone who can merge `.github/settings.yml` gets effectively admin, and to point to CODEOWNERS with required code owner review, so that I can decide how to protect the file.
33. As a repo maintainer with managed content off, I want listing `GitHubSettingsSpace` to fail at load, as other files-only Spaces do, so that I do not believe my labels are managed when nothing is written.
34. As a maintainer of a non-root bakebook, I want listing `GitHubSettingsSpace` there to fail at load naming the git root, so that the repo-level file has one owner.
35. As a repo maintainer without `GitHubSettingsSpace`, I want declared labels to change nothing, so that existing zerv flow repos keep loading and creating labels by hand until they opt in.
36. As a repo maintainer, I want a repo whose Spaces declare no label and whose `labels` block is empty to leave its GitHub labels alone, and likewise for repository settings, so that listing the Space deletes and changes nothing it was not told to.
37. As a reviewer of a pull request, I want declared label colours written in a quoted six-digit form, so that YAML never reads a colour such as `000000` as a number.
38. As a Space author, I want a label with an empty name, a colour that is not six hex digits, or a description over GitHub's 100-character limit to fail where it is declared, so that a bad label never reaches the app.

## Implementation Decisions

### Names (approved 2026-12-15)

Each name follows `docs/agents/domain.md`, `CODING_STANDARDS.md` naming and the existing `GitHubActionsSpace` / `GitHook` / `_get_git_hooks()` pattern.

- `GitHubSettingsSpace`: the Space that writes `.github/settings.yml`. It ends in `Space` and has no `Base` prefix because it works as listed. It is named after the file and the app, not after labels, since it writes repository settings too.
- `GitHubLabel`: a frozen dataclass with `name`, `color` and `description`, like `GitHook`. `color` is six hex digits without `#`, the form the app normalises to.
- `_get_github_labels()`: the declaring method on every Space, returning `list[GitHubLabel]`.
- `GitHubRepositorySetting` and `_get_github_repository_settings()`: one setting (`key`, `value`, value a `bool`, `str` or `int`) and its declaring method, returning a list. Named after the file's `repository:` key.
- `ZervFlowJob.labels`: a new optional field, a tuple of `GitHubLabel`, empty by default.
- `PRE_RELEASE_LABEL`, `DEPLOY_LABEL`: exported label constants from `bakelib.spaces.github_actions`.
- `github-settings` for the setup-dev step.
- Block names follow "Rules for templates": `repository` (the repo's own repository settings), `labels` (the repo's own labels), `repo` (catch-all). Template hooks are named for what goes in: `github_repository_settings`, `github_labels`.
- The opt-in squash-merge Space is `SquashMergeGitHubSettingsSpace` (approved 2026-12-15).

New glossary candidates for `/domain-modeling`: **Declared label** (a GitHub label a Space or a zerv flow job declares because bake's files read it) and **Declared repository setting**.

### Where the code lives

- `GitHubLabel`, `GitHubRepositorySetting` and the two declaring methods go in `src/bakelib/spaces/base/_github_settings.py`, the methods on a private mixin in `BaseSpace`'s bases, as `GitHook` and `_GitHooksSpace` sit in `base/_git_hooks.py` (`base/space.py:15`). Both dataclasses are exported from `bakelib.spaces.base` and from `bakelib`, as `GitHook` is (`src/bakelib/__init__.py:45`, `:120`, `:210`).
- `GitHubSettingsSpace` goes in `src/bakelib/spaces/misc/github_settings.py`, exported from `bakelib.spaces.misc` and `bakelib`, beside `RenovateSpace`, the other Space that writes a non-workflow file under `.github/` (`src/bakelib/spaces/misc/renovate.py`).
- Its template is `src/bakelib/spaces/misc/managed/github-settings.yml`, not `settings.yml`, following "Rules for templates": do not name a template after a tool's config file.

### Declaring

- `BaseSpace` gains `_get_github_labels()` and `_get_github_repository_settings()`, each returning an empty list, so every Space can declare (the same placement as `_get_git_hooks()`, ADR 0016). A Space extends them with `[*super()...(), ...]`; a bakebook drops or replaces one by filtering the list `super()` returns.
- They return lists, not dicts keyed by name, so that two declarations of one name both reach the writer, which can then dedupe identical ones and fail on different ones. A dict merge would let the later base win silently.
- `GitHubLabel` validates at construction: a non-empty name, a six-hex-digit colour (a leading `#` is rejected with a message saying to drop it), a description of at most 100 characters. A bad value raises where the Space declares it, as `GitHook` does (`base/_git_hooks.py:28`).
- Declarations reach GitHub only through `GitHubSettingsSpace`. Without it they are inert: no load check, unlike git hooks without a hook tool, because every existing zerv flow repo would otherwise fail to load (approved 2026-12-15).

### Labels existing code requires, which become declared labels

These are every label a bakebook or Space reads today (searched in `src/` for label reads in job text, templates and Python):

- `pre-release`: read by the `check-pre-release` job of `ZERV_CI_VERSIONING` (`target_label`). `DeployJob(when="pre-release-label" | "release-candidate")` reads the same job's outputs (`_deploy_jobs.py:27`) and already requires `ZERV_CI_VERSIONING`, so it needs no declaration of its own. The job declares `PRE_RELEASE_LABEL`.
- `deploy`: read by the `check-deploy-label` gate (`ZERV_CHECK_DEPLOY_LABEL`). The gate declares `DEPLOY_LABEL`.
- `deploy-<env>`: read by the `check-deploy-env-labels` gate (`ZERV_CHECK_DEPLOY_ENV_LABELS`) as a prefix. bakelib cannot know the env names, so the gate declares no label; the ci deploy job for an env declares its own `GitHubLabel(f"deploy-{env}", ...)` through `labels=`. The docs' `deploy(target)` example in the zerv flow section shows it.

`ZERV_CI_VERSIONING_MINIMAL`, the cd sets, the checks jobs, the generated Registry deploy jobs, `semantic-pull-request.yml`, `renovate.json5` and the Factory templates read no GitHub label. The Factory's triage "labels" are `Status:` values in `.tracker/`, not GitHub labels.

Values (approved 2026-12-15): `pre-release`, colour `fbca04`, "Version this pull request as a pre-release and run its pre-release deploy jobs"; `deploy`, colour `0e8a16`, "Run the deploy jobs gated on this label".

### Repository settings

A base Space ships no taste default (design principles, 2026-12-15). No shipped Space declares a repository setting by default: not `GitHubSettingsSpace`, not `ZervFlowGitHubActionsSpace`. The seam `_get_github_repository_settings()` stays, so a repo's bakebook, a company Space or an opt-in Space declares them. A setting a single repo wants can also go in the `repository` block as plain YAML.

The squash-merge set the zerv flow's versioning relies on, for the docs and for the opt-in Space:

| Setting                                        | Why                                                                                                                                                                           |
| ---------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `allow_squash_merge: true`                     | semantic-release reads the squash commit header on `main`.                                                                                                                    |
| `allow_merge_commit: false`                    | A merge commit releases from the branch's commit headers, which no check reads.                                                                                               |
| `allow_rebase_merge: false`                    | Same as merge commits.                                                                                                                                                        |
| `squash_merge_commit_title: PR_TITLE`          | GitHub's default (`COMMIT_OR_PR_TITLE`) uses the commit message for a one-commit pull request, so the title `semantic-pull-request` checked would not be the released header. |
| `squash_merge_commit_message: COMMIT_MESSAGES` | GitHub's own default body, written next to the title so the pair is explicit.                                                                                                 |

`delete_branch_on_merge: true` is taste too and in no shipped set: a repo writes it in its `repository` block (the docs example).

Left out on purpose: `has_issues`, `has_wiki`, `has_projects` (taste, or a later GitHub ticket tracker variant's to declare); `allow_auto_merge` (the Factory's to declare when a task needs it); vulnerability alerts and automated security fixes (a later candidate for `SecurityGitHubActionsSpace`); `default_branch`, `private`, `name` (consequential, a repo's own decision); `description`, `homepage`, `topics` (repo facts, so the `repository` block).

### Conflicts and dedupe

- The writer groups declarations by name (label name compared case-insensitively, as GitHub keeps one label per name regardless of case; setting key exactly). Identical declarations collapse to one entry.
- Two declarations of one name with different values fail `bake mc sync` (and every command that syncs) with a `ManagedContentError` naming both declarers and both values, worded like the zerv flow job-name errors, and saying to drop one in the declaring method.
- A declarer is a Space class. The writer finds each Space's own declarations by walking the bakebook's MRO: for each class that overrides the declaring method, its own entries are what its call returns minus what the next overriding class's call returns. For labels from the flow, `ZervFlowGitHubActionsSpace` first checks its own jobs and fails naming the workflow and both job names, as `_declared_jobs` does (`zerv_flow.py:267`), so a clash inside one kind names jobs, not the flow Space.
- A label name (case-insensitively) or setting key written in the `labels` or `repository` block that is also declared fails sync, naming it and saying to drop the declared one in the bakebook to keep the written one. This is a managed-content check, as `_check_block_jobs` is for zerv flow job names (`zerv_flow.py:302`, wired through `content.checks` at `:503`). The `repo` catch-all is not parsed.

### Zerv flow jobs

- `ZervFlowJob` gets the `labels` field with an empty default, so every existing `ZervFlowJob(name, text)` keeps working.
- `ZERV_CI_VERSIONING`'s `check-pre-release` and the `check-deploy-label` gate are built from their YAML files and then given their labels in Python; the YAML job files stay job text only.
- Every place the flow rebuilds a job keeps the original job's labels: `_caller_job` for the `test` and `lint` callers (`zerv_flow.py:257`, which today builds `ZervFlowJob(job.name, text)`) and the generated deploy jobs (`:388`, which carry none).
- `ZervFlowGitHubActionsSpace._get_github_labels()` adds the labels of every job in ci and cd of `_get_zerv_flow_jobs()`, plus the `super()` list. It does not override `_get_github_repository_settings()`.

### The managed file

- `GitHubSettingsSpace` builds on `BaseSpace`, sets `files_only = True` and `repo_root_only = True`, and manages `.github/settings.yml` from one template.
- Shape of the rendered file (a shape, not template text):

```text
<managed header>
repository:
    <declared settings, sorted by key: fixed text>
    # your own repository settings go below
    <editable block `repository`>

labels:
    <declared labels, sorted by name: `- name:`, quoted `color:`, `description:`, fixed text>
    # your own labels go below
    <editable block `labels`>

# your own settings go below, such as branches:
<editable block `repo`>
```

- The declared entries are inserted at the `github_repository_settings` and `github_labels` template hooks, sorted, as `PreCommitSpace` inserts declared git hooks.
- With nothing declared and an empty block, `repository:` and `labels:` each hold YAML null. That is the bare `GitHubSettingsSpace`'s file. The app's labels plugin skips a null list and changes nothing on GitHub; an empty list (`labels: []`) would delete every label, so the template never renders one. A null `repository:` makes the app send only the repo's current name to "Update a repository", which changes nothing (see Further Notes).
- The template follows "Rules for templates": fixed comment lines separate the blocks, oxfmt style, no `(editable)` comments, the `repo` catch-all last.

### The setup-dev step

- `GitHubSettingsSpace` adds a `github-settings` setup-dev step at `project`, tier `project`, run alone after the install batch.
- It returns `Skip` under GitHub Actions and when `gh` is not on the path. Otherwise it makes one call, `gh label list --json name --limit 1000`; a failed call (logged out, offline, no GitHub remote) returns `Skip` with gh's first error line. `Skip` adds no warning to the run summary.
- It reads `labels:` from the written `.github/settings.yml` with PyYAML, as `PreCommitSpace` reads its config (`git_hooks/pre_commit.py:84`), and compares names exactly, as the app does:
    - `labels:` is null: no comparison, since the app changes no label. The step passes.
    - Labels the file lists that GitHub lacks: `Warn` that the app applies the file only after it reaches the default branch, and if it already has, the app is likely not installed, with the install link.
    - Labels GitHub has that the file lacks: `Warn` that the app deletes them on the next push to the default branch, naming them, and pointing to the `labels` block.
- It never fails setup-dev and writes nothing. It is not an Opt-in step: no bake command performs the install.

### App install detection: recommendation

No `bake lint` step. Reasons, from what the GitHub API allows:

- GitHub has no endpoint that tells a user token or the Actions `GITHUB_TOKEN` whether an app is installed on a repo: the repository installation endpoint needs the app's own JWT, and the user installations endpoint needs a token issued for that app.
- The only cheap evidence is indirect: GitHub's labels match the file. That evidence is wrong on any branch that changes the file before merge, so a lint step would fail every such pull request, and in CI it would need `issues: read` or `pull-requests: read` added to `lint.yml`.
- So the check is the warn-only `github-settings` setup-dev step above: one API call, on a developer's machine, never failing.

### Docs

A new "GitHub settings" part of `docs/site/bakelib/managed-content.mdx`, with a row in "What each Space manages"; `GitHubSettingsSpace` in the prebuilt Spaces list of `docs/site/bakelib/spaces.mdx`, in its "root bakebook only" list, and the step's row in the setup-dev table there. The part says, in this order:

1. Install the Settings app on the repo (needs repo admin), once, before merging the file: <https://github.com/apps/settings>.
2. First adoption deletes labels: once `labels:` is a list, the app deletes every label not in it, GitHub's defaults included, on the first push to the default branch after install. Before merging, copy each label to keep into the `labels` block; give a `gh label list --json name,color,description` command with a `--jq` filter that prints them as entries. `bake setup-dev` lists the labels the file would delete.
3. The file applies only on a push to the default branch; a change made in the GitHub UI stays until the next push, and the app reports no drift.
4. Security: anyone who can merge `.github/settings.yml` gets effectively admin. The app's own advice is a CODEOWNERS line for the file plus required code owner review on the default branch; bake does not manage CODEOWNERS.
5. How a Space declares a label or setting, how a bakebook drops or replaces one, how a flow job carries labels, and the conflict errors.
6. Repository settings: bakelib declares none by default. How a repo opts in, with one example each:
    - one repo: write the keys in the `repository` block (`delete_branch_on_merge: true`, or the squash-merge set);
    - every repo built on a company Space: declare them in that Space's `_get_github_repository_settings()`;
    - the squash-merge set: list the opt-in Space.
7. `branches:` goes in the `repo` block; rulesets are not covered (the app's ruleset support is experimental).

In "The zerv flow" section of `managed-content.mdx`, one paragraph: the flow expects squash merging with the pull request title as the commit title for correct versioning, since `semantic-pull-request.yml` checks only the pull request title and semantic-release reads the commit header on the release branch. It links to item 6 for how to set it, and the `deploy(target)` example gains `labels=(GitHubLabel(f"deploy-{target}", ...),)` (ci only).

## Testing Decisions

- A good test drives a public seam and checks what a user sees: the written `.github/settings.yml` parsed as YAML, the error message of a failed sync, the run summary of setup-dev. No test reads private helpers or the MRO walk directly.
- **Seam 1, managed-content sync (the main one).** A temp project with a bakebook built from `GitHubSettingsSpace`, a test Space that declares labels and settings, and the zerv flow; run sync; assert the parsed file. Covers: the bare Space writing null `repository:` and `labels:`; the zerv flow adding labels but no repository setting; declared labels from flow jobs (`pre-release`, `deploy`, a `deploy-staging` job label); sorting independent of base order; dedupe; both conflict errors (Spaces and flow jobs); the block clash error, including a case-only difference; a dropped declaration; block edits surviving a second sync; files-only and repo-root-only load failures. Prior art: `tests/unit/bakelib/spaces/git_hooks/test_pre_commit_config.py` (declared hooks rendered, base-order independence, options surviving a sync) and the job-name clash tests in `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`.
- **Seam 2, `TemplateSuite`.** Add the template to `tests/unit/bakelib/managed_content/test_templates.py` with expected files for the bare Space and for a test Space that composes it with a flow kind, the gates and a declared setting, plus the block-name snapshot. It checks oxfmt, defaults read-back and a stable second sync.
- **Seam 3, construction of `GitHubLabel`.** Invalid names, colours and descriptions raise. Prior art: `GitHook` stage validation tests.
- **Seam 4, the setup-dev step.** Through `bake setup-dev` on a mock context with `gh` output stubbed: the skip cases (GitHub Actions, no `gh`, a failed `gh` call), no comparison with null `labels:`, the missing-label warning, the would-delete warning, no warning when they match. Prior art: `tests/unit/bakelib/spaces/git_hooks/test_pre_commit_space.py` (mock context, asserting commands run) and `tests/unit/bakelib/spaces/base/test_opt_in_step.py` (report-only steps).
- The opt-in Space gets a seam 1 case (its five settings written) and a seam 2 expected file.
- No test calls GitHub or the app; the app's behaviour is recorded under Further Notes.

## Out of Scope

- Seeding the file from the live labels (`gh label list`) at sync: the maintainer decided against it. The setup-dev step and the docs cover first adoption instead.
- Any repository setting declared by a shipped Space by default, merge methods and `delete_branch_on_merge` included: taste, so opt-in only.
- Managing `branches:`, rulesets, collaborators, teams, milestones or environments: they go in the `repo` block by hand.
- CODEOWNERS: a docs note only.
- Automating the app install, or any `bake lint` check for it.
- A check that the repo's live merge settings match what the zerv flow expects.
- `_extends` (inheriting a base config from another repo).
- The Factory task labels (`bake-update`, `needs-a-human`, `blocked`): their Spaces declare them through `_get_github_labels()` when those tasks are built.
- A load check that fails when labels are declared without `GitHubSettingsSpace`.
- Labels declared by non-root bakebooks or collected across a MetaBakebook's SubBakebooks.

## Decisions record

The auto-grill of 2026-12-15 settled these without the maintainer; each names its source. The maintainer's own answers are in the design-answers log.

- No shipped Space declares a repository setting; the seam stays: design principles 2026-12-15 (a base ships no taste default) and the maintainer's ruling that squash-only merges are taste.
- An opt-in Space for the squash-merge set is worth shipping: design principles 2026-12-15 ("an opinionated feature is opt-in. It is offered to anyone who wants it", naming the merge settings). Its name and shape go to the maintainer (Q1).
- `delete_branch_on_merge` gets no opt-in Space: one key a repo writes in its `repository` block; "Rules for templates" (a value a repo may tune is an editable block).
- The squash-merge note goes in the zerv flow docs, not in `ZervFlowFactory`'s `CONTRIBUTING.md` text: `src/bakelib/factories/_docs/base-factory.md` ("Not in this part: the commit message convention and the merge method").
- Module placement: `misc/github_settings.py`, beside `RenovateSpace`; dataclasses and declaring methods in `base/`, beside `GitHook` (file:line above).
- Template file name `github-settings.yml`: "Rules for templates", do not name a template after a tool's config file.
- A null `repository:` is safe: the app's `lib/plugins/repository.js` (read 2026-12-15).
- `squash_merge_commit_title` and `squash_merge_commit_message` reach GitHub: the repository plugin passes every key to "Update a repository". Settles the check the spec had left to the first ticket.
- Label names: case-insensitive for bake's own conflict and block checks (GitHub keeps one label per name regardless of case); exact in the setup-dev comparison, as the app's comparator is (`lib/plugins/labels.js`).
- The setup-dev step makes no would-delete comparison when `labels:` is null: the app's `lib/plugins/diffable.js` skips a null list. Without it, the bare Space would warn about deleting every label it never touches.
- The setup-dev step makes one `gh` call and treats its failure as `Skip`, dropping the separate `gh auth status` and remote checks: story 28 (never fail or nag), fewer subprocesses.
- Flow rebuilds keep labels at `_caller_job` and leave generated deploy jobs without labels: `zerv_flow.py:257`, `:388`; those jobs read no label.

## Further Notes

From ticket 01 (2026-12-15): the steering check of `bake lint` fails `docs/site/bakelib/managed-content.mdx` on any code span `.github/settings.yml`, since this repo has `.github/` and no such file. The docs there write "`settings.yml` in `.github/`" instead; later tickets' docs in that file need the same. Declared names and descriptions are written plain when YAML reads them back unchanged, else as a double-quoted string, so a label named `on` or a description holding `: ` keeps its text.

From ticket 03 (2026-12-15): the flow's label clash check covers ci and cd together, not only one workflow: two jobs in one workflow fail naming that workflow and both jobs, and a ci job and a cd job that declare one label differently fail naming each job with its workflow. The check runs only when `_get_github_labels()` is called, so a flow without `GitHubSettingsSpace` never fails on it. The docs' `deploy()` example takes `ci=True` to add the `deploy-<target>` label to the ci job only.

From the review fixes (2026-12-15): `gh label list --json` exits 0 and prints nothing for a repo with no labels, which the setup-dev step reads as an empty list. The step also returns `Skip` with a reason when `.github/settings.yml` does not exist, cannot be read, is not valid YAML or holds a `labels:` that is not a list. Only a null or missing `labels:` passes with no comparison. A setting declared as `True` and as `1` is a clash. The rules for equal names, equal values and a clash live in `src/bakelib/spaces/base/_github_settings.py`, for Spaces and flow jobs alike.

From the follow-up after the maintainer tried it (2026-12-16). This supersedes the placement in "Where the code lives" and "Declaring", and the quoting note from ticket 01:

- `BaseSpace` declares nothing for GitHub. `_get_github_labels()` and `_get_github_repository_settings()` are on the private `_GitHubDeclarationsSpace`, which only `ZervFlowGitHubActionsSpace` and `GitHubSettingsSpace` extend. A Space that declares a label or setting extends `GitHubSettingsSpace` or `SquashMergeGitHubSettingsSpace`. The flow does not, so a flow repo gets the file only by listing one of those two.
- All of it, the template included, lives in `src/bakelib/spaces/github_settings/`, not in `base/` and `misc/`. `bakelib` exports the same names; `bakelib.spaces.base` and `bakelib.spaces.misc` no longer do.
- Declared text is always written in double quotes, because js-yaml reads text such as `1e3` as a number where PyYAML reads text. Booleans and integers are not quoted.
- `GitHubLabel` lower-cases its colour.
- A sync stopped by a block that repeats a declaration still writes `bake.lock`, so dropping the declaration and syncing again keeps the written entry. The same holds for a zerv flow job; when the dropped job is the last in its section, the error also says to set `shown`.
- Declaration clashes are checked in `_managed_content()`, not while the files are assembled, so `bake setup-dev` reports them on `managed-content-sync` and not on `apply-migrations`.
- The setup-dev step says to rename a GitHub label that differs from one in the file only by case.
- Kept as built: the clash check skips a block with invalid YAML, ci jobs are checked against cd jobs, and a dry run makes the read-only `gh label list` call.

Facts about the Settings app, read in its docs and source on 2026-12-15 (`lib/settings.js`, `lib/plugins/diffable.js`, `lib/plugins/labels.js`, `lib/plugins/repository.js`, `docs/plugins/*.md`):

- Labels are a diffable plugin matched by exact name (`existing.name === attrs.name`): every label missing from a non-null `labels:` list is deleted on sync, GitHub's defaults and hand-made labels included. A null `labels:` makes the plugin do nothing.
- The labels plugin strips a leading `#` and left-pads a short colour with zeros; a colour with `#` must be quoted in YAML.
- `new_name` renames a label. Not used by declared labels; a repo may use it in its block.
- The `repository` plugin sends every key, apart from `topics` and the two security toggles, to the "Update a repository" API, with `name` defaulting to the repo's current name. So `squash_merge_commit_title` and `squash_merge_commit_message` pass through, and a null `repository:` sends only the current name, which changes nothing.
- An unknown top-level key throws in the app (`Settings.PLUGINS[section]` is undefined), so the `repo` block must hold only keys the app knows.
- `branches:` runs after the other sections; ruleset support is experimental with breaking changes expected ([repository-settings/app#732](https://github.com/repository-settings/app/issues/732)).
- No secrets and no Actions variables are managed.
- Anyone who can merge `settings.yml` gets effectively admin (README, "Security Implications"); the app recommends CODEOWNERS plus required code owner review.
- Changes apply on push to the default branch only, with no drift report.
- `_extends` inherits a base config from another repo; `labels` and `branches` merge by name.

## Answered by the maintainer (2026-12-15)

**Q1. Ship an opt-in Space for the squash-merge set?** Yes: `SquashMergeGitHubSettingsSpace`, built on `GitHubSettingsSpace` the way `SecurityGitHubActionsSpace` builds on `GitHubActionsSpace`, declaring the five settings in the table above and nothing else, in `misc/github_settings.py`. A repo lists it in place of `GitHubSettingsSpace`. `delete_branch_on_merge` stays out of it (a one-line block entry). Covered: its export, its seam 1 and seam 2 tests, its row in "What each Space manages" and the root-only list, and item 6 of the docs plan.
