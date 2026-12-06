# 01: Fix the `_BAKE_REINVOKED` leak

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), phase 1.

## What to build

A re-invoked process keeps `_BAKE_REINVOKED=1` in its environment today, so every task subprocess inherits it, and a nested `bake` (from a foreach command, post-update, or a shell script in a task) skips target Python detection and does not print its own `Using:`. After this ticket the re-invoked process reads the marker into settings as before, then removes it from its own environment, so a nested `bake` starts like any first process. Compatible both ways: an old first process still sets the marker; an old re-invoked process just keeps leaking.

## Acceptance criteria

- [ ] The re-invoked process still skips detection and suppresses the pre-run output the first process already printed.
- [ ] A task that runs `bake` in a different `bakefile.py` directory gets that directory's target Python, verified by a real run (integration test).
- [ ] A task's subprocess environment no longer contains `_BAKE_REINVOKED` (unit test).
- [ ] Commit type `fix`.
