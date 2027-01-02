# bakefile

A Python task runner (Make/Justfile alternative) where tasks are methods on reusable, composable classes. Terms such as Bakebook, Space and Factory are in the Shared glossary; this file holds the rest.

## Language

**bakefile**:
The product: the PyPI package and this repository, never the file or the management command.
_Avoid_: "the bakefile" for the file, "bakefile project"

**`bakefile.py`**:
The user's task definition file, the Python equivalent of a Makefile, always written with the extension.
_Avoid_: `bakefile` (bare), Makefile

**`bake` CLI**:
The command that loads a `bakefile.py` and runs its Bakebook commands.

**`bakefile` CLI**:
The command that manages `bakefile.py` files and their environments.
_Avoid_: `bakefile` (bare)

**bakelib**:
The optional library of prebuilt Spaces and utilities, an extension built on `bake` that `bake` never imports.

**Global `bakefile.py`**:
The `bakefile.py` in the user's global bake directory, with commands usable from any directory.
_Avoid_: global bake, global config, user bakefile

**Downstream repo**:
A repo whose `bakefile.py` uses bakelib.
_Avoid_: child repo, consumer repo

**Dry run**:
A run under `bake -n` that shows what the real run would do and does none of it. It may run what the preview needs, such as syncing dependencies or listing files. Not `deploy --dry-run`, which runs the Registry tool's own check.
_Avoid_: preview, simulation, plan (a stepped command's `--plan`)

**Project folder**:
The folder, relative to its Bakebook, where one stack Space finds its manifest and runs its tool, such as `rust/` for RustSpace in a repo with one folder per language.
_Avoid_: project dir (in prose), project root, Project-level (a kind of `bakefile.py`)

**Lazy**:
Deferred until it is needed, and run once, as `lazy_init` runs at a bakebook's first command and never again.
_Avoid_: deferred (for work that may run twice), on demand

## Bakebook kinds

**Root bakebook**:
A Bakebook whose `bakefile.py` sits at a git root, or in no git repo, so it owns the repo-level content such as managed files, git hooks and workflows.
_Avoid_: main bakebook, top-level bakebook

**Non-root bakebook**:
A Bakebook whose `bakefile.py` sits below the git root, such as one per service directory, leaving repo-level content to the Root bakebook.
_Avoid_: sub bakebook (clashes with SubBakebook), service bakebook, nested bakebook, child bakebook

**Utils**:
A reusable Bakebook, not a Space, that adds one capability (such as clean or secrets) to any Bakebook.
_Avoid_: helper, Tools, Mixin

**Vars**:
A reusable Bakebook that holds variables only.
_Avoid_: EnvVars, Settings, Mixin

**Mixin**:
A named set of values for one choice that several Bakebooks share, listed before the class it sets. It is not a Bakebook itself.
_Avoid_: Vars, field bundle, preset

**Hook class**:
A class that holds only the default of a hook shared by classes with no other common base to hold it. It is not a Bakebook itself.
_Avoid_: hook (bare; also a git hook), Mixin

**Env**:
A deployment environment a project runs against, such as dev, staging or prod.
_Avoid_: environment variables, Python environment (for this word)

**Env Bakebook**:
A Bakebook bound to one Env; an `EnvBakebooks` holds one per Env and picks which one runs.
_Avoid_: environment family, Env mixin

**MetaBakebook**:
A Bakebook that runs commands in the SubBakebooks below it, each in its own `bake` process.
_Avoid_: orchestrator (a Factory part), workspace, monorepo, collection, member, child bakefile

**SubBakebook**:
The Bakebook of a `bakefile.py` below a MetaBakebook, run but never imported by it. Written sub-Bakebook in running prose.
_Avoid_: child bakefile, child, member, workspace, subproject

**Foreach command**:
A command a MetaBakebook declares for `bake foreach` to run in its SubBakebooks.
_Avoid_: allowed command

**Deployable**:
Something a project builds and then deploys; a Library and a Service are its two kinds.
_Avoid_: artifact (a GitHub workflow artifact), package, app, release

**Library**:
A Deployable deployed to a Registry for others to install, such as a wheel or a crate.
_Avoid_: package (a Python package)

**Service**:
A Deployable that runs in an Env, such as infra or a container image.
_Avoid_: app

**Registry**:
Where a Library is deployed for others to install, such as PyPI, TestPyPI, crates.io or npm.
_Avoid_: index, a service's image registry

**Test registry**:
A Registry that takes a Library's upload to try it, such as TestPyPI or a local Verdaccio.
_Avoid_: staging registry

**Rehearsal**:
A full release to a Test registry, then an install from it, to catch packaging breaks in CI. It does not gate the real upload.
_Avoid_: dry run (no upload at all), smoke test

**Publish phase**:
A group of a Library's packages that must all be on the Registry before the next group starts, such as per-platform binaries before the package that depends on them.
_Avoid_: batch, stage

## Steps

**Step**:
A named, timed unit of a command's work with its own pass or fail line. An init step and a lazy-init step are kinds of step that print no pass or fail line.
_Avoid_: group, section, task (a bake command)

**Fold**:
A passing step's row closing to one line, `✓ name  time`, and dropping the step's output. A step that keeps its output on a pass, such as a test run's, does not fold; under `-v` no step folds.
_Avoid_: collapse (the run layer's internal word), hide, quiet

**Init step**:
A named step of a bakebook's own set-up that runs when the bakebook is constructed, for every env, in the phases set, resolve and validate. It passes or raises, and is untimed and unlisted.
_Avoid_: init hook, post-init

**Lazy-init step**:
A named step of a bakebook's heavy or side-effect set-up that runs from `lazy_init`, once, at the bakebook's first command. It is declared with `InitStep`, as an init step is. The first holds `lazy_setup_logging`. It passes, raises, returns Warn (a run summary warning, then the next step) or returns Skip (quiet).
_Avoid_: lazy hook, startup step

**Stepped command**:
A command built from named steps that a project can add to, replace or drop by name, such as lint, setup-dev and update.

**Opt-in step**:
A setup-dev step that only checks and reports, because its action needs access only some developers have; its own command performs the action.
_Avoid_: maintainer step

**Join**:
To make one stepped command from the steps of others, in the order given, as one collection with one plan, one tally and one tier list.
_Avoid_: compose, chain, nest, merge

**Tier**:
A level of a stepped command, which decides whether a step runs (lint: fast, slow; test: unit, integration, e2e). A step belongs to one tier or several, and runs when any of them is selected. A run selects every tier up to a point, the default tier unless told otherwise.

**Phase**:
A named part of a stepped command's run that holds steps. Phases run in series: a step starts only after every step of the earlier phases has finished.
_Avoid_: checkpoint, stage, priority, hook, fixed-point step

**Context**:
Something a stepped command holds open across the steps of one or more phases and closes afterwards, such as a cloud impersonation or a version written into a file. The object bake passes to a command is written `ctx`, never "context".
_Avoid_: scope, wrapper, fixture

**Companion step**:
A step selected whenever a step it waits for is selected, whatever the tiers and `--include` pick, and still run after a `--fail-fast` stop, such as `check-deploy`'s `record-event` step.
_Avoid_: hook, follower

**CI step**:
A named step a stack Space adds to the shared test or lint workflow.
_Avoid_: job (a CI step is one step inside a job)

## Managed content

**Managed content**:
Content in a project's files that a Space owns, so every project using the Space carries the same version.
_Avoid_: generated file, snippet

**Template**:
The source of a managed file: the text of the Space that declares it plus what child Spaces add.
_Avoid_: blueprint, skeleton

**Template hook**:
A named spot in a template where child Spaces add text.
_Avoid_: hook (bare), insertion point, slot, fragment

**Takeover**:
Bake starting to manage a file that exists without the managed header.
_Avoid_: adoption, import

**Detached file**:
A managed file the project owns by hand: its Spaces still declare it, but bake neither writes, checks nor deletes it.
_Avoid_: unmanaged file, ejected file

**Local file**:
A developer's own gitignored file, such as `.env`, that `bake clean` keeps and each new worktree receives a copy of.
_Avoid_: untracked file, private file

**Drift**:
A difference between the managed content on disk and what its Spaces would write now.
_Avoid_: out of sync, stale

## Git hooks

**Git hook**:
A command a Space declares to run on the whole repo at one or more git stages, in no hook tool's format.
_Avoid_: hook (bare), pre-commit hook

**Hook tool**:
The one Space a bakebook lists to install and run its git hooks, such as `PreCommitSpace`.
_Avoid_: hook manager, hook runner

## GitHub settings

**Declared label**:
A GitHub label that a Space or a zerv flow job declares because a workflow reads it or a tool in that workflow adds it.
_Avoid_: managed label, required label, bake label

**Declared repository setting**:
A GitHub repository setting, such as a merge method, that a Space declares for every repo listing it.
_Avoid_: managed setting, repo option, default setting

**Declared ruleset**:
A GitHub repository ruleset that a Space declares through `_get_github_rulesets()`, such as the rulesets that keep a deploy job's write token off the default branch and the release tags.
_Avoid_: branch protection (GitHub's older feature), managed ruleset

## Environments and releases

**Bakefile-level**:
A `bakefile.py` with its own PEP 723 inline metadata and its own Script environment.
_Avoid_: standalone (in prose), script mode

**Project-level**:
A `bakefile.py` with no inline metadata, using the surrounding project's environment.

**Script environment**:
The Python environment uv keeps in its cache for one Bakefile-level `bakefile.py`, identified by that file's path.
_Avoid_: isolated environment, file-isolated venv, Env (a deployment environment)

**Orphaned script environment**:
A Script environment whose `bakefile.py` was in a folder that no longer exists, such as a deleted worktree.
_Avoid_: dead, unused or stale environment

**Zerv flow**:
The versioning and release flow where zerv versions every pull request and semantic-release cuts releases on the main branch from conventional commits.
_Avoid_: release flow, CI/CD (bare)

**Beta**:
A pre-release of the next version, published from a pull request from `develop` or a `beta/N` branch into `main`, for downstream repos to try breaking changes before they reach `main`. zerv numbers it `b1` on `develop` and `b` plus `N` on `beta/N`, as in `0.0.95b2.post3`.
_Avoid_: preview, alpha, dev release

**Release candidate**:
An optional pre-release after a beta, published from a pull request from a `release/N` branch into `main`, for when the beta needed large fixes. zerv numbers it `rc` plus `N`, as in `0.0.95rc1.post3`.
_Avoid_: RC (in prose), release branch

**Version source**:
A manifest from which a stack Space reads and into which it writes the project's version, such as `Cargo.toml`, `pyproject.toml` or `package.json`.
_Avoid_: version file

## Deploy events

**Deploy event**:
One JSON record of a `deploy` or `check-deploy` run, in GitHub Actions, in another CI or locally, of kind `deployed`, `check-passed` or `check-failed`, which the command pushes to the Storage branch and from which `bake deploy-report` computes the DORA metrics.
_Avoid_: deployment (a GitHub Deployment), release, deploy record

**Deploy unit**:
One thing a repo deploys and DORA measures on its own, such as a service, a package, a site or a stack, stored as an event's `unit` field and given by `_get_deploy_unit()`; it never holds the Env, so deploys are counted per (unit, Env). A Non-root bakebook's is its folder from the git root, such as `services/api`, unless it sets `service_name`.
_Avoid_: bare "unit" in prose (it also names the unit test tier), component, app

**Storage branch**:
The orphan branch, `bake-data` by default (`bake_data_branch`), that holds only data such as deploy events under `deploys/`, written by the storage helper and never merged.
_Avoid_: events branch

**CI context**:
What bake reads from the CI that runs it to record and report deploy events: the run's identity and URL, the CI's server URL, whether a run's event name is a pull request's, the summary file, the committer and the pull request ref, given by `_get_ci_context()`.
_Avoid_: CI provider, CI adapter

**Event source**:
Where a Deploy event's run happened, detected from the environment and stored as `source`: `github-actions`, `ci` (another CI) or `local`.
_Avoid_: origin (a git remote), provider

**Root check**:
A check step of the root's `check-deploy`, from `_get_root_check_deploy_steps()`, that checks every Deploy unit or, as a `RootCheckStep` with `units=`, only those it names; its run records one event per covered unit.
_Avoid_: repo check, global check

**Pending event**:
A Deploy event whose local push failed, kept in `.git/bake/deploy-events/` under the clone's common git dir until the next record step in that clone pushes it.
_Avoid_: queued event, unsent event

## Secrets

**Seed secret**:
The credential a secret backend needs before it can return any other secret, such as a Bitwarden access token.
_Avoid_: bootstrap secret, master token

**Fetch function**:
A callable that obtains one secret's value from its origin, such as a remote vault.
_Avoid_: provider, loader

**Store**:
Where bake keeps secret values on this machine: the system keyring, or `fnox.local.toml` with `FnoxSpace`.
_Avoid_: secret store, vault

**Refreshable cache**:
A disposable local layer over fetch functions that stores secret values with an optional TTL.
_Avoid_: vault

## Factories

**Factory task**:
One kind of agent run a Factory starts on a ticket or pull request, such as implement or review.
_Avoid_: task (a bake command), job, agent workflow
