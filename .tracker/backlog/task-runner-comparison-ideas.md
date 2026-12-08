# MetaBakebook, foreach and positioning ideas from the task-runner comparison

Status: needs-triage

Raised on 2026-12-05. A read-only session compared stepped commands and MetaBakebook with make, just, mise, go-task, invoke, turbo, nx, Gradle, Maven, Thor and Projen (a scratch Projen project checked part of it). None of these is decided; they wait for a grilling session. The stepped command ideas from the same comparison moved to `.tracker/active/stepped-commands/notes.md`.

## MetaBakebook and `bake foreach`

- **One summary at the root.** Each sub's tally stays inside its own output; a root roll-up ("services/billing: lint 1 failed (ty)") would make big runs easier to scan.
- **Opt-in skip for a sub that lacks a command.** `bake` exits with its own code for "no such command" (apart from a usage error and a task failure); foreach reports that sub as skipped, behind something like `ForeachCommand(missing="skip")`. The default stays strict, and the root table still rejects unknown commands, so typos still fail.
- **Allowlist with no escape hatch.** Expect requests for `bake foreach --any <cmd>`; an ADR settling it before they come would help.
- **Dynamic concurrency budget.** The budget splits once up front (`max(1, budget // running)`), so cores sit idle when some subs finish early. A jobserver-style token pool (GNU make hands out `-j` tokens dynamically; `machine_lock` already coordinates across processes) only matters if a monorepo with uneven sub runtimes shows it. Open: has a company repo hit this?
- **Dependencies between subs: a scope decision.** Today subs have no graph (only declared order with `foreach_concurrency=1`), fine for lint, update and setup-dev. If build or deploy across subs ever becomes a goal, that is the gap turbo and nx fill. Decide explicitly, likely in an ADR, rather than drift into it.
- **One SubBakebook, several runs.** A SubBakebook's env is fixed where it is declared, and a duplicate path runs once, so a per-environment fan-out (deploy each service to each of its envs) cannot be a foreach command. A company repo dropped its hand-written one rather than wait. Options seen: named variants on `SubBakebook` with a `--variant` filter, or a `runs` callable on `ForeachCommand` returning env overlays.
- **Per-sub startup cost.** One Python process per sub (maybe a uv env resolve each) adds up at 30+ subs, where a merged-config runner like mise stays cheap. Measure it; it belongs with `.tracker/backlog/startup-testing`.

## Positioning

- The OOP reuse alone is not unique (Projen, Thor, Maven parent POMs, Gradle convention plugins, Rake TaskLib, moon). The combination is: multiple-inheritance stacks ordered by checkpoints, live Python tasks for any repo with only Python and uv, step-level changes with name checks, managed content on the same class hierarchy, and a typed CLI from signatures.
- Projen is the closest overlap (project types as classes plus generated, read-only files) but synthesizes tasks to JSON, owns whole files instead of blocks, picks one stack per class, and needs Node even for Python. A framing: "Projen-style project classes, but live Python, mixable stacks, and inherited pipelines you can change step by step".
- Before any comparison goes public, verify the Projen facts not checked in the scratch project (project types list, projenrc languages, external project types).
