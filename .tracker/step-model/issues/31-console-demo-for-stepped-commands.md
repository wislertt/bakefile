# 31: Console demo for stepped commands

Spec: [checkpoints and tiers](../spec-checkpoints.md) (story 39, "Console demo"). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps` (deleted once the work shipped).

**What to build:** `bake console-demo` shows every stepped-command output: a `stepped` command built from the public run function and `Steps`, with the real selection flags and `--plan`, plus fixed scenes that `demo all` plays in turn. A developer can watch rows, batches, the tally, the plan table and placement errors by eye, and try the flags by hand.

**Blocked by:** 25

**Status:** resolved

- [x] `ConsoleDemoBakebook` has a `stepped` command in the `console-demo` group, using only public pieces (the run function exported from `bakelib`, `Steps`, the option types in `bakelib.params`).
- [x] It exposes `-s`, `-f`, `--tier`, `--include`, `--exclude` and `--plan`; `bake console-demo stepped -s --plan` and `bake console-demo stepped --tier slow` work.
- [x] Its steps are short shell commands, no real tools, covering: checkpoints in series, a parallel batch with shared live rows, an alone step, a written `after=`, a step with a machine lock, and tiers fast, medium and slow with default medium.
- [x] Fixed scenes: `stepped` (passes), `stepped-fail` (one batch step fails), `stepped-plan` (tier line, brackets, waits, lock, dimmed rows), `stepped-not-run` (the "not run" tally), `stepped-flat` (no checkpoints or tiers), `stepped-error-fail` (a misspelt `at=` fails with a suggestion before any step runs).
- [x] Every scene is in `demo all` and passes or fails as its name says; `bake console-demo all` ends with its success line.
- [x] No new unit tests; the existing suite and `bake lint` stay green.
