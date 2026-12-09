# bakefile

A Python task runner (Make/Justfile alternative) where tasks are methods on reusable, composable classes. The Shared glossary defines Bakebook, Space, Managed file, Editable block and the Factory terms; this file holds bakefile's own.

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

**Invocation directory**:
The directory the user ran `bake` or `bakefile` from, as opposed to the directory of the `bakefile.py` the commands run in.
_Avoid_: cwd, user working dir

**Downstream repo**:
A repo whose `bakefile.py` uses bakelib.
_Avoid_: child repo, consumer repo

**Staging package**:
A downstream repo's `bakelib_next/` package, holding bakelib changes it uses before a bakefile release ships them.
_Avoid_: shim, vendored bakelib

## Bakebook kinds

**Root bakebook**:
A Bakebook whose `bakefile.py` sits at a git root, or in no git repo, so it owns the repo-level content such as managed files, git hooks and workflows.
_Avoid_: main bakebook, top-level bakebook

**Non-root bakebook**:
A Bakebook whose `bakefile.py` sits below the git root, such as one per service directory, leaving repo-level content to the Root bakebook.
_Avoid_: sub bakebook (clashes with SubBakebook), service bakebook, nested bakebook, child bakebook

**Utils**:
A reusable Bakebook, not a Space, that adds one capability (such as clean or secrets) to any Bakebook. Class names end in `Utils`.
_Avoid_: helper, Tools, Mixin

**Vars**:
A reusable Bakebook that holds variables only. Class names end in `Vars`.
_Avoid_: EnvVars, Settings, Mixin

**Env**:
A deployment environment a project runs against, such as dev, staging or prod.
_Avoid_: environment variables, Python environment (for this word)

**Env Bakebook**:
A Bakebook bound to one Env; an `EnvBakebooks` holds one per Env and picks which one runs. Class names end in `EnvBakebook`.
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

**Service**:
Something a project builds and deploys instead of publishing, such as infra or a container image.
_Avoid_: app

**`Base` prefix**:
Marks a reusable Bakebook that does not work on its own until the user adds to it, such as `BaseSpace`. A class complete as it is has no `Base`, even when others build on it.

**`Factory` suffix**:
Marks a Space that sets up part of a Factory, such as `BaseFactory` or `LocalMarkdownTrackerFactory`, in place of the `Space` suffix.
_Avoid_: `FactorySpace`, `...TrackerSpace`

A reusable Bakebook that fits none of Space, Utils, Vars or Env Bakebook ends in `Bakebook`.

**Excluded command**:
An inherited command a Bakebook drops by naming its method in `__exclude_command_methods__`.
_Avoid_: stub, disabled command

## Steps

**Step**:
A named, timed unit of a command's work with its own pass or fail line.
_Avoid_: group, section, phase, task (a bake command)

**Step outcome**:
How a step ended: passed, warned, skipped or failed.
_Avoid_: step result, status (bare)

**Stepped command**:
A command built from named steps that a project can add to, replace or drop by name, such as lint, setup-dev and update.

**Join**:
To make one stepped command from the steps of others, in the order given, as one collection with one plan, one tally and one tier list.
_Avoid_: compose, chain, nest, merge

**Joined command**:
A stepped command made by a join, such as `bd` from `build` and `deploy`.
_Avoid_: composite command, parent command, pipeline

**Member command**:
A stepped command whose steps a joined command takes. A plain command is never one.
_Avoid_: member (bare, outside a message about a join), sub-command, child command

**Lint step**:
A step of `bake lint`.
_Avoid_: lint hook, check (bare)

**Tier**:
The level of a stepped command a step belongs to, which decides whether it runs (lint: fast, slow). A run selects every tier up to a point, the default tier unless told otherwise.

**Checkpoint**:
A named point in a stepped command's run: its steps start only after every step at earlier checkpoints has finished.
_Avoid_: stage, priority, hook, fixed-point step

**Context**:
Something a stepped command holds open across the steps of one or more checkpoints and closes afterwards, such as a cloud impersonation or a version written into a file. It opens before its first selected step and closes after its last. The object bake passes to a command is written `ctx`, never "context".
_Avoid_: scope, wrapper, fixture

**Parallel step**:
A step safe to run at the same time as the parallel steps next to it in the same checkpoint.

**Interactive step**:
A step that may prompt, so it runs alone with the terminal attached.

**Machine lock**:
A name a step holds while it runs, shared by every bake process of the user on the machine, for steps that change state outside the project.
_Avoid_: lock (bare), global lock, resource lock

**CI step**:
A named step a stack Space adds to the shared test or lint workflow.
_Avoid_: job (a CI step is one step inside a job)

**Batch**:
Several commands run as one unit, in parallel or in order, each under its own name, and reported together.
_Avoid_: task group, job, fan-out, task (bare, for one entry)

**Run summary**:
The lines a command sets aside during one bake invocation, printed together as the last output before bake exits.
_Avoid_: summary (bare)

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

**Bakefile value**:
A spot in a template that bake fills with a value from the Space, rewritten on every write.
_Avoid_: slot, placeholder, variable (bare)

**`bake.lock`**:
The file at a project's root that records which managed files bake wrote and the editable blocks the project changed.
_Avoid_: lock (bare), lockfile, manifest, state file

**Takeover**:
Bake starting to manage a file that exists without the managed header.
_Avoid_: adoption, import

**Detached file**:
A managed file the project owns by hand: its Spaces still declare it, but bake neither writes, checks nor deletes it.
_Avoid_: unmanaged file, ejected file

**Drift**:
A difference between the managed content on disk and what its Spaces would write now.
_Avoid_: out of sync, stale

**Files-only Space**:
A Space whose only job is writing managed files, such as security or Renovate.
_Avoid_: managed-content Space, file Space

## Git hooks

**Git hook**:
A command a Space declares to run on the whole repo at one or more git stages, in no hook tool's format.
_Avoid_: hook (bare), pre-commit hook

**Hook tool**:
The one Space a bakebook lists to install and run its git hooks, such as `PreCommitSpace`.
_Avoid_: hook manager, hook runner

**Hook script**:
The file in `.git/hooks/` that git runs at one stage.
_Avoid_: git hook (the declared command, not the file)

## CI and releases

**Zerv flow**:
The versioning and release flow where zerv versions every pull request and semantic-release cuts releases on the main branch from conventional commits.
_Avoid_: release flow, CI/CD (bare)

**Zerv flow job**:
A job in the zerv flow's ci or cd workflow that its Space owns and rewrites on every sync. A job the repo writes by hand is not one.
_Avoid_: flow job (bare), stack job, space job, CI job (bare)

**Zerv flow section**:
One of the five ordered groups of jobs in the zerv flow's ci or cd workflow: Versioning, Checks, Deployment with environment, Deployment without environment and Extra.
_Avoid_: stage, group, verification

**Deployment with environment**:
A deployment into an Env, replacing the version running there.
_Avoid_: environment deployment, deployment (bare)

**Deployment without environment**:
A deployment that targets no Env, so each version lands beside the earlier ones, such as publishing a package.
_Avoid_: publish (as the general word), no-env deployment, deployment (bare)

**Beta**:
A pre-release of bakefile published from `develop` into a `release/N` branch, before the Release candidate of the same patch.
_Avoid_: preview, pre-release (bare)

**Release candidate**:
A pre-release of bakefile published from a `release/N` branch into `main`.
_Avoid_: preview, pre-release (bare)

**Git version**:
The version a Space reads from git tags when it has no version source.
_Avoid_: tag version, default version

**Version source**:
A file a Space reads its version from, such as `pyproject.toml` or `Cargo.toml`.
_Avoid_: version provider, version file

**Migration**:
A one-off change a Space ships to move projects off something it no longer wants, removed after its expiry date.
_Avoid_: upgrade step, codemod

## Python environments

**Bakefile-level**:
A `bakefile.py` with its own PEP 723 inline metadata and an isolated environment.
_Avoid_: standalone (in prose), script mode

**Project-level**:
A `bakefile.py` with no inline metadata, using the surrounding project's environment.

**Target Python**:
The interpreter a `bakefile.py` must run under.
_Avoid_: detected Python, script Python

**Re-invocation**:
Bake starting itself again in the target Python, in a re-invoked process, so the `bakefile.py` can import its own dependencies.
_Avoid_: reinvoke, switch, respawn, child process

## Dependency pins

**Locked extra**:
The `locked` optional-dependency group of exact pins, for reproducible tool installs.
_Avoid_: lockfile (that is `uv.lock`)

**Tool pins**:
The exact ruff and ty versions bakefile runs through `uv tool run` when a project does not install its own.
_Avoid_: lint extra

**Hold**:
A pin marked with a trailing `# hold` comment so `bake update` leaves it alone.
_Avoid_: freeze, pin-lock

## Secrets

**Fetch function**:
A callable that obtains one secret's value from its origin, such as a remote vault.
_Avoid_: provider, loader

**Refreshable cache**:
A disposable local layer over fetch functions that stores secret values with a TTL.
_Avoid_: secret store, vault

**Bootstrap secret**:
A secret a provider needs before it can fetch any other, such as a vault access token.
_Avoid_: root secret, seed credential

## Factories

**Factory task**:
One kind of agent run a Factory starts on a ticket or pull request, such as implement or review.
_Avoid_: task (a bake command), job, agent workflow

**Shared glossary**:
The managed glossary a Factory writes from code, so every project using it carries the same terms.
_Avoid_: shared language, corpus, common terms, global glossary

**Glossary context**:
One `GLOSSARY.md` in a project, covering one domain, listed in `GLOSSARY-MAP.md`.
_Avoid_: glossary file, domain (for the file)

**Glossary topic**:
A named set of Shared glossary terms, shown as one subheading in it.
_Avoid_: glossary group, section, category
