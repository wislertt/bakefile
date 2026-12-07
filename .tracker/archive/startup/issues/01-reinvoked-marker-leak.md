# 01: Fix the `_BAKE_REINVOKED` leak

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), phase 1.

## What to build

A re-invoked process keeps `_BAKE_REINVOKED=1` in its environment today, so every task subprocess inherits it, and a nested `bake` (from a foreach command, post-update, or a shell script in a task) skips target Python detection and does not print its own `Using:`. After this ticket the re-invoked process reads the marker into settings as before, then removes it from its own environment, so a nested `bake` starts like any first process. Compatible both ways: an old first process still sets the marker; an old re-invoked process just keeps leaking.

## Acceptance criteria

- [x] The re-invoked process still skips detection and suppresses the pre-run output the first process already printed.
- [x] A task that runs `bake` in a different `bakefile.py` directory gets that directory's target Python, verified by a real run (integration test).
- [x] A task's subprocess environment no longer contains `_BAKE_REINVOKED` (unit test).
- [x] Commit type `fix`.

## Comments

- Done: `src/bake/utils/settings.py` pops `_BAKE_REINVOKED` from `os.environ` right after `bake_settings = BakeSettings()` reads it, so it covers `bake` and `bakefile` alike. Unit test `TestReinvokedMarker` in `tests/unit/bake/utils/test_settings.py`. Integration test `test_nested_bake_in_another_bakefile_dir_switches_to_its_own_python` in `tests/integration/fixtures/bake/test_reinvocation.py`: the outer task starts a nested `bake` with a raw `subprocess.run` (`ctx.run` already strips `_BAKE_*`), and the inner `bakefile.py` adds `rich` so uv gives it its own script env (uv keys script envs by dependencies). Run `uv cache clean bakefile` first if a script env runs stale code.
