# 15: Parallel batches in lint

Spec: [step model](../spec.md). Decision detail: [DAG step runner prototype](02-dag-step-runner-prototype.md) (facts for the spec), [Built-in step audit](06-built-in-step-audit.md).

**What to build:** `bake lint` runs its read-only checks at the same time and its formatters one at a time, and the output stays one row per step.

**Blocked by:** 14

**Status:** resolved

- [x] `-c` / `--concurrency`: `0` is auto (one per CPU, capped at the batch size, the process CPU count where the Python version has it), `1` is serial, `N` is that many; the default is `0`.
- [x] Neighbouring parallel steps of one priority run together up to the limit; a step that is not parallel is a barrier and runs alone. `--plan` shows the same order with or without `-c`.
- [x] A batch is one shared display with a row per step, and a command run inside a step writes into that step's row. Only one live display exists at a time.
- [x] `self.ctx` works inside a step running on a worker thread.
- [x] `console.success` and `console.info` from a step go into its row; `console.warning` and `console.error` print loose above it.
- [x] Under fail fast, a failed step in a batch lets the running steps finish and no new step starts.
- [x] The built-in lint steps have the `parallel` flags of the lint table in Built-in step audit, in every Space and this repo's bakefile.
- [x] `GLOSSARY.md` has Parallel step with the audit's wording.
- [x] The batch display tests cover the shared display; batch behaviour is tested through `lint()` on test Spaces.

## Comments

- `run_steps(ctx, plan, *, fail_fast, concurrency=0)` in `src/bakelib/spaces/base/step_runner.py`. Inside it, `_batches` groups neighbouring parallel steps of one resolved priority, `_workers` turns `-c` into a thread count, `_run_one` runs a step alone and `_run_together` runs a batch. Both paths run a step's body through `_call(ctx, step)`, which calls ticket 16's `_run_step`, so a parallel step takes its machine lock on its worker thread.
- The shared display is `StepBatch(names, collapse=, name_width=)` in the new `src/bake/ui/run/step_batch.py`: enter it on the main thread, run each step on its own thread inside `with batch.step(name):`. `bake/ui/run/step.py` now has `Window`, the base of `StepWindow` and of a batch row, which is what `current_step().window` holds; it carries the failure record, `process_started(proc)` and a `pause()` that raises.
- `Context.in_thread()` (`bake/cli/common/context.py`) pushes the context in the calling thread; `push_context` and `pop_context` are in `bake/_typer_compat.py`.
- A batch has a live display only on an interactive terminal at verbosity 0, with one line per running step (name and last line of output, no 8-line window per step, so a batch never outgrows the screen). Rows print in finish order there. In a log, in GitHub Actions, under `bake -v` and inside another step, each step's output is held and printed whole when it ends, in plan order, so a log reads the same on every run; a quick step waits for a slower one declared before it.
- A dry run runs every step one at a time, whatever `-c` says: it starts no command, `ctx.run` prints its line straight to the console, and the Space tests under the mock context keep a fixed order. For tickets 17 and 18: the platform dry-run override changes `ctx.obj.dry_run` for the whole process, so it is only safe around a step that runs alone (every platform step in the audit does).
- `console.success` and `console.info` to stderr go into the window of the current step when it has one: a collapsed step on a terminal (alone or in a batch) and every batch row. In a serial log there is no window and they print in place as before. `console.info(label=...)` folds too. `console.cmd`, `console.echo`, `script_block` and direct `console.err.print` calls are not held: inside a batch in a log they print at once, before their step's block.
- `ctx.run(..., interactive=True)` inside a parallel step raises `RuntimeError` (the step fails with the traceback under its row): the terminal is shared.
- Ctrl-C in a batch: the display stops printing rows and kills the commands the steps started (a command reports its process to its row through `_tell_step` in `bake/ui/run/main.py`, on the two paths a step's command can take). The steps running at that moment count as failed with exit 130 and the unstarted ones as skipped. A step busy in Python code, not in a command, is not stopped; bake exits when it returns.
- The audit test (`test_built_in_lint_steps_have_the_audited_tier_stage_and_parallel_flag`) reads tier and stage from `--plan` and the flag from `_get_lint_steps()`, since `--plan` has no column for it.
- `_BAKE_CONCURRENCY_BUDGET` is not read: auto is the process CPU count capped at the batch size, and ticket 20 adds the cap in `_workers`.
- Tests under `bake test` run with an interactive console: bake sets `FORCE_COLOR` for the commands it runs, Rich reads it as a terminal, and `console.err.is_interactive` is fixed when the module is imported. A test that asserts on the log shape of a real (not dry-run) step must set `console.err.is_interactive` to `False`, and one that asserts on a step's `console.success` text must not expect it on a pass. This was the cause of the flaky `TestFailedCommandResultLine::test_captured_failure_ends_with_result_line_after_its_output`: with an interactive console the command drew a live spinner, and a run slower than one refresh (80 ms) printed a second frame where the test expected the result line. The test now pins the console to non-interactive. The flake itself was not seen in this ticket's runs; the second frame was reproduced with a slower command.
- After the merge with ticket 16: the machine lock's waiting line goes out through `console.info`, so it goes into the step's row. On a terminal that shows it live (the window of a step alone, the last-line column of a batch row). In a log, a parallel step's output is held until the step ends, so its waiting line shows only then. No lint step has both flags; `rustup` in setup-dev is the first (ticket 17), which is where to decide whether the waiting line should print loose.
