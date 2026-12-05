# Stepped commands and foreach: `@stepped_command` and ideas from the task-runner comparison

Status: needs-triage

Raised on 2026-12-05 during the 0.0.95 beta. A new feature, so it stays out of that beta (bug fixes only).

## Problem

A stepped command today copies ten options (`fast`, `slow`, `tier`, `all_tiers`, `include`, `exclude`, `plan`, `fail_fast`, `concurrency`, `verbose`) into its signature and passes each one on to `run_stepped`. `lint`, `setup-dev` and `update` each repeat the block, and only the `fail_fast` default differs. A user's own stepped command (the `ship` example in the stepped commands docs) carries the same ten parameters, which is the learning-curve cost a task-runner comparison flagged for repos that only want one custom command.

## Proposal

A decorator next to `@command` that adds the shared options and calls `run_stepped`. The decorated method returns `Steps` and delegates to an overridable `_get_<name>_steps`:

```python
class MyBakebook(PythonLibSpace):
    @stepped_command(help="Cut a release", fail_fast=True)
    def release(self, version: params.PublishVersionOption = None) -> Steps[Step]:
        return self._get_release_steps(version)

    def _get_release_steps(self, version: str | None) -> Steps[Step]:
        return Steps(
            {
                "build": Step(partial(self._build, version), tier="fast"),
                "smoke-test": Step(self._smoke_test, tier="slow", after="build"),
                "publish": Step(partial(self._publish, version), tier="slow", after="smoke-test"),
            },
            tiers=("fast", "slow"),
            default_tier="slow",
        )


class Child(MyBakebook):
    def _get_release_steps(self, version: str | None) -> Steps[Step]:
        return (
            super()
            ._get_release_steps(version)
            .add({"notify": Step(self._notify, tier="slow", after="publish")})
        )
```

- The wrapper sets `__signature__` to the method's own parameters plus the shared ones, so typer shows both and the help matches today's.
- Per-command defaults (`fail_fast=`) are decorator arguments.
- The decorated method builds steps only and runs nothing: `--plan` calls it.
- The `params` options stay exported, so a hand-written stepped command keeps working.

## Why the builder stays a separate method

Building steps inline in the decorated method breaks inheritance:

- `super().release(version)` in a child calls the parent's wrapper, which runs the parent's steps and returns `None` instead of the `Steps` to extend.
- A child override without the decorator still registers as a command (bake finds command metadata up the MRO) but has no stepped options and runs nothing; with it, the child repeats `help=` and `fail_fast=`.

Inline steps are fine only in a final class nobody inherits from.

## Open questions

1. Name: `@stepped_command` or `@command(stepped=True)`. Leaning to a separate decorator, since the method returns `Steps` instead of doing the work.
2. Move `lint`, `setup-dev` and `update` onto it in the same change. `setup-dev` and `update` do work around the run (the stepped-command announcement, the platform filter, `then=`), so the decorator needs `before=`/`then=` hooks or those two keep calling `run_stepped` by hand.
3. Guard: fail at bakebook load when a child overrides a stepped command without the decorator, naming the `_get_<name>_steps` seam to override instead.
4. Check that a plain `Steps` with no tiers or checkpoints needs nothing beyond names and functions, so the simplest command stays short.
5. Docs: the bakebook README and the stepped commands page get the decorator form as the main example.

## Related ideas from the task-runner comparison (2026-12-05)

A read-only session compared stepped commands and MetaBakebook with make, just, mise, go-task, invoke, turbo, nx, Gradle, Maven, Thor and Projen (a scratch Projen project checked part of it). None of these is decided; they wait for a grilling session with this note.

### Stepped commands

- **`--plan` hint for batch splits.** A non-parallel step inside a checkpoint splits its parallel batch, and bake says nothing (the docs say so). A `--plan` line such as "`gen-docs` splits `check` into 2 batches" would be cheap and teach the model.
- **`bake --explain <cmd>`.** Show which Spaces contribute a command, its steps and its overrides, in MRO order. With several mixed Spaces nothing shows today who added or changed what; `--plan` covers steps only.
- **Say what stepped commands are not.** No up-to-date checks or caching (make mtimes, go-task `sources`/`generates`, turbo and nx hashing): every selected step runs. They are lifecycle orchestration, not a build system; the docs could say so outright.
- **Shared state between parallel steps.** Steps pass no values, so shared state lives on `self`; two parallel steps touching `self` can race. Worth a docs line at least.

### MetaBakebook and `bake foreach`

- **One summary at the root.** Each sub's tally stays inside its own output; a root roll-up ("services/billing: lint 1 failed (ty)") would make big runs easier to scan.
- **Opt-in skip for a sub that lacks a command.** `bake` exits with its own code for "no such command" (apart from a usage error and a task failure); foreach reports that sub as skipped, behind something like `ForeachCommand(missing="skip")`. The default stays strict, and the root table still rejects unknown commands, so typos still fail.
- **Allowlist with no escape hatch.** Expect requests for `bake foreach --any <cmd>`; an ADR settling it before they come would help.
- **Dynamic concurrency budget.** The budget splits once up front (`max(1, budget // running)`), so cores sit idle when some subs finish early. A jobserver-style token pool (GNU make hands out `-j` tokens dynamically; `machine_lock` already coordinates across processes) only matters if a monorepo with uneven sub runtimes shows it. Open: has a company repo hit this?
- **Dependencies between subs: a scope decision.** Today subs have no graph (only declared order with `foreach_concurrency=1`), fine for lint, update and setup-dev. If build or deploy across subs ever becomes a goal, that is the gap turbo and nx fill. Decide explicitly, likely in an ADR, rather than drift into it.
- **One SubBakebook, several runs.** A SubBakebook's env is fixed where it is declared, and a duplicate path runs once, so a per-environment fan-out (deploy each service to each of its envs) cannot be a foreach command. A company repo dropped its hand-written one rather than wait. Options seen: named variants on `SubBakebook` with a `--variant` filter, or a `runs` callable on `ForeachCommand` returning env overlays.
- **Per-sub startup cost.** One Python process per sub (maybe a uv env resolve each) adds up at 30+ subs, where a merged-config runner like mise stays cheap. Measure it; it belongs with `.tracker/backlog/startup-testing`.

### Positioning

- The OOP reuse alone is not unique (Projen, Thor, Maven parent POMs, Gradle convention plugins, Rake TaskLib, moon). The combination is: multiple-inheritance stacks ordered by checkpoints, live Python tasks for any repo with only Python and uv, step-level changes with name checks, managed content on the same class hierarchy, and a typed CLI from signatures.
- Projen is the closest overlap (project types as classes plus generated, read-only files) but synthesizes tasks to JSON, owns whole files instead of blocks, picks one stack per class, and needs Node even for Python. A framing: "Projen-style project classes, but live Python, mixable stacks, and inherited pipelines you can change step by step".
- Before any comparison goes public, verify the Projen facts not checked in the scratch project (project types list, projenrc languages, external project types).
