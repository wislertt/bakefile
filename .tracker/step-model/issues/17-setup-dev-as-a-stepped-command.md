# 17: setup-dev as a stepped command

Spec: [step model](../spec.md). Decision detail: [setup-dev and update as stepped commands](07-setup-dev-and-update-as-stepped-commands.md), [Built-in step audit](06-built-in-step-audit.md), [Steps collection type](10-steps-collection-type.md).

**What to build:** `bake setup-dev` is built from named steps a project can add to, replace, remove or place, runs its independent steps together, and shows one row per step with a tally at the end.

**Blocked by:** 15, 16

**Status:** ready-for-agent

- [ ] `SetupDevStep` and `SetupDevStage` (`PRE = 10`, `PLATFORM = 20`, `TOOLS = 30`, `PROJECT = 40`, `POST = 50`); the tiers platform, tools and project default to the stage of the same name.
- [ ] `_get_setup_dev_steps` returns `SetupDevSteps` in every built-in Space, and each step has the name, tier, stage, `parallel`, machine lock and interactive flag of the setup-dev table in Built-in step audit, with `mise-tools` at `TOOLS - 5` and `clean` at `PROJECT - 5`.
- [ ] `managed-content-sync` runs at `PRE`, and applying migrations is the named step `apply-migrations`.
- [ ] `setup-dev` takes `-f` as today (default position platform), `--tier NAME`, `--include`, `--exclude`, `--plan`, `-c` and `--fail-fast` / `--no-fail-fast` with fail fast as the default.
- [ ] The dry-run override applies to every platform-tier step, and the "Detected platform" line and the unsupported-platform warning print once, before the first platform step.
- [ ] `self.ctx.platform` exists; no step takes a `platform` argument and `_platform_tools_context` is gone.
- [ ] Removed with no compatibility layer: `_setup_platform_tools`, `_setup_tools`, `_setup_project` and `_get_setup_dev_steps_before_clean`. `_get_install_commands` stays and the `install-dependencies` step runs it.
- [ ] The three group headers are gone; the command adds its tally to the run summary, and `assert-setup-dev` ends with one tally per stepped command.
- [ ] One test reads `--plan` for each Space's steps; ordering and child edits are tested through `setup_dev()` on test Spaces, replacing the fixed-point tests for setup-dev.
- [ ] The docs describe setup-dev's steps, stages and flags, with the step size and naming advice.
