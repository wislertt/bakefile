# 04: The `-v` split for stepped commands and `ctx.step`

Spec: [foreach commands](../spec.md). Decision record: ADR 0014.

**What to build:** `bake lint -v`, `bake setup-dev -v` and `bake update -v` show the output of every step, passing ones included. The global `bake -v` sets the log level only: neither the step runner nor `ctx.step` reads log verbosity any more, so `bake -v lint` keeps passing steps folded.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] The three stepped commands take `-v`/`--verbose`, a plain on flag; with it, no step or batch row folds.
- [x] The run's output setting is held per run where a step can read it (ticket 05 needs it for a foreach inside a step), not as a process-wide global.
- [x] Global verbosity alone leaves passing steps folded.
- [x] `ctx.step` keeps a passing command's result line quiet in an open block whatever the log verbosity.
- [x] Tested once through the shared step runner on one command, plus a check that each of the three accepts `-v`; the `ctx.step` rule in the console run tests.
- [x] The stepped command docs and the console output docs describe `-v`; the release notes list "global `-v` no longer unfolds steps" as breaking.
