# 18: update as a stepped command

Spec: [step model](../spec.md). Decision detail: [setup-dev and update as stepped commands](07-setup-dev-and-update-as-stepped-commands.md), [Built-in step audit](06-built-in-step-audit.md).

**What to build:** `bake update` is built from named steps like setup-dev, runs its upgrades together where safe, and still applies migrations and refreshes managed content with the newly installed code.

**Blocked by:** 17

**Status:** resolved

- [x] `UpdateStep` and `UpdateStage` with the same five stages; `POST` is the process boundary.
- [x] `_get_update_steps` returns `UpdateSteps` in every built-in Space, and each step matches the update table in Built-in step audit, with `mise-upgrade` and `rustup` at `TOOLS - 5` and `action-pin-sources` at `PROJECT - 5`.
- [x] `bake update` runs every selected step below `POST`, then starts the hidden `post-update`, which builds the collection from the newly installed code and runs the steps at or above `POST`. No second process starts when no selected step sits there.
- [x] The tier, fail-fast, include and exclude flags are passed on to `post-update`.
- [x] `rustup` is in the tools tier: `bake update -ff` does not run it.
- [x] `update` takes the same flags as setup-dev, with fail fast as the default.
- [x] Removed with no compatibility layer: `_update_platform_tools`, `_update_tools`, `_update_project`, `_get_update_steps_before_upgrade` and `_get_update_steps_after_upgrade`.
- [x] This repo's bakefile: the locked-pins and examples updates are two alone project steps added after the batch.
- [x] Each of the two processes adds and prints its own tally (merged by the next ticket).
- [x] One test reads `--plan` for each Space's steps; ordering is tested through `update()` on test Spaces, replacing the remaining fixed-point tests.

## Comments

- `UpdateStage` and `UpdateStep` are in `steps.py` and exported from `bakelib` beside `UpdateSteps`. An `UpdateStep` with no tier is a project step, as `SetupDevStep` is.
- `update` and `post_update` are on `_ToolsSpace` in `_tools.py`, built from the same parts as `setup_dev`:
    - `_plan_update_steps(fast=, tier=, include=, exclude=)` plans the one collection, and `_runs_in_post_update(item)` (resolved priority at or above `UpdateStage.POST`) splits it between the two processes.
    - `_run_update_steps(command, planned, fail_fast=, concurrency=)` is the `run_stepped_command` call both commands share, with the platform handling of setup-dev. This is where each process adds its tally: the parent under the name `update`, the child under `post-update`.
    - `_start_post_update(fast, tier, include, exclude, fail_fast, concurrency)` is where the parent starts `post-update`: it builds the arguments and calls `self.ctx.run(self._bake_command(...), interactive=True, env=...)`. It is the place for ticket 19 to pass `_BAKE_RUN_SUMMARY_FILE` in `env`.
- For ticket 19, what the two tallies look like today:
    - The child prints its summary when it exits, so the order on screen is the parent's rows, the child's rows, the `post-update` tally, then the `update` tally.
    - When only `post-update` fails, the parent's tally still reads `update  N passed` although `bake update` exits 1, since the parent's own steps passed. The merged tally fixes this.
    - After a fail-fast stop in the parent, the steps at `POST` never start and are not counted as skipped: the parent tallies only the steps it planned to run itself. The merged tally should count them.
    - `run_stepped_command` adds the tally itself, so the merge needs either a way to hand it the child's result or `update` calling `run_steps` and `add_tally` directly.
- `post-update` takes `-f`, `--tier`, `--include`, `--exclude`, `--fail-fast` and `--concurrency`, and no `--plan`. Beyond the ticket's list, `--concurrency` is passed on too when it is not `0`, so `-c 1` means one at a time in both processes.
- `post-update` starts with the terminal attached (`interactive=True`): on a terminal its rows are live like the parent's, and a step at `POST` can prompt. In a log (the parent's console is not interactive) the parent takes `FORCE_COLOR` and `CLICOLOR_FORCE` out of the child's environment; with them the child's console read as a terminal and it drew spinner frames and cursor moves into the log. Seen in the real trial below, and the same thing ticket 20 noted for foreach.
- With `--no-fail-fast`, a failed step below `POST` does not stop `post-update` from starting; `bake update` exits 1 either way. After a fail-fast stop it does not start.
- `post-update` exits 1 for any failed step, like every stepped command (it exited 2 for a failed Migration before).
- `rustup` and `mise-upgrade` both sit at `TOOLS - 5`, and `mise-upgrade` runs first whatever the base order, since `BaseSpace` adds it first. This settles the open point in Built-in step audit: the two uv steps stay one batch in a Rust repo.
- `rust-version-check` is parallel as the audit says, so it no longer waits for `cargo update`. It reads the toolchain, not `Cargo.lock`.
- In `GitHubActionsSpace`, `action-pin-sources` now runs before `pre-commit-autoupdate` (it ran after it), and a refused pin source stops the update before any project upgrade.
- Removed with the old override points: `_apply_migrations()` and `_sync_managed_content()` with their inner steps, and `test_fixed_point_steps.py`. The "Fixed-point steps" docs section is now "Update steps".
- This repo's `bakefile.py`: the two steps are `locked-pins-update` and `examples-update`.
- The unit-test guard: the autouse fixture `no_real_platform_tools` in `tests/unit/conftest.py` now also wraps `Context.run`. Outside a dry run it refuses `brew`, `rustup`, `mise upgrade/install/use/unuse`, `uv tool upgrade`, `uv python upgrade`, `uv lock --upgrade`, `uv sync`, `cargo update`, `bun update`, `npm update`, `pre-commit autoupdate`, `bakefile lock/sync`, `actions-up`, `git submodule update` and any `bake ... post-update`. The runner turns the refusal into a failed step, so the fixture fails the test again at teardown. `tests/unit/test_no_real_tools_guard.py` tests it with commands that are harmless if it ever lets one through. A test that replaces `ctx.run` on its context (`patch.object(ctx, "run", ...)`) starts no command and is not affected.
- Tests with a context that is not dry use a Space whose `_get_update_steps` returns only its own steps and no step at `POST`; the handover is asserted from the dry-run command line. No unit test starts a real `post-update`.
- Real runs: `bake update --plan` and `bake --dry-run update` in this repo, and `bake update` in a throwaway project under `/tmp` whose six steps only `echo` (pass, `-ff --exclude 'post-*'` with no second process, a failure before `POST` with and without `--no-fail-fast`, a failure in `post-update`). Nothing else ran.
- Not run: `tests/integration/examples/test_python_package.py`, which runs a real full-tier `bake setup-dev` and `bake update` on the machine. Its assertions read the parent's log output and should hold, but that is unverified here.
