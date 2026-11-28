<!-- managed by bakefile; edit only the parts marked "editable" -->

# bakefile

A Python task runner (Make/Justfile alternative) where tasks are methods on reusable, composable classes, so task logic can be inherited and shared across projects.

## Language

**bakefile**:
The product: the PyPI package and this repository. Names neither the file nor the management command.
_Avoid_: using "the bakefile" for the file, "bakefile project"

**`bakefile.py`**:
The user's task definition file, the Python equivalent of a Makefile. Always written with the extension.
_Avoid_: `bakefile` (bare), Makefile

**Global `bakefile.py`**:
The `bakefile.py` in the user's global bake directory, holding commands meant to be usable from any directory.
_Avoid_: global bake, global config, user bakefile

**Invocation directory**:
The directory the user ran `bake` or `bakefile` from, as opposed to the directory of the `bakefile.py` the commands run in.
_Avoid_: cwd, user working dir

**Bakebook**:
A class that holds commands and variables, so tasks can be composed, inherited and reused. A `bakefile.py` exposes one.
_Avoid_: recipe, task class, bake book

**Space**:
A reusable Bakebook built on `BaseSpace`, so it carries the project lifecycle commands (setup-dev, lint, test, update), for one concern or project type (Python library, DVC, fnox), including one that only manages files. Class names end in `Space`.
_Avoid_: recipe, template, plugin, Tools, Mixin (as class-name suffixes)

**`Factory` suffix**:
Marks a Space that sets up part of a Factory: its core (`BaseFactory`) or the Space that fills one factory slot with one variant (`LocalMarkdownTrackerFactory`). Such a class is still a Space, but ends in `Factory` instead of `Space`.
_Avoid_: `FactorySpace`, `...TrackerSpace` for a slot variant

**Utils**:
A reusable Bakebook not built on `BaseSpace` that adds one capability (commands or an API, such as clean or secrets) to any Bakebook. Class names end in `Utils`.
_Avoid_: helper, Tools, Mixin; a class named `...Utils` that holds only plain functions (the lowercase package `bakelib.utils` holding plain functions is fine)

**Vars**:
A reusable Bakebook that holds variables only, with no commands or hooks. Class names end in `Vars`.
_Avoid_: EnvVars, Settings, Mixin

**Env**:
A deployment environment a project runs against, such as dev, staging or prod.
_Avoid_: environment variables, Python environment (for this word)

**Env Bakebook**:
A Bakebook bound to one Env; an `EnvBakebooks` holds one per Env and picks which one runs. Class names end in `EnvBakebook`.
_Avoid_: environment family, Env mixin

**MetaBakebook**:
A Bakebook that runs commands in the Bakebooks of the `bakefile.py` files it declares below it, each in its own `bake` process, never importing them. Unlike `EnvBakebooks`, which picks one Bakebook inside one file, a MetaBakebook spans files.
_Avoid_: orchestrator (a factory part), workspace, monorepo, collection, member, child bakefile

**Service**:
Something a project builds and deploys instead of publishing, such as infra or a container image. `BaseServiceUtils` gives any Bakebook the service commands (`build`, `deploy`, `assert-deploy`, `destroy`, `bd`); `BaseVersionedServiceSpace` adds one version, resolved once in `bd` and passed to both `build` and `deploy`, for a service that ships an artifact.
_Avoid_: ServiceSpaceMixin, `BaseServiceSpace`, app

A reusable Bakebook that fits none of Space, Utils, Vars or Env Bakebook ends in `Bakebook`.

**`Base` prefix**:
Marks a reusable Bakebook that does not work on its own: it gives structure (stubs, abstract parts) and the user must add something before it is useful, such as `BaseSpace`, `BaseLibSpace` or `BaseServiceUtils`. Applies to any kind. A class complete as it is has no `Base`, even when others build on it.
_Avoid_: `Base` for the root of a family that already works on its own

**Excluded command**:
An inherited command a Bakebook drops by listing its method name (`test_all`, not `test-all`) in `__exclude_command_methods__`. An entry that names no command method fails at load. A repo without tests excludes `test`, `test_all` and `test_integration`, and `assert-setup-dev` skips its test step.
_Avoid_: stub (an empty override kept only to satisfy a caller), disabled command

**`bake` CLI**:
The command that loads a `bakefile.py` and runs its Bakebook commands.

**`bakefile` CLI**:
The command that manages `bakefile.py` files and their environments (init, lint, add, lock, sync).
_Avoid_: `bakefile` (bare)

**bakelib**:
The optional library of prebuilt Spaces and utilities, installed with the `lib` extra. An extension built on `bake`; `bake` never imports it.

**Stray lockfile**:
A lockfile of a package manager other than the one a Node Space names (a `package-lock.json` in a `BunSpace` repo). `bake lint` fails on it; the Space never picks its package manager from the lockfiles it finds.
_Avoid_: lockfile detection

## Managed content

**Managed content**:
Content in a project's files that a Space owns, so every project using that Space carries the same version. It takes one form: the managed file.
_Avoid_: generated file, snippet

**Managed file**:
A file a Space renders from a template, where the project edits only the editable blocks.
_Avoid_: generated file, template file, managed block

**Template**:
The source of a managed file: the text of the Space that declares it plus what child Spaces add, shipped at its latest version only in those Spaces' packages.
_Avoid_: blueprint, skeleton

**Template hook**:
A named spot in a template where child Spaces add text, which then belongs to the template like any other part, editable blocks included.
_Avoid_: hook (bare, which also names a method child Spaces extend with `super()`), insertion point, slot, fragment

**Editable block**:
A marked part of a template whose content the project owns and keeps across template upgrades.
_Avoid_: hole, editable (as a noun), region, managed block

**Bakefile value**:
A spot in a template that bake fills with text the Space gives in one mapping that child Spaces extend, rewritten on every write.
_Avoid_: slot, placeholder, variable (bare)

**Pre-commit hook**:
A check pre-commit runs at a git stage, listed in the `.pre-commit-config.yaml` `BaseSpace` manages; Spaces add their own local ones through `_get_pre_commit_hooks()` (`DvcSpace` adds `dvc-push`).
_Avoid_: hook (bare), git hook (the script `pre-commit install` writes)

**`bake.lock`**:
The file at a project's root that records which managed files bake wrote and the editable blocks the project changed.
_Avoid_: lock (bare), lockfile, manifest, state file

**Detached file**:
A managed file a project has taken over by hand: its Spaces still declare it, but bake neither writes, checks nor deletes it.
_Avoid_: unmanaged file, ejected file

**Drift**:
A difference between the managed content on disk and what its Spaces would write now.
_Avoid_: out of sync, stale

## CI

**Zerv flow**:
The versioning and release flow where zerv versions every pull request, semantic-release cuts `vX.Y.Z` on the main branch from conventional commits, and zerv adds the `vMAJOR` and `vMAJOR.MINOR` tags.
_Avoid_: release flow, CI/CD (bare)

**Flow job**:
A named job a CI flow knows how to add to its workflows; a Space asks for it by name in `_get_github_actions_jobs()`, and the flow's catalog decides what the job looks like and which reusable workflows it writes (`python-test`, `python-pre-commit`, `pypi-publish`).
_Avoid_: stack job, space job, CI job (bare)

## Versioning

**Git version**:
The version a Space reads from git through zerv, with its `_version_schema`, when it has no version file of its own (`PythonSpace` reads `pyproject.toml`, `RustSpace` reads `Cargo.toml`). Before any tag is reachable, as in a new repo or a shallow CI clone, it counts from `0.0.0`. Outside a git repo there is none, and reading it fails.
_Avoid_: tag version, default version

**Version source**:
A file a Space reads its version from, declared through `_get_version_sources()` (`pyproject.toml` for `PythonSpace`, `Cargo.toml` for `RustSpace`). When a Space composes several, all must agree or reading the version fails; the **Git version** is used only when there is none, and never takes part in the check.
_Avoid_: version provider, version file (as a term)

## Migrations

**Migration**:
A one-off step a Space ships to move projects off something it no longer wants (a retired tool, a leftover file), applied only while the project still needs it and removed from the Space after its expiry date.
_Avoid_: upgrade step, codemod

## Python environments

**Bakefile-level**:
A `bakefile.py` with its own PEP 723 inline metadata and an isolated environment.
_Avoid_: standalone (in prose), script mode

**Project-level**:
A `bakefile.py` with no inline metadata, which uses the surrounding project's environment.

## Dependency pins

**Locked extra**:
The `locked` optional-dependency group of exact pins, which gives tool installs a reproducible tested set. Library consumers use the loose floors instead.
_Avoid_: lockfile (that is `uv.lock`)

**Hold**:
A pin marked with a trailing `# hold` comment so `bake update` leaves it alone.
_Avoid_: freeze, pin-lock

## Secrets

**Fetch function**:
A callable that obtains one secret's value from its origin (for example a remote vault).
_Avoid_: provider, loader

**Refreshable cache**:
A disposable local layer over fetch functions that stores secret values with a TTL and refetches when stale.
_Avoid_: secret store, vault (the vault is the registry that wires caches to fetch functions)

**Bootstrap secret**:
A tracked secret that a provider needs before it can fetch any other secret (for example a vault access token).
_Avoid_: root secret, seed credential

## Factories

**Factory**:
The automated pipeline that turns tickets into merged pull requests through agent runs with no human driving, built from swappable parts such as the ticket tracker, git host, runner and orchestrator. Setting one up in a project starts with the files that tell agents how the project works.
_Avoid_: software factory (in names), agent pipeline, orchestrator (one part of a factory)

**Factory slot**:
One swappable part of a Factory (ticket tracker, git host, runner, orchestrator, observability, harness and model), filled in a project by exactly one variant.
_Avoid_: plugin, adapter, component, provider

**Factory task**:
One kind of agent run a Factory starts on a ticket or pull request, such as implement or review.
_Avoid_: task (a bake command), job, agent workflow

**Shared language**:
The glossary terms a **Factory** renders into a project from code, so every project using it carries the same definitions; the project's own terms sit beside them.
_Avoid_: common terms, managed glossary, global glossary

**Glossary context**:
One `GLOSSARY.md` in a project, covering one domain; a project with several lists them in `GLOSSARY-MAP.md`.
_Avoid_: glossary file, domain (for the file)

**Glossary topic**:
A named set of **Shared language** terms, shown as one subheading in each **Glossary context** that includes it.
_Avoid_: glossary group, section, category

## Shared language

<!-- Rendered by bakefile, do not edit by hand. To change a term for this repo, override `_get_glossary_topics()` in bakefile.py; for every repo, change it in the package that owns it. -->

### Factory

**Factory**:
The automated pipeline that turns **Tickets** into merged pull requests through agent runs with no human driving, built from swappable parts such as the ticket tracker, git host, runner and orchestrator.
_Avoid_: software factory (in names), agent pipeline

**Spec**:
The agreed description of one feature (problem, solution, user stories and decisions) that its implementation **Tickets** are cut from.
_Avoid_: PRD, design doc, plan

**Ticket**:
One piece of work in the tracker, with a status and the **Tickets** that block it: an implementation ticket cut from a **Spec**, or a **Decision ticket**.
_Avoid_: task, story, card; issue, except for a GitHub issue that holds one

**Map**:
The parent of a planning effort: its destination, the decisions so far, the fog still ahead and its **Decision tickets**.
_Avoid_: plan, roadmap

**Decision ticket**:
A **Ticket** on a **Map** that records one decision when resolved, as opposed to an implementation **Ticket** cut from a **Spec**.
_Avoid_: sub-ticket, sub-issue

**Frontier**:
The open **Tickets** that no open **Ticket** blocks and no one has claimed, so they can be worked next.
_Avoid_: backlog, queue
