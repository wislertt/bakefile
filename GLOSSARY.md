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

**Root bakebook**:
A Bakebook whose `bakefile.py` sits at a git root (a checkout, worktree or submodule) or in no git repo at all, so it owns the repo-level content: repo-level managed files, git hooks, workflows.
_Avoid_: main bakebook, top-level bakebook

**Non-root bakebook**:
A Bakebook whose `bakefile.py` sits below the git root, such as one per service directory. It leaves repo-level content to the Root bakebook and cannot list a Space made only for the repo root. Not the same as a **SubBakebook**, which names a Bakebook a MetaBakebook runs, whatever its directory.
_Avoid_: sub bakebook (clashes with SubBakebook), service bakebook, nested bakebook, child bakebook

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
A Bakebook that runs commands in the **SubBakebooks** it declares below it, each in its own `bake` process, never importing them. Unlike `EnvBakebooks`, which picks one Bakebook inside one file, a MetaBakebook spans files.
_Avoid_: orchestrator (a factory part), workspace, monorepo, collection, member, child bakefile

**SubBakebook**:
The Bakebook of a `bakefile.py` below a MetaBakebook, which `bake foreach` runs in its own `bake -C <dir>` process, never importing it. In code, `SubBakebook(path, env)` declares one or more by directory, glob or `.py` path, with optional env vars; it is not a Bakebook class. Written sub-Bakebook in running prose.
_Avoid_: child bakefile, child, member, workspace, subproject

**Foreach command**:
A command a MetaBakebook declares for `bake foreach`, with its default arguments and the SubBakebooks it exists in. Each is a subcommand of `bake foreach`, which runs only these; any other command is a usage error.
_Avoid_: allowed command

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

**Downstream repo**:
A repo whose `bakefile.py` uses bakelib, such as zerv or portfolio.
_Avoid_: child repo (child names a subclass Space), consumer repo

**Staging package**:
A downstream repo's `bakelib_next/` package, holding bakelib changes the repo already uses until a bakefile release ships them; deleted after that release.
_Avoid_: shim, vendored bakelib

**Stray lockfile**:
A lockfile of a package manager other than the one a Node Space names (a `package-lock.json` in a `BunSpace` repo). `bake lint` fails on it; the Space never picks its package manager from the lockfiles it finds.
_Avoid_: lockfile detection

**Lint step**:
A **step** of `bake lint`: a named check in one of lint's **tiers**. The fast tier runs on every `bake lint`, so on every commit; the slow tier, and any tier a project adds, run only when a run selects them, and CI runs every tier. A step is slow unless its Space marks it fast because it is quick and needs no network; a project can move a step to another tier or drop it by name.
_Avoid_: lint hook, check (bare)

**Stepped command**:
A command built from a set of named **steps** that a project can add to, replace or drop by name (lint, setup-dev, update).

**Tier**:
Whether a **step** runs. Each **stepped command** may have its own ordered tiers (lint: fast, slow; setup-dev and update: project, tools, platform), which a project can add to, and a run selects every tier up to a point or all of them.

**Default tier**:
The highest **tier** a run of a **stepped command** selects when not told otherwise (lint: fast; setup-dev and update: platform).

**Checkpoint**:
A named point in a **stepped command**'s run: its **steps** start only after every step at the earlier checkpoints has finished (lint: pre-format, format, check; setup-dev and update: pre, platform, tools, project, post). Spaces that do not know each other place steps at the same checkpoint. In update, post is also a process boundary: its steps run in a second bake process, on the code the upgrades installed.
_Avoid_: stage, priority, hook, fixed-point step

**Parallel step**:
A **step** marked safe to run at the same time as the parallel steps next to it in the same **checkpoint**, within one run. A step not marked parallel runs alone: no other step of that run executes meanwhile. It says nothing about other bake processes.

**Machine lock**:
A name a **step** holds while it runs, shared by every bake process of the current user on the machine; a second step asking for the same name waits. For steps that change state outside the project, such as `brew` or `rustup`.
_Avoid_: lock (bare), global lock, resource lock

**Interactive step**:
A **step** that may prompt. It runs alone and is shown with the terminal attached, not folded to one line.

**CI step**:
A named step a stack Space adds to the shared test or lint workflow, such as Python's coverage upload; a project can drop one by name, and the secrets it needs go with it.
_Avoid_: job (a CI step is one step inside a job)

## Managed content

**Managed content**:
Content in a project's files that a Space owns, so every project using that Space carries the same version. It takes one form: the managed file. A project has it only when its bakebook turns it on; while off, bake leaves the files and `bake.lock` as they are.
_Avoid_: generated file, snippet

**Managed file**:
A file a Space renders from a template, where the project edits only the editable blocks. It belongs either at the repo root (the default, managed only by the Root bakebook) or in the bakebook's own directory.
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

**`bake.lock`**:
The file at a project's root that records which managed files bake wrote and the editable blocks the project changed.
_Avoid_: lock (bare), lockfile, manifest, state file

**Detached file**:
A managed file the project owns by hand: its Spaces still declare it, but bake neither writes, checks nor deletes it.
_Avoid_: unmanaged file, ejected file, taken over (the other direction, see Takeover)

**Takeover**:
Bake starting to manage a file that exists without the managed header. A file that matches the template outside its editable blocks is taken over with their contents kept; any other file only with `--force`, which writes the defaults.
_Avoid_: adoption, import

**Drift**:
A difference between the managed content on disk and what its Spaces would write now.
_Avoid_: out of sync, stale

**Files-only Space**:
A Space whose only job is writing managed files, such as zerv flow, security or Renovate, so a bakebook can list it only while managed content is on.
_Avoid_: managed-content Space, file Space

## Git hooks

**Git hook**:
A command a Space declares to run once on the whole repo at one or more git stages, such as `lint` at pre-commit or `dvc-push` at pre-push, written in no hook tool's format.
_Avoid_: hook (bare), pre-commit hook (one hook tool's term)

**Hook tool**:
The one Space a bakebook lists to install and run its git hooks, such as `PreCommitSpace`; without one, no git hook runs.
_Avoid_: hook manager, hook runner

**Hook script**:
The file in `.git/hooks/` that git runs at one stage, installed by the hook tool for every stage the git hooks use.
_Avoid_: git hook (the declared command, not the file)

## CI

**Zerv flow**:
The versioning and release flow where zerv versions every pull request, semantic-release cuts `vX.Y.Z` on the main branch from conventional commits, and zerv adds the `vMAJOR` and `vMAJOR.MINOR` tags.
_Avoid_: release flow, CI/CD (bare)

**Zerv flow job**:
A named job in the ordered list of one section of the zerv flow's ci or cd workflow. It is declared in a kind of flow, one `ZervFlowJobs` value that the repo's bakebook or a company Space picks with the `zerv_flow` class attribute (one bakelib ships, such as the Python library kind, or one it writes), or on top of the picked kind in the flow Space's hook, where a subclass places, replaces or drops it by its name. Its Space owns it: sync rewrites it as fixed text on every run, and only the ref of each pinned `uses:` is the repo's to edit. A job the repo writes by hand in a section's editable block is the repo's own and is not a zerv flow job. Stack Spaces declare none.
_Avoid_: flow job (bare), stack job, space job, CI job (bare)

**Zerv flow section**:
One of the five ordered groups of jobs in the zerv flow's ci or cd workflow: Versioning, Checks, **Deployment with environment**, **Deployment without environment** and Extra. Checks holds the jobs that must pass before anything is deployed.
_Avoid_: stage, group, Test and Lint, Versioning and Release, verification

**Deployment with environment**:
A deployment into an **Env**, which holds one version at a time, so the new version replaces the one running there.
_Avoid_: environment deployment, deployment (bare)

**Deployment without environment**:
A deployment that targets no **Env**: each version lands beside the earlier ones and replaces nothing. Publishing a package is one form of it.
_Avoid_: publish (as the general word), environment-less deployment, no-env deployment, deployment (bare)

## Versioning

**Git version**:
The version a Space reads from git through zerv, with its `_version_schema`, when it has no version file of its own (`PythonSpace` reads `pyproject.toml`, `RustSpace` reads `Cargo.toml`). Before any tag is reachable, as in a new repo or a shallow CI clone, it counts from `0.0.0`. Outside a git repo there is none, and reading it fails.
_Avoid_: tag version, default version

**Version source**:
A file a Space reads its version from, declared through `_get_version_sources()` (`pyproject.toml` for `PythonSpace`, `Cargo.toml` for `RustSpace`). When a Space composes several, all must agree or reading the version fails; the **Git version** is used only when there is none, and never takes part in the check.
_Avoid_: version provider, version file (as a term)

**Beta**:
A pre-release version of bakefile published to PyPI from the labelled pull request of the `develop` branch into a `release/N` branch, which a downstream repo gets only by pinning its exact version. It comes before the **Release candidate** of the same patch.
_Avoid_: preview, pre-release (bare)

**Release candidate**:
A pre-release version of bakefile published to PyPI from a `release/N` branch's labelled pull request into `main`, which a downstream repo gets only by pinning its exact version.
_Avoid_: preview, pre-release (bare)

## Migrations

**Migration**:
A one-off change a Space ships to move projects off something it no longer wants (a retired tool, a leftover file), applied only while the project still needs it and removed from the Space after its expiry date.
_Avoid_: upgrade step, codemod

## Batches

**Batch**:
Several commands run as one unit, in parallel or in order, each under its own name, and reported together. `bake foreach` runs one batch with one entry per **SubBakebook**.
_Avoid_: task group, job, fan-out, task (bare, for one entry)

**Step**:
A named, timed unit of a command's work with its own pass or fail line. A **stepped command** runs its named steps; any command opens one with `with ctx.step(name):`. Steps can nest, and a passing step can fold to that one line.
_Avoid_: group (`group_name` names a CLI help group; in CI a group only folds output), section, phase, task (a bake command)

**Step outcome**:
How a **step** ended: passed, warned, skipped or failed. A stepped command's step returns `Skip` or `Warn` (anything else, `None` included, is a pass) and fails by raising. Only a failure sets a non-zero exit code.
_Avoid_: step result (the batch runner's result line), status (bare)

**Run summary**:
The lines a command sets aside during one bake invocation, which bake prints together, in the order they were added, as the last output before it exits. Each is an **entry** with a severity.
_Avoid_: summary alone (the batch runner has its own summary line)

## Python environments

**Bakefile-level**:
A `bakefile.py` with its own PEP 723 inline metadata and an isolated environment.
_Avoid_: standalone (in prose), script mode

**Project-level**:
A `bakefile.py` with no inline metadata, which uses the surrounding project's environment.

**Target Python**:
The interpreter a `bakefile.py` must run under: its Bakefile-level or Project-level environment.
_Avoid_: detected Python, script Python

**Re-invocation**:
bake starting itself again in the target Python when the first process runs elsewhere, so the `bakefile.py` can import its own dependencies.
_Avoid_: reinvoke, switch, respawn

**Re-invoked process**:
The process re-invocation starts; it loads the `bakefile.py` and runs the command.
_Avoid_: child process, child (child names a subclass Space), inner process

## Dependency pins

**Locked extra**:
The `locked` optional-dependency group of exact pins, which gives tool installs a reproducible tested set. Library consumers use the loose floors instead. ruff and ty are in neither channel: they run through `uv tool run` at the **Tool pins** (ADR 0002).
_Avoid_: lockfile (that is `uv.lock`)

**Tool pins**:
The exact ruff and ty versions bakefile runs through `uv tool run` when a project does not install its own (`TOOL_PINS` in `bake.manage.tool_pins`). `bake update` rewrites them from `uv.lock`, and `bake lint` fails when they drift.
_Avoid_: lint extra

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
One swappable part of a Factory (ticket tracker, ticket source, git host, orchestrator, runner, observability platform), filled in a project by exactly one variant.
_Avoid_: plugin, adapter, component, provider, service

**Ticket tracker**:
The Factory slot where tickets live, and the factory's human interface: humans schedule work by filing tickets and talk to agents in their comments.
_Avoid_: issue tracker

**Factory task**:
One kind of agent run a Factory starts on a ticket or pull request, such as implement or review.
_Avoid_: task (a bake command), job, agent workflow

**Shared glossary**:
The managed glossary file whose terms a **Factory** writes from code, so every project using it carries the same definitions; the project's own terms live in its other glossaries.
_Avoid_: shared language, corpus, common terms, global glossary

**Glossary context**:
One `GLOSSARY.md` in a project, covering one domain; a project with several lists them in `GLOSSARY-MAP.md`.
_Avoid_: glossary file, domain (for the file)

**Glossary topic**:
A named set of **Shared glossary** terms, shown as one subheading in it.
_Avoid_: glossary group, section, category

## Git hooks

**Git hook**:
A command a Space declares to run at a git stage (pre-commit, pre-push), such as `bake lint` or DVC's `dvc-push`; the hook tool installs and runs it.
_Avoid_: pre-commit hook (names one hook tool), hook (bare)

**Hook tool**:
The tool that installs and runs a project's git hooks, such as pre-commit, prek or hk; one Space provides it.
_Avoid_: hook manager, hook runner

**Hook script**:
The script a hook tool writes into `.git/hooks/` for each git stage it installs.
_Avoid_: git hook (the declared command)
