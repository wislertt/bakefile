# 01: Step model direction

Type: grilling

Status: resolved

## Question

How should lint, setup-dev and update be built from named steps, and how should foreach run any command across SubBakebooks, so that children can change a parent's steps without copying, steps can run in parallel safely, and output reads cleanly?

## Answer

Settled with the user in one grilling session (2026-12-02), on top of the named `LintStep` dict from adopt-bakelib-next.

- **Order of work:** prove the model on lint, then move setup-dev and update onto the same pieces. Output first, parallelism after.
- **Steps:** a dict of named steps per command, so children add, replace and delete by key. Order and parallelism come from `after=` / `before=` edges (systemd's words), scheduled with stdlib `graphlib.TopologicalSorter`; dict order breaks ties. A missing edge name errors; an edge to a skipped step counts as satisfied. This replaces the fixed-point hooks (`_get_lint_steps_before_format`, `_before_clean`, `_before_upgrade`, `_after_upgrade`). Needs a prototype first (ticket 02).
- **Failure:** the command sets the default. lint keeps going and reports every failure (as pre-commit does); setup-dev and update stop at the first failure. Flag pair `--fail-fast/--no-fail-fast`; foreach's `--keep-going` becomes `--no-fail-fast` (breaking, release notes).
- **Output:** each step is a collapsed `ctx.step` named by its key: a live window while it runs, one `✓ name  time` line on a pass, full output under the gutter on a failure, a `::group::` per step in CI, names padded, a summary line at the end that counts skipped slow steps. `-v` shows full output; non-interactive runs already stream.
- **Parallel inside a repo:** wanted, mostly for setup-dev and update. `--concurrency/-c` (foreach's term), default 1 until the built-in steps are audited for edges and locks.
- **Tiers:** one ordered tier ladder per command, named per command: lint `fast | slow`, setup-dev and update `project | tools | platform`. `-s` and `-f` move along it with today's meanings, `--tier NAME` runs only that tier (a typer `Choice`). Each command has a default position. A second axis (cost vs scope) was considered and rejected: one ladder, two flags.
- **Per-repo defaults:** one pydantic `<Command>Options` model per built-in command, a field on the bakebook (`setup_dev_options = SetupDevOptions(fast=1)`), type-checked. Layers: bakelib default, repo's options model, CLI flag. No one-off attributes like `lint_fail_fast`.
- **foreach:** a general fan-out for any command, arguments passed through. A table of `ForeachCommand(args=..., concurrency=...)` per command holds defaults; the default `args` apply only when the user passes none, and the user's replace them whole (count flags would otherwise add up). Commands not in the table fall back to `foreach_concurrency`. No `once` marker: a SubBakebook cannot know about the foreach run; platform work runs by hand (`bake update --tier platform`) or a later meta-side option.
- **Locks:** two reaches, both independent of foreach. Proposed terms `lock=` (within one bakebook's run, like CTest's `RESOURCE_LOCK`) and `machine_lock=` (a file lock across every bake process, like `flock`); confirmation is ticket 04.
- **Terms:** step, tier, `--concurrency`, `--fail-fast`, `--include` / `--exclude` (globs, as foreach), `after` / `before`. "Fixed-point step" retires.

Research consulted: pre-commit, prek (priority groups run concurrently), lefthook (`group` with `parallel` / `piped`), Trunk (`formatter` flag), Pants, CTest (`RESOURCE_LOCK`, `RUN_SERIAL`), Gradle (`maxParallelUsages`), Bazel (`exclusive`), GitHub Actions `concurrency`.
