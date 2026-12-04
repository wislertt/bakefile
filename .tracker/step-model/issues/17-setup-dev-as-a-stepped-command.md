# 17: setup-dev as a stepped command

Spec: [step model](../spec.md). Decision detail: [setup-dev and update as stepped commands](07-setup-dev-and-update-as-stepped-commands.md), [Built-in step audit](06-built-in-step-audit.md), [Steps collection type](10-steps-collection-type.md).

**What to build:** `bake setup-dev` is built from named steps a project can add to, replace, remove or place, runs its independent steps together, and shows one row per step with a tally at the end.

**Blocked by:** 15, 16

**Status:** resolved

- [x] `SetupDevStep` and `SetupDevStage` (`PRE = 10`, `PLATFORM = 20`, `TOOLS = 30`, `PROJECT = 40`, `POST = 50`); the tiers platform, tools and project default to the stage of the same name.
- [x] `_get_setup_dev_steps` returns `SetupDevSteps` in every built-in Space, and each step has the name, tier, stage, `parallel`, machine lock and interactive flag of the setup-dev table in Built-in step audit, with `mise-tools` at `TOOLS - 5` and `clean` at `PROJECT - 5`.
- [x] `managed-content-sync` runs at `PRE`, and applying migrations is the named step `apply-migrations`.
- [x] `setup-dev` takes `-f` as today (default position platform), `--tier NAME`, `--include`, `--exclude`, `--plan`, `-c` and `--fail-fast` / `--no-fail-fast` with fail fast as the default.
- [x] The dry-run override applies to every platform-tier step, and the "Detected platform" line and the unsupported-platform warning print once, before the first platform step.
- [x] `self.ctx.platform` exists; no step takes a `platform` argument and `_platform_tools_context` is gone.
- [x] Removed with no compatibility layer: `_setup_platform_tools`, `_setup_tools`, `_setup_project` and `_get_setup_dev_steps_before_clean`. `_get_install_commands` stays and the `install-dependencies` step runs it.
- [x] The three group headers are gone; the command adds its tally to the run summary, and `assert-setup-dev` ends with one tally per stepped command.
- [x] One test reads `--plan` for each Space's steps; ordering and child edits are tested through `setup_dev()` on test Spaces, replacing the fixed-point tests for setup-dev.
- [x] The docs describe setup-dev's steps, stages and flags, with the step size and naming advice.

## Comments

- `SetupDevStage` and `SetupDevStep` are in `steps.py` and exported from `bakelib` beside `SetupDevSteps`. A `SetupDevStep` with no tier is a project step, as in the examples of setup-dev and update as stepped commands.
- What lint and setup-dev share is lifted into two places, for update to use as they are:
    - `run_stepped_command(ctx, command, plan, stages, *, show_plan, fail_fast, concurrency=0, around=None)` in `step_runner.py` is the body of a stepped command: it prints the plan, or runs the steps, adds the tally in a `finally` and raises `typer.Exit(1)` when a step failed. `lint` and `setup_dev` are now a plan and this call.
    - The option types `IncludeOption`, `ExcludeOption`, `PlanOption`, `FailFastOption` and `ConcurrencyOption` are in `bakelib/_params.py` (public as `bakelib.params`). The default stays in each signature, so `fail_fast` is `False` in lint and `True` in setup-dev. `--tier` is declared per command, since its type differs.
- `run_steps` takes `around=`, a `StepAround`: a callable from a `PlannedStep` to a context manager, entered around one step before its row opens (on the worker thread for a step in a batch). The platform handling is built on it and lives on `_ToolsSpace` in `_tools.py`, not in the runner, which stays free of tier names:
    - `_platform_step_context()` returns the `around` for a run: before the first platform step it calls `_announce_platform()` (the "Detected platform" line and the warning), and around every platform step it enters `_platform_dry_run()`.
    - `_alone_on_an_unsupported_platform(plan)` takes `parallel` off the platform steps when the override will be on, which answers ticket 15's warning: a child's parallel platform step then never shares a batch with a step that must run for real. On a supported platform the override changes nothing, so the plan is left alone.
    - `_tiers_from(fast, tier)` maps `-f` and `--tier` to tiers, and `TIERS` and `PLATFORM_TIER` name them.
    - `update` calls `_announce_platform()` and `_platform_dry_run()` directly until ticket 18, so `_platform_tools_context` is gone already. `_update_platform_tools(platform)` still takes its argument: it is ticket 18's to remove.
- The warning now reads "Platform steps will run in dry-run mode." (it said "Platform tool setup").
- A stepped command exits 1 for any failed step, so a failed Migration or a dead Migration opt-out no longer makes `bake setup-dev` exit 2; the row and the tally still show `exit 2`. `post-update` still exits 2 until ticket 18.
- `_apply_pending_migrations()` in `_migrations.py` is the body of the `apply-migrations` step, with no step of its own. `_apply_migrations()` (the same inside an "Applying migrations" step) is kept only for `post-update`; ticket 18 can delete it. In the same way setup-dev's `managed-content-sync` step calls `_run_managed_sync` directly, and `_sync_managed_content` (with its "Syncing managed content" step) is left for update's refresh. `clean` lost its inner "Cleaning" step. `mise-tools` keeps its inner "Adding missing mise tools" step, which shows only when a tool is missing.
- The machine-lock waiting line of a parallel step: `_run_step` now passes the lock a `say` that prints the line loose, at once, when the step's row is held until the step ends (a batch row in a log, in GitHub Actions, under `bake -v`). On a terminal the row is live and the line stays in it as before. `Window.live` in `bake/ui/run/step.py` tells the two apart.
- "`assert-setup-dev` ends with one tally per stepped command" is met by the shared run summary: `assert-setup-dev` itself runs only lint, and a run that chains both (`bake -c setup-dev assert-setup-dev`) ends with the `setup-dev` tally and the `lint` tally. The test calls the two commands in one context.
- The fixed-point tests for setup-dev are replaced by `tests/unit/bakelib/spaces/base/test_setup_dev_stepped.py`. `test_fixed_point_steps.py` keeps only update's, for ticket 18 to replace.
- `tests/unit/conftest.py` has a new autouse fixture, `no_real_platform_tools`: `setup_brew`, `setup_mise` and `install_mise_tools` fail a unit test that reaches them outside a dry run. It was added after a test written before the implementation ran the old `setup_dev` with a real context: that ran `brew update`, `brew upgrade` and `mise upgrade` on the machine once. A test that needs a context that is not dry must build a Space whose `_get_setup_dev_steps` (or `_get_update_steps`) returns only its own steps. The guard does not cover update's `mise upgrade` and `uv tool upgrade`: ticket 18 should extend it.
- The docs: "Setup-dev steps" in `docs/site/bakelib/spaces.mdx` (steps, stages, flags, step size and naming), with "Fixed-point steps" cut down to update's two hooks until ticket 18, and `self.ctx.platform` in `docs/site/concepts/context.mdx`.
