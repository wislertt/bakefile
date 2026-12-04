# 14: Lint as a stepped command, serial

Spec: [step model](../spec.md). The prototype on branch `prototype/dag-step-runner` (deleted once the work shipped) is a reference, not code to merge.

**What to build:** `bake lint` shows one row per step, keeps going after a failure, and ends with a tally. A developer selects steps by tier or name and can print the plan without running anything.

**Blocked by:** 12, 13

**Status:** resolved

- [x] A step runner selects steps by tier, then `--include` and `--exclude`, orders them by resolved priority with ties in collection order, and runs each alone.
- [x] Each step is a collapsed row named by its key: live while running, `✓ name  time` on a pass, full output with its colours under the gutter on a failure, a `::group::` per step in CI, names padded to one width. `-v` shows full output.
- [x] `lint` takes `-s` as today, `--tier NAME` (only that tier), `--include` and `--exclude` (names or globs, on the CLI and as Python arguments), `--plan`, and `--fail-fast` / `--no-fail-fast` with keep going as the default.
- [x] An `--include` or `--exclude` name that matches no step fails.
- [x] `--plan` prints every step in run order with its tier and stage and whether it is selected, and runs nothing.
- [x] The runner returns a result (passed, failed with exit codes, skipped, seconds) and neither prints a tally nor raises.
- [x] `lint` adds its tally to the run summary in a `finally` (`lint  6 passed, 1 failed in 3.2s`, failed steps as following lines, `(interrupted)` on Ctrl-C) and exits 1 when a step failed. `--plan` and `--dry-run` add none.
- [x] Skipped counts only steps never started after a fail-fast stop.
- [x] `GLOSSARY.md` has Step (widened), Stepped command, Tier, Priority and Stage, and the Fixed-point step entry is deleted. The lint docs describe the flags.
- [x] Tested through `lint()` on test Spaces under the mock context.

## Comments

- The runner is `src/bakelib/spaces/base/step_runner.py`, written for any `Step` mapping so setup-dev and update reuse it: `plan_steps(steps, tiers=, include=, exclude=)` returns `PlannedStep(name, step, selected)` in run order, `describe_plan(plan, stages)` returns the `--plan` lines, `run_steps(ctx, plan, fail_fast=)` returns `StepsResult(passed, failed, skipped, seconds, interrupted)`, and `add_tally(summary, command, result)` adds the entry. A stepped command maps its own flags to `tiers` (lint does it in `_LintSpace._plan_lint_steps`).
- Ctrl-C is the one case where `run_steps` raises: `StepsInterrupted`, a `KeyboardInterrupt` that carries the partial result, so a caller that ignores the result still stops. `lint` reads the result from it in its `finally`.
- `--include` narrows the tiers already selected and does not add one, following "by tier, then `--include` and `--exclude`": `bake lint --include clippy` runs nothing without `-s`. An unmatched name is checked against every step, whatever its tier, and raises `ValueError` listing the names, as the `Steps` verbs do.
- `--plan` prints to stdout with a `PRIORITY` column beside `STAGE`. A priority between two stages shows as an offset from the nearer one (`FORMAT+2`), and a tie goes to the later stage (`CHECK-5` for 25), which matches the anchor steps of tickets 17 and 18.
- Lint exits 1 for any failed step, so a step that exits 2 (a managed content error, a dead Migration opt-out) no longer makes `bake lint` exit 2; the row and the tally still show `exit 2`. Tests and the Migrations doc line changed with it.
- Keep going means a failed `PRE_FORMAT` step no longer stops the formatters: after a drift or pending-Migration failure, oxfmt and the rest still run. The tests that asserted "oxfmt did not run" now assert the order.
- A step that raises anything but an exit is a failed step (exit 1). Its traceback is printed in the step, under the gutter when the step collapsed, since the exception no longer reaches bake.
- `-v` is bake's own `bake -v lint`: a verbosity above 0 turns the collapse off.
- `ctx.step`, `console.step` and `step()` take `name_width`, and `BatchDisplay` takes it too, for the one-width rows. `exit_code_of` in `bake/ui/run/step.py` is now public (it was `_exit_code`), so a step's row and the tally read an exception the same way.
- Inside `assert-setup-dev` the lint steps nest in its `Linting` step, so in CI that outer step is the one `::group::`.
- Piped output shows two blank lines before the tally: the last step's block ends with one and the run summary starts with one. On a terminal the rows collapse and there is one.
- `console.success` from a step still prints loose above its row (`managed content up to date`): ticket 15 folds it in.
- The Fixed-point step glossary entry is deleted here as the ticket says; `CODING_STANDARDS.md` and the "Fixed-point steps" docs section still name the setup-dev and update hooks, which exist until tickets 17 and 18.
