# 14: Lint as a stepped command, serial

Spec: [step model](../spec.md). The prototype on branch `prototype/dag-step-runner` is a reference, not code to merge.

**What to build:** `bake lint` shows one row per step, keeps going after a failure, and ends with a tally. A developer selects steps by tier or name and can print the plan without running anything.

**Blocked by:** 12, 13

**Status:** ready-for-agent

- [ ] A step runner selects steps by tier, then `--include` and `--exclude`, orders them by resolved priority with ties in collection order, and runs each alone.
- [ ] Each step is a collapsed row named by its key: live while running, `✓ name  time` on a pass, full output with its colours under the gutter on a failure, a `::group::` per step in CI, names padded to one width. `-v` shows full output.
- [ ] `lint` takes `-s` as today, `--tier NAME` (only that tier), `--include` and `--exclude` (names or globs, on the CLI and as Python arguments), `--plan`, and `--fail-fast` / `--no-fail-fast` with keep going as the default.
- [ ] An `--include` or `--exclude` name that matches no step fails.
- [ ] `--plan` prints every step in run order with its tier and stage and whether it is selected, and runs nothing.
- [ ] The runner returns a result (passed, failed with exit codes, skipped, seconds) and neither prints a tally nor raises.
- [ ] `lint` adds its tally to the run summary in a `finally` (`lint  6 passed, 1 failed in 3.2s`, failed steps as following lines, `(interrupted)` on Ctrl-C) and exits 1 when a step failed. `--plan` and `--dry-run` add none.
- [ ] Skipped counts only steps never started after a fail-fast stop.
- [ ] `GLOSSARY.md` has Step (widened), Stepped command, Tier, Priority and Stage, and the Fixed-point step entry is deleted. The lint docs describe the flags.
- [ ] Tested through `lint()` on test Spaces under the mock context.
