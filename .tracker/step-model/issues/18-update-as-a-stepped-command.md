# 18: update as a stepped command

Spec: [step model](../spec.md). Decision detail: [setup-dev and update as stepped commands](07-setup-dev-and-update-as-stepped-commands.md), [Built-in step audit](06-built-in-step-audit.md).

**What to build:** `bake update` is built from named steps like setup-dev, runs its upgrades together where safe, and still applies migrations and refreshes managed content with the newly installed code.

**Blocked by:** 17

**Status:** ready-for-agent

- [ ] `UpdateStep` and `UpdateStage` with the same five stages; `POST` is the process boundary.
- [ ] `_get_update_steps` returns `UpdateSteps` in every built-in Space, and each step matches the update table in Built-in step audit, with `mise-upgrade` and `rustup` at `TOOLS - 5` and `action-pin-sources` at `PROJECT - 5`.
- [ ] `bake update` runs every selected step below `POST`, then starts the hidden `post-update`, which builds the collection from the newly installed code and runs the steps at or above `POST`. No second process starts when no selected step sits there.
- [ ] The tier, fail-fast, include and exclude flags are passed on to `post-update`.
- [ ] `rustup` is in the tools tier: `bake update -ff` does not run it.
- [ ] `update` takes the same flags as setup-dev, with fail fast as the default.
- [ ] Removed with no compatibility layer: `_update_platform_tools`, `_update_tools`, `_update_project`, `_get_update_steps_before_upgrade` and `_get_update_steps_after_upgrade`.
- [ ] This repo's bakefile: the locked-pins and examples updates are two alone project steps added after the batch.
- [ ] Each of the two processes adds and prints its own tally (merged by the next ticket).
- [ ] One test reads `--plan` for each Space's steps; ordering is tested through `update()` on test Spaces, replacing the remaining fixed-point tests.
