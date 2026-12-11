# MetaBakebook, foreach and positioning ideas from the task-runner comparison

Status: needs-triage

Raised on 2026-12-05. A read-only session compared stepped commands and MetaBakebook with make, just, mise, go-task, invoke, turbo, nx, Gradle, Maven, Thor and Projen (a scratch Projen project checked part of it). None of these is decided; they wait for a grilling session. The stepped command ideas from the same comparison moved to `.tracker/active/stepped-commands/notes.md`.

## MetaBakebook and `bake foreach`

- **One summary at the root.** Each sub's tally stays inside its own output; a root roll-up ("services/billing: lint 1 failed (ty)") would make big runs easier to scan.
- **Opt-in skip for a sub that lacks a command.** `bake` exits with its own code for "no such command" (apart from a usage error and a task failure); foreach reports that sub as skipped, behind something like `ForeachCommand(missing="skip")`. The default stays strict, and the root table still rejects unknown commands, so typos still fail.
- **Allowlist with no escape hatch.** Expect requests for `bake foreach --any <cmd>`; an ADR settling it before they come would help.
- **Dynamic concurrency budget.** The budget splits once up front (`max(1, budget // running)`), so cores sit idle when some subs finish early. A jobserver-style token pool (GNU make hands out `-j` tokens dynamically; `machine_lock` already coordinates across processes) only matters if a monorepo with uneven sub runtimes shows it. Open: has a company repo hit this?
- **Dependencies between subs: a scope decision.** Today subs have no graph (only declared order with `foreach_concurrency=1`), fine for lint, update and setup-dev. If build or deploy across subs ever becomes a goal, that is the gap turbo and nx fill. Decide explicitly, likely in an ADR, rather than drift into it.
- **One SubBakebook, several runs.** A per-environment fan-out (deploy each service to each of its envs) cannot be a foreach command today. Details in "One SubBakebook, several runs" below.
- **Per-sub startup cost.** One Python process per sub (maybe a uv env resolve each) adds up at 30+ subs, where a merged-config runner like mise stays cheap. Measure it; it belongs with `.tracker/backlog/startup-testing`.

## One SubBakebook, several runs

**Today.** `SubBakebook` is a `path` plus one fixed `env` dict (`src/bakelib/bakebooks/meta/bakebook.py`). `_get_tasks` keys each task by the sub's bakefile name with `setdefault`, so listing the same path twice with different envs runs it once, with the first entry's env, and drops the second without a message. One sub path means one run with one env.

**The company monorepo that hit it.** A company monorepo with about ten service subs (the maintainer's private build and deploy survey has the details):

- Each sub is an `EnvBakebooks` group, with one bakebook per env (d, n, p). The `ENV` variable picks which one `bake` loads, so the same `bakefile.py` is a different bakebook per env.
- Its root had a hand-written `bd` (build and deploy) fan-out that ran every sub once per env, setting `ENV` for each child process. That env selection is the logic MetaBakebook has no place for.
- When the root moved to `MetaBakebook`, `bd` could not become a `foreach_commands` entry, so it was removed rather than wait. The root's foreach now covers lint, setup-dev, update and test only, all of which run once per sub with no env.
- Deploys still happen per env in CI: a matrix over service and env, one job per leg (lock, setup, `bake build`, `bake deploy`, `bake assert-deploy`), gated by per-env labels. CI never calls `bd`. Only the local "everything, every env" command is gone.

**Options seen.**

1. **Named variants on `SubBakebook`**, for example `SubBakebook("services/*", variants={"d": {"ENV": "d"}, "p": {"ENV": "p"}})`, with a `--variant` filter on foreach commands. Task names become `services/billing[d]`. Open: does a command that should run once per sub (lint) ignore variants, and who says so, the command or the sub?
2. **A `runs` callable on `ForeachCommand`** returning env overlays per sub, so only commands like `bd` fan out per env and lint stays one run per sub. Open: does the callable see the sub (path, name) so different subs can have different env lists?
3. **Leave it to CI.** The matrix already does per-env deploys with locking and gating that a local fan-out would not have. Pairs with the "Dependencies between subs" scope decision above: per-env fan-out moves MetaBakebook toward a deploy orchestrator.

**Also open.**

- Concurrency: should runs of the same sub in different envs share a budget, or a `machine_lock`, since they may share a build cache or image tag?
- The duplicate-path drop is silent today. Whatever is decided, a second entry for the same path with a different env should be an error or a variant, not ignored.
- Does any other company repo with `EnvBakebooks` subs (Airflow, Terraform per env) need the same, or is this one repo's need?

## Positioning

- The OOP reuse alone is not unique (Projen, Thor, Maven parent POMs, Gradle convention plugins, Rake TaskLib, moon). The combination is: multiple-inheritance stacks ordered by checkpoints, live Python tasks for any repo with only Python and uv, step-level changes with name checks, managed content on the same class hierarchy, and a typed CLI from signatures.
- Projen is the closest overlap (project types as classes plus generated, read-only files) but synthesizes tasks to JSON, owns whole files instead of blocks, picks one stack per class, and needs Node even for Python. A framing: "Projen-style project classes, but live Python, mixable stacks, and inherited pipelines you can change step by step".
- Before any comparison goes public, verify the Projen facts not checked in the scratch project (project types list, projenrc languages, external project types).
