# The stepped engine moves into bake

Type: task
Status: resolved
Blocked by: 16, 18, 19, 22, 23, 25

A stepped command needs only a Bakebook and its `ctx`, never a Space, yet it imports from bakelib. bakelib is "an extension built on `bake` that `bake` never imports" (GLOSSARY), so the general engine belongs in `bake`, beside `command`: `from bake import command, stepped_command, Step, Steps`. Spaces keep only the commands they ship on it.

## What to build

A move with no change in behaviour.

- `bake` exports `Step`, `Steps`, `Skip`, `Warn`, `StepOutcome`, `StepsError`, `stepped_command`, `stepped_options` and `SteppedOptions`, the way it exports `command`. bakelib stops exporting them, with no re-export. `run_stepped` goes internal: `@command` with `@stepped_options` replaces the hand-written form.
- Layout:
    - `bake/bakebook/stepped.py`: `stepped_command`, `stepped_options`, `SteppedOptions`, beside `decorator.py`.
    - `bake/steps/`: `steps.py` (the generic part of today's `steps.py`), `runner.py` (today's `step_runner.py`), `machine_lock.py`.
    - `auto_concurrency` moves to `bake/utils/`.
    - The step CLI options (`TierOption`, `AllTiersOption`, `NoTiersOption`, `IncludeOption`, `ExcludeOption`, `PlanOption`, `FailFastOption`, `ConcurrencyOption`, `StepsFastOption`, `StepsSlowOption`, `StepsVerboseOption`) move to `bake/_params.py`.
- Stays in bakelib: `LintStep`, `SetupDevStep`, `UpdateStep` and their `*Steps` aliases, each shipped command's phases, tiers and defaults, `CiStep`, `CiHook`, `CiWorkflow`, the `unsupported-platform` context and the shipped steps.
- Every caller moves in the same change, tests and docs included; nothing imports the old paths afterwards.
- Docs: the general model moves to `docs/site/concepts/stepped-commands.mdx`; the shipped lint, setup-dev and update details stay in `docs/site/bakelib/spaces.mdx`. Links to the old page follow.
- ADR 0013 gains a paragraph: stepped commands are a `bake` feature, and Spaces ship commands built on it.
- Ticket 25's release-note list gains the import change.

## Acceptance criteria

- [x] `--help` of `lint`, `setup-dev`, `update` and `post-update`, and `--plan` of `lint`, `setup-dev` and `update`, match a baseline recorded before the move
- [x] `bake bench-startup` checkout against release shows no slower startup than the baseline run
- [x] `from bake import stepped_command, Step, Steps` works on a bare Bakebook; `from bakelib import Step` fails
- [x] No source, test or doc imports the old `bakelib.spaces.base.steps`, `step_runner`, `stepped` or `machine_lock` paths for a moved name
- [x] `bake lint --all-tiers` and `bake test` pass
- [x] A debrief is written

## Comments

Resolved on 2026-12-11. Decisions made at implementation:

- The stepped names load lazily through `bake.__getattr__` (`_STEPPED`, `# pre-3.15-lazy`), unlike `command`, so `import bake` alone loads neither `bake.steps` nor `filelock`.
- `filelock` moved from the `lib` extra to the base dependencies, since `bake` now imports it (`tests/unit/test_dependency_channels.py`).
- `warm` in both `examples/` bakefiles is now a `@stepped_command`, since `run_stepped` left the public API; its `--help` lists the step flags.
- The demo scenes in `scripts/demo/` and one integration-test bakefile still import `run_stepped` from `bake.steps.runner`, to keep their content unchanged.
- Engine tests moved to `tests/unit/bake/steps/` and `tests/unit/bake/bakebook/`; `log_console` and `real_ctx` moved to `tests/unit/conftest.py`.
- Proof: `--help` and `--plan` of the shipped commands match the recorded baseline byte for byte. `bench-startup` against `ref:HEAD` (21 rounds, interleaved) shows no measurable difference in the bakefile-import phase.
