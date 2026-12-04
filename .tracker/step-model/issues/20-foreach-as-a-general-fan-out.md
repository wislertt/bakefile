# 20: foreach as a general fan-out

Spec: [step model](../spec.md). Decision detail: [Step model direction](01-step-model-direction.md), [Command options models](05-command-options-models.md).

**What to build:** A root bakefile runs any command across its SubBakebooks with arguments passed through and per-command defaults, and an auto outer run over auto inner runs does not start more processes than the machine has CPUs.

**Blocked by:** 13, 15

**Status:** resolved

- [x] foreach runs any command across the SubBakebooks and passes its arguments through.
- [x] A table on `MetaBakebook` gives a command its default arguments and concurrency. The defaults apply only when the user passes no arguments; the user's replace them whole.
- [x] A command not in the table uses `foreach_concurrency`, an int defaulting to `0`. `-c` accepts `0` and means what it means in the stepped commands.
- [x] foreach takes a budget (the CPU count, or its `-c N`), runs `min(budget, children)` SubBakebooks at once and passes each `max(1, budget // running)` explicitly in `_BAKE_CONCURRENCY_BUDGET`.
- [x] A stepped command's auto concurrency reads that variable as its cap; an explicit `-c` in the passed arguments is left alone.
- [x] `--keep-going` is replaced by `--fail-fast` / `--no-fail-fast`.
- [x] Each SubBakebook prints its own run summary inside its entry's output.
- [x] The `MetaBakebook` tests cover the table, the pass-through and the budget; the meta-bakebook docs are updated.

## Comments

- The table is the field `foreach_commands` on `MetaBakebook`, a mapping of command name to `ForeachCommand(args=(), concurrency=None)`. `ForeachCommand` is a frozen dataclass in `src/bakelib/bakebooks/meta/bakebook.py`, exported from `bakelib` and `bakelib.bakebooks.meta`. A `concurrency` of `None` in an entry means "use `foreach_concurrency`".
- The table is applied in `_foreach`, so a command of a subclass that calls `self._foreach(["update"])` gets the defaults too, and `self._foreach(["update", "-ff"])` replaces them. "The user passes no arguments" means nothing follows the command name.
- `_foreach` takes `fail_fast=True` in place of `keep_going=False`. `--keep-going` is gone with no alias: it is an unknown option now (release notes, ticket 21). This repo's `bakefile.py` passes `fail_fast=False`.
- Concurrency is resolved in the order: `-c` (or the `concurrency` argument), the table entry, `foreach_concurrency`. The CLI option keeps `None` as its default so the table can apply, with `min=0`.
- The budget is `-c N`, or for auto the CPU count (`os.process_cpu_count()` where it exists). A budget of 1 uses the sequential runner (raw output), anything else the parallel one with `max_workers=min(budget, children)`, so a single SubBakebook under auto still runs captured, as before.
- Every entry gets `_BAKE_CONCURRENCY_BUDGET` in its `CliTask.env`, also with `-c 1` (each SubBakebook then runs its parallel steps one at a time) and also when the passed arguments hold an explicit `-c`, which wins in the child because only auto reads the variable. The variable overrides one set in `SubBakebook(env=...)`.
- Beyond the ticket: a foreach whose own concurrency is auto, started by another foreach, takes the budget it was given in place of the CPU count, so nested `MetaBakebook`s share the one budget too.
- The runner's part is in `_workers` in `src/bakelib/spaces/base/step_runner.py`: with `-c 0` a positive integer in `_BAKE_CONCURRENCY_BUDGET` replaces the CPU count; any other value is ignored. Re-invocation under the project's Python copies the whole environment, so the variable survives it.
- Run summary: nothing was built. The child is its own bake run and `_BAKE_RUN_SUMMARY_FILE` is never passed to it, so its summary is the end of its entry's output. That output is shown as before: under the row of a failed entry, in the stream with `-c 1`, and not at all for a passing entry of a parallel run. The integration test asserts it with `-c 1`.
- Real trial (a temp root with two SubBakebooks whose lint has four parallel steps, 8 CPUs): `bake foreach lint` ran `lint -s` from the table with budget 4 in each child and four steps at once; `-c 1` gave budget 1 and one step at a time; `bake foreach lint -s -c 3` passed the arguments as typed and ran three steps at once; `ctx.run("env")` in a child showed no `_BAKE_` variable; `--keep-going` was rejected.
- Seen in the trial, not changed here: a child stepped command whose output foreach captures still draws its live batch rows (the console is interactive under `FORCE_COLOR`, ticket 15's note), so a failed entry's output under the gutter holds one line per spinner frame before the result rows. It belongs to the step display, not to foreach.
